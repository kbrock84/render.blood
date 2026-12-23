// Native compute host. All GL calls run on the terminal thread. The scene
// only supplies numbers and borrows RGB storage for the synchronous readback.
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stddef.h>

#ifndef __linux__
int32_t rb_start(void) { return 1; }
void rb_stop(void) {}
int32_t rb_field(const double *p, size_t n, uint8_t *out, size_t len, uint64_t w, uint64_t h) { return 1; }
int32_t rb_glass(const double *p, size_t n, uint8_t *out, size_t len) { return 1; }
#else
#include <dlfcn.h>
#include <math.h>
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
    X(U, eglTerminate, Handle)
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
    U build, shade, glass, buffers[BUFFER_COUNT];
    size_t capacity[BUFFER_COUNT];
    uint32_t *readback;
    size_t allocated;
    unsigned fields, panels;
    int debug, live, failed;
} Device;
static _Thread_local Device gpu;

static U compile(const char *source) {
    U shader = glCreateShader(COMPUTE_SHADER);
    if (!shader) return 0;
    glShaderSource(shader, 1, &source, NULL);
    glCompileShader(shader);
    I ok = 0;
    char log[2048] = {0};
    glGetShaderiv(shader, COMPILE_STATUS, &ok);
    if (!ok) {
        if (gpu.debug) {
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
    if (!ok && gpu.debug) {
        glGetProgramInfoLog(program, sizeof(log), NULL, log);
        fprintf(stderr, "render.blood link: %s\n", log);
    }
    return ok ? program : 0;
}

static void close_context(void) {
    if (gpu.context) {
        eglMakeCurrent(gpu.display, NULL, NULL, NULL);
        // This unshared context owns all shaders, buffers and programs.
        eglDestroyContext(gpu.display, gpu.context);
        gpu.context = NULL;
    }
    if (gpu.display) eglTerminate(gpu.display);
    gpu.display = NULL;
}

void rb_stop(void) {
    if (gpu.live && gpu.debug)
        fprintf(stderr, "render.blood frames: field=%u glass=%u failed=%d\n",
                gpu.fields, gpu.panels, gpu.failed);
    close_context();
    if (gpu.gl) dlclose(gpu.gl);
    if (gpu.egl) dlclose(gpu.egl);
    free(gpu.readback);
    gpu = (Device){0};
}

static int open_context(void) {
    gpu.egl = dlopen("libEGL.so.1", RTLD_NOW | RTLD_LOCAL);
    gpu.gl = dlopen("libGL.so.1", RTLD_NOW | RTLD_LOCAL);
    if (!gpu.egl || !gpu.gl) return 0;
#define LOAD_EGL(ret, name, ...) if (!(name = dlsym(gpu.egl, #name))) return 0;
#define LOAD_GL(ret, name, ...) if (!(name = dlsym(gpu.gl, #name))) return 0;
    EGL_FUNCS(LOAD_EGL)
    GL_FUNCS(LOAD_GL)
    gpu.display = eglGetPlatformDisplay(SURFACELESS, NULL, NULL);
    if (!gpu.display || !eglInitialize(gpu.display, NULL, NULL) || !eglBindAPI(OPENGL_API)) return 0;
    Handle config = NULL;
    I count = 0;
    // EGL_SURFACE_TYPE=PBUFFER_BIT, EGL_RENDERABLE_TYPE=OPENGL_BIT.
    const I config_attrs[] = {0x3033, 1, 0x3040, 8, NONE};
    const I version[] = {0x3098, 4, 0x30fb, 3, NONE};
    if (!eglChooseConfig(gpu.display, config_attrs, &config, 1, &count) || !count) return 0;
    gpu.context = eglCreateContext(gpu.display, config, NULL, version);
    if (!gpu.context || !eglMakeCurrent(gpu.display, NULL, NULL, gpu.context)) return 0;
    const char *name = glGetString(RENDERER);
    if (!name || strstr(name, "llvmpipe") || strstr(name, "softpipe") ||
        strstr(name, "Software Rasterizer") || strstr(name, "SwiftShader") ||
        strstr(name, "Microsoft Basic Render")) return 0;
    gpu.build = compile(build_shader);
    gpu.shade = compile(shade_shader);
    gpu.glass = compile(glass_shader);
    if (!gpu.build || !gpu.shade || !gpu.glass) return 0;
    glGenBuffers(BUFFER_COUNT, gpu.buffers);
    if (glGetError()) return 0;
    if (gpu.debug) fprintf(stderr, "render.blood backend: GPU %s\n", name);
    return 1;
}

int32_t rb_start(void) {
    rb_stop();
    const char *debug = getenv("RENDER_GPU_DEBUG");
    gpu.debug = debug && !strcmp(debug, "1");
    const char *mode = getenv("RENDER_BACKEND");
    int cpu = mode && !strcmp(mode, "cpu");
    const char *software = getenv("LIBGL_ALWAYS_SOFTWARE");
    if (!cpu && !(software && !strcmp(software, "1"))) {
        // Under WSL a headless EGL display can otherwise pick llvmpipe.
        // Honor administrator and user driver/adapter selections.
        int use_dxg = !getenv("GALLIUM_DRIVER") && !getenv("LIBGL_ALWAYS_SOFTWARE") &&
                      access("/dev/dxg", R_OK | W_OK) == 0;
        int changed = use_dxg && setenv("GALLIUM_DRIVER", "d3d12", 0) == 0;
        gpu.live = open_context();
        if (changed) unsetenv("GALLIUM_DRIVER");
        if (gpu.live) return 0;
    }
    if (gpu.debug) fprintf(stderr, "render.blood backend: CPU (%s)\n",
                           cpu ? "requested" : "hardware unavailable");
    rb_stop();
    return 1;
}

// Allocate only on growth. The driver can choose separate GPU-local storage
// and CPU-readable staging memory. No GL pointer escapes into Blood.
static void bind_buffer(U id, size_t bytes) {
    U target = id == STAGING ? COPY_WRITE : SSBO;
    glBindBuffer(target, gpu.buffers[id]);
    if (bytes > gpu.capacity[id]) {
        glBufferData(target, bytes, NULL, id == STAGING ? STREAM_READ : DYNAMIC_DRAW);
        gpu.capacity[id] = bytes;
    }
    if (id != STAGING) glBindBufferBase(SSBO, id, gpu.buffers[id]);
}

static int fail_device(void) {
    gpu.failed = 1;
    return -1;
}

static int read_pixels(uint8_t *out, size_t pixels, int rgba) {
    size_t bytes = pixels * 4;
    glMemoryBarrier(BUFFER_BARRIER);
    glBindBuffer(SSBO, gpu.buffers[OUTPUT]);
    bind_buffer(STAGING, bytes);
    glCopyBufferSubData(SSBO, COPY_WRITE, 0, 0, bytes);
    if (glGetError()) return fail_device();
    if (bytes > gpu.allocated) {
        void *p = realloc(gpu.readback, bytes);
        if (!p) return fail_device();
        gpu.readback = p;
        gpu.allocated = bytes;
    }
    const void *mapped = glMapBufferRange(COPY_WRITE, 0, bytes, MAP_READ);
    if (!mapped) return fail_device();
    memcpy(gpu.readback, mapped, bytes);
    if (!glUnmapBuffer(COPY_WRITE) || glGetError()) return fail_device();
    if (rgba) {
        memcpy(out, gpu.readback, bytes);
        gpu.panels++;
    } else {
        for (size_t i = 0; i < pixels; i++) {
            U color = gpu.readback[i];
            out[3*i] = color;
            out[3*i+1] = color >> 8;
            out[3*i+2] = color >> 16;
        }
        gpu.fields++;
    }
    return 0;
}

static int valid(const double *data, size_t n) {
    for (size_t i = 0; i < n; i++)
        if (!isfinite(data[i]) || fabs(data[i]) > 1e12) return 0;
    return 1;
}

typedef struct { float shape[4], axis[4], weight[4]; } Particle;

// Header: scale/threshold/gloss/relief and four RGB colors padded to vec4.
// Then one nine-double kernel per particle. Keep this in sync with backend.blood.
int32_t rb_field(const double *data, size_t n, uint8_t *out, size_t len, uint64_t w, uint64_t h) {
    if (!gpu.live || gpu.failed) return -1;
    if (!data || !out || n < 29 || n > 20+256*9 || (n-20)%9 || !valid(data,n) ||
        w < 3 || h < 3 || w > 8192 || h > 8192 || w*h > 8294400 || len != w*h*3 ||
        data[0] <= 0) return 1;
    const size_t count = (n-20)/9;
    Particle particles[256];
    float params[20];
    for (int i = 0; i < 20; i++) params[i] = data[i];
    for (size_t i = 0; i < count; i++) {
        const double *p = data + 20 + i*9;
        if (p[2] < .00001 || p[2] > 1e8) return 1;
        particles[i] = (Particle){{p[0],p[1],p[2],p[3]},
                                  {p[4],p[5],p[6],p[7]},
                                  {p[8],0,0,0}};
    }
    bind_buffer(SAMPLES, sizeof(particles));
    glBufferSubData(SSBO, 0, count*sizeof(Particle), particles);
    bind_buffer(DENSITY, w*h*4);
    bind_buffer(BULK, (w/4+4)*(h/4+4)*4);
    bind_buffer(OUTPUT, w*h*4);
    if (glGetError()) return fail_device();
    glUseProgram(gpu.build);
    glUniform1i(0,w);
    glUniform1i(1,h);
    glUniform1i(2,count);
    glDispatchCompute((w+15)/16,(h+15)/16,1);
    glMemoryBarrier(STORAGE_BARRIER);
    glUseProgram(gpu.shade);
    glUniform1i(0,w);
    glUniform1i(1,h);
    for (I i=0; i<5; i++) glUniform4fv(3+i,1,params+4*i);
    glDispatchCompute((w+15)/16,(h+15)/16,1);
    return read_pixels(out,w*h,0);
}

// Each descriptor holds five vec4s. Validate the complete layout before
// dispatching. Overlapping panels occupy disjoint ranges of the atlas.
int32_t rb_glass(const double *data, size_t n, uint8_t *out, size_t len) {
    if (!gpu.live || gpu.failed) return -1;
    if (!data || !out || !n || n%20 || n>128*20 || !valid(data,n) ||
        !len || len%4 || len>8294400*4) return 1;
    size_t area = 0;
    for (size_t i = 0; i < n; i+=20) {
        const double *p = data+i;
        if (p[2]<1 || p[2]>8192 || p[3]<1 || p[3]>8192 || p[2]!=(U)p[2] || p[3]!=(U)p[3] ||
            p[6]<=0 || p[7]<=0 || p[15]<=0 || p[16]<=0 || p[17]<=0) return 1;
        area += (size_t)p[2]*(size_t)p[3];
    }
    if (area != len/4) return 1;
    bind_buffer(OUTPUT,len);
    if (glGetError()) return fail_device();
    glUseProgram(gpu.glass);
    U offset = 0;
    for (size_t i=0; i<n; i+=20) {
        float p[20];
        for (int j=0; j<20; j++) p[j]=data[i+j];
        glUniform1i(0,offset);
        for (I j=0; j<5; j++) glUniform4fv(1+j,1,p+4*j);
        glDispatchCompute(((U)p[2]+15)/16,((U)p[3]+15)/16,1);
        offset += (U)p[2]*(U)p[3];
    }
    return read_pixels(out,area,1);
}
#endif
