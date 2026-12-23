// The only native code is the dynamically loaded EGL/GL interface. Each
// thread may own one private context. No mapped pointer escapes to Blood.
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include <stdint.h>
#include <stddef.h>

#ifndef __linux__
int32_t rb_start(void) { return 1; }
void rb_stop(void) {}
uint64_t rb_renderer(uint8_t *dst, size_t len) { return 0; }
int32_t rb_program(uint32_t index, int32_t debug) { return -1; }
int32_t rb_resize(uint32_t id, uint64_t bytes) { return -1; }
int32_t rb_upload(const float *data, size_t len) { return -1; }
int32_t rb_dispatch(uint32_t id, uint32_t x, uint32_t y, const int32_t *ints, size_t n,
                    const float *uniforms, size_t len) { return -1; }
int32_t rb_read(uint8_t *dst, size_t len) { return -1; }
#else
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "shaders.h"

// Load EGL and desktop GL at runtime so a CPU-only installation needs no
// graphics headers or link libraries. Types mirror the Linux EGL/GL ABI.
typedef void *Handle;
typedef uint32_t U;
typedef int32_t I;
enum {
    SURFACELESS = 0x31dd, OPENGL_API = 0x30a2, NONE = 0x3038,
    RENDERER = 0x1f01, COMPUTE_SHADER = 0x91b9,
    COMPILE_STATUS = 0x8b81, LINK_STATUS = 0x8b82,
    SSBO = 0x90d2, COPY_WRITE = 0x8f37, STREAM_READ = 0x88e1, DYNAMIC_DRAW = 0x88e8,
    STORAGE_BARRIER = 0x2000, BUFFER_BARRIER = 0x0200, MAP_READ = 1,
    SAMPLES = 0, DENSITY, BULK, OUTPUT, STAGING, BUFFER_COUNT
};
// SSBO binding indices match common.glsl and glass.glsl.
#define EGL_FUNCS(X) \
    X(Handle, eglGetPlatformDisplay, U, Handle, const intptr_t *) \
    X(U, eglInitialize, Handle, I *, I *) \
    X(U, eglBindAPI, U) \
    X(U, eglChooseConfig, Handle, const I *, Handle *, I, I *) \
    X(Handle, eglCreateContext, Handle, Handle, Handle, const I *) \
    X(U, eglMakeCurrent, Handle, Handle, Handle, Handle) \
    X(U, eglDestroyContext, Handle, Handle) \
    X(Handle, eglGetCurrentContext, void) \
    X(U, eglQueryAPI, void)
#define GL_FUNCS(X) \
    X(const char *, glGetString, U) \
    X(U, glGetError, void) \
    X(U, glCreateShader, U) \
    X(void, glShaderSource, U, I, const char *const *, const I *) \
    X(void, glCompileShader, U) \
    X(void, glGetShaderiv, U, U, I *) \
    X(void, glGetShaderInfoLog, U, I, I *, char *) \
    X(void, glDeleteShader, U) \
    X(U, glCreateProgram, void) \
    X(void, glAttachShader, U, U) \
    X(void, glLinkProgram, U) \
    X(void, glGetProgramiv, U, U, I *) \
    X(void, glGetProgramInfoLog, U, I, I *, char *) \
    X(void, glGenBuffers, I, U *) \
    X(void, glBindBuffer, U, U) \
    X(void, glBufferData, U, ptrdiff_t, const void *, U) \
    X(void, glBindBufferBase, U, U, U) \
    X(void, glBufferSubData, U, ptrdiff_t, ptrdiff_t, const void *) \
    X(void, glCopyBufferSubData, U, U, ptrdiff_t, ptrdiff_t, ptrdiff_t) \
    X(void *, glMapBufferRange, U, ptrdiff_t, ptrdiff_t, U) \
    X(uint8_t, glUnmapBuffer, U) \
    X(void, glUseProgram, U) \
    X(void, glUniform1i, I, I) \
    X(void, glUniform4fv, I, I, const float *) \
    X(void, glDispatchCompute, U, U, U) \
    X(void, glMemoryBarrier, U)
#define DECL(ret, name, ...) static _Thread_local ret (*name)(__VA_ARGS__);
EGL_FUNCS(DECL)
GL_FUNCS(DECL)

typedef struct {
    Handle egl, gl, display, context;
    U previous_api, programs[3], buffers[BUFFER_COUNT];
    int bound;
    size_t capacity[BUFFER_COUNT];
} Device;
static _Thread_local Device gpu;

static U compile(const char *source, I debug) {
    U shader = glCreateShader(COMPUTE_SHADER);
    if (!shader) return 0;
    glShaderSource(shader, 1, &source, NULL);
    glCompileShader(shader);
    I ok = 0;
    char log[2048] = {0};
    glGetShaderiv(shader, COMPILE_STATUS, &ok);
    if (!ok) {
        if (debug) {
            glGetShaderInfoLog(shader, sizeof(log), NULL, log);
            fprintf(stderr, "render.blood shader: %s\n", log);
        }
        glDeleteShader(shader);
        return 0;
    }
    U program = glCreateProgram();
    if (!program) { glDeleteShader(shader); return 0; }
    glAttachShader(program, shader);
    glLinkProgram(program);
    glDeleteShader(shader);
    glGetProgramiv(program, LINK_STATUS, &ok);
    if (!ok && debug) {
        glGetProgramInfoLog(program, sizeof(log), NULL, log);
        fprintf(stderr, "render.blood link: %s\n", log);
    }
    return ok ? program : 0;
}

static int current(void) {
    return gpu.context && eglGetCurrentContext() == gpu.context;
}

void rb_stop(void) {
    // Snapshot ownership before unbinding. A different client may have
    // installed its own context and API since this session started.
    int ours = current();
    int restore = gpu.previous_api && (!gpu.bound || (ours && eglQueryAPI() == OPENGL_API));
    if (gpu.context) {
        if (ours) eglMakeCurrent(gpu.display, NULL, NULL, NULL);
        // The unshared context owns all GL objects. The display may belong
        // to other clients or threads, so never call eglTerminate here.
        eglDestroyContext(gpu.display, gpu.context);
    }
    if (restore) eglBindAPI(gpu.previous_api);
    if (gpu.gl) dlclose(gpu.gl);
    if (gpu.egl) dlclose(gpu.egl);
    gpu = (Device){0};
}

static int open_context(void) {
    // Keep EGL's shared display registry alive across sessions even if
    // this is the process's last loader handle. Otherwise each reopen
    // can strand another driver worker pool. Still balance dlopen/close.
    gpu.egl = dlopen("libEGL.so.1", RTLD_NOW | RTLD_LOCAL | RTLD_NODELETE);
    gpu.gl = dlopen("libGL.so.1", RTLD_NOW | RTLD_LOCAL);
    if (!gpu.egl || !gpu.gl) return 0;
#define LOAD_EGL(ret, name, ...) if (!(name = dlsym(gpu.egl, #name))) return 0;
#define LOAD_GL(ret, name, ...) if (!(name = dlsym(gpu.gl, #name))) return 0;
    EGL_FUNCS(LOAD_EGL)
    GL_FUNCS(LOAD_GL)
    // Decline to displace an embedding application's API or current surfaces.
    if (eglGetCurrentContext()) return 0;
    gpu.previous_api = eglQueryAPI();
    if (!gpu.previous_api || !eglBindAPI(OPENGL_API) || eglGetCurrentContext()) return 0;
    gpu.display = eglGetPlatformDisplay(SURFACELESS, NULL, NULL);
    if (!gpu.display || !eglInitialize(gpu.display, NULL, NULL)) return 0;
    Handle config = NULL;
    I count = 0;
    // EGL_SURFACE_TYPE=PBUFFER_BIT, EGL_RENDERABLE_TYPE=OPENGL_BIT.
    const I config_attrs[] = {0x3033, 1, 0x3040, 8, NONE};
    const I version[] = {0x3098, 4, 0x30fb, 3, NONE};
    if (!eglChooseConfig(gpu.display, config_attrs, &config, 1, &count) || !count) return 0;
    gpu.context = eglCreateContext(gpu.display, config, NULL, version);
    if (!gpu.context || !eglMakeCurrent(gpu.display, NULL, NULL, gpu.context)) return 0;
    gpu.bound = 1;
    glGenBuffers(BUFFER_COUNT, gpu.buffers);
    return !glGetError();
}

int32_t rb_start(void) {
    if (gpu.context) return 1;
    // Headless Mesa on WSL may otherwise pick llvmpipe.
    int dxg = !getenv("GALLIUM_DRIVER") && !getenv("LIBGL_ALWAYS_SOFTWARE") &&
              access("/dev/dxg", R_OK | W_OK) == 0;
    int changed = dxg && setenv("GALLIUM_DRIVER", "d3d12", 0) == 0;
    int opened = open_context();
    if (changed) unsetenv("GALLIUM_DRIVER");
    if (!opened) rb_stop();
    return opened ? 0 : 1;
}

uint64_t rb_renderer(uint8_t *dst, size_t len) {
    const char *name = current() ? glGetString(RENDERER) : NULL;
    if (!name || !dst || strlen(name) > len) return 0;
    memcpy(dst, name, strlen(name));
    return strlen(name);
}

int32_t rb_program(U index, I debug) {
    const char *sources[] = {build_shader, shade_shader, glass_shader};
    if (!current() || index >= 3 || gpu.programs[index]) return -1;
    gpu.programs[index] = compile(sources[index], debug);
    return gpu.programs[index] && !glGetError() ? 0 : -1;
}

int32_t rb_resize(U id, uint64_t bytes) {
    if (!current() || id >= BUFFER_COUNT || !bytes || bytes > 8294400*4) return -1;
    U target = id == STAGING ? COPY_WRITE : SSBO;
    glBindBuffer(target, gpu.buffers[id]);
    glBufferData(target, bytes, NULL, id == STAGING ? STREAM_READ : DYNAMIC_DRAW);
    if (id != STAGING) glBindBufferBase(SSBO, id, gpu.buffers[id]);
    if (glGetError()) return -1;
    gpu.capacity[id] = bytes;
    return 0;
}

int32_t rb_upload(const float *data, size_t len) {
    if (!current() || !data || !len || len > gpu.capacity[SAMPLES]/sizeof(float)) return -1;
    glBindBuffer(SSBO, gpu.buffers[SAMPLES]);
    glBufferSubData(SSBO, 0, len*sizeof(float), data);
    return glGetError() ? -1 : 0;
}

// Validate raw FFI calls against the actual storage before launching a
// shader. Blood chooses the passes, workgroup counts and uniform values.
int32_t rb_dispatch(U id, U x, U y, const I *ints, size_t n, const float *uniforms, size_t len) {
    if (!current() || id >= 3 || !gpu.programs[id] || !ints || !x || !y ||
        x > 512 || y > 512 || (len && !uniforms)) return -1;
    if (id == 2) {
        if (n != 1 || len != 20 || ints[0] < 0) return -1;
        float w = uniforms[2], h = uniforms[3];
        if (!(w >= 1 && w <= 8192 && h >= 1 && h <= 8192) ||
            (size_t)ints[0] + (U)w*(U)h > gpu.capacity[OUTPUT]/4) return -1;
    } else {
        if (n != (id ? 2u : 3u) || len != (id ? 20u : 0u)) return -1;
        U w = ints[0], h = ints[1];
        if (w < 3 || h < 3 || w > 8192 || h > 8192 ||
            w*h > gpu.capacity[DENSITY]/4 || w*h > gpu.capacity[OUTPUT]/4 ||
            (w/4+4)*(h/4+4) > gpu.capacity[BULK]/4) return -1;
        if (!id && ((U)ints[2] > 256 || (U)ints[2] > gpu.capacity[SAMPLES]/48)) return -1;
    }
    glUseProgram(gpu.programs[id]);
    for (I i=0; i<(I)n; i++) glUniform1i(i,ints[i]);
    for (I i=0; i<(I)len/4; i++) glUniform4fv(id == 2 ? 1+i : 3+i,1,uniforms+4*i);
    glDispatchCompute(x,y,1);
    if (!id) glMemoryBarrier(STORAGE_BARRIER);
    return glGetError() ? -1 : 0;
}

int32_t rb_read(uint8_t *dst, size_t len) {
    if (!current() || !dst || !len || len > gpu.capacity[OUTPUT] ||
        len > gpu.capacity[STAGING]) return -1;
    glMemoryBarrier(BUFFER_BARRIER);
    glBindBuffer(SSBO, gpu.buffers[OUTPUT]);
    glBindBuffer(COPY_WRITE, gpu.buffers[STAGING]);
    glCopyBufferSubData(SSBO, COPY_WRITE, 0, 0, len);
    if (glGetError()) return -1;
    const void *mapped = glMapBufferRange(COPY_WRITE, 0, len, MAP_READ);
    if (!mapped) return -1;
    memcpy(dst, mapped, len);
    return glUnmapBuffer(COPY_WRITE) && !glGetError() ? 0 : -1;
}
#endif
