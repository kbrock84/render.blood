"""Regression tests for EGL ownership and the GPU verification CLI on Linux."""
import ctypes as c
import fcntl
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import sys
import tempfile
import termios
import unittest

ROOT = Path(__file__).resolve().parents[1]


class BackendTests(unittest.TestCase):
    def test_optimized_python_still_requires_gpu(self):
        env = dict(os.environ, LIBGL_ALWAYS_SOFTWARE="1")
        run = subprocess.run([sys.executable, "-O", ROOT / "tools/check_backend.py", "--require-gpu"],
                             env=env, capture_output=True, text=True, timeout=60)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("required a GPU but selected CPU", run.stderr)

    def test_repeated_sessions(self):
        # No EGL preload in this child. Each session renders one stationary
        # frame, then waits for our key before opening the next session.
        with tempfile.TemporaryDirectory() as tmp:
            probe = Path(tmp) / "probe"
            subprocess.run(["blood", "build", "--release", "-o", probe],
                           cwd=ROOT / "tools/session_probe", check=True, timeout=180)
            master, slave = pty.openpty()
            try:
                fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 18, 64, 640, 360))
                env = dict(os.environ, TERM="xterm-kitty", RENDER_PROTOCOL="kitty", RENDER_GPU_DEBUG="1", RENDER_CELL="")
                env.pop("RENDER_BACKEND", None)
                with tempfile.TemporaryFile() as log, subprocess.Popen(
                        [probe], stdin=slave, stdout=slave, stderr=log, env=env) as app:
                    try:
                        proc = Path(f"/proc/{app.pid}")
                        samples = []
                        for _ in range(8):
                            data = bytearray()
                            while b"m=0;" not in data:
                                self.assertTrue(select.select([master], [], [], 15)[0],
                                                "session did not present a frame")
                                data.extend(os.read(master, 65536))
                            samples.append(tuple(len(os.listdir(proc / key)) for key in ("task", "fd")))
                            os.write(master, b"q")
                        self.assertEqual(app.wait(timeout=10), 0)
                    finally:
                        if app.poll() is None:
                            app.kill()
                    log.seek(0)
                    output = log.read().decode()
            finally:
                os.close(master)
                os.close(slave)

        # Sessions 3 and 5 respectively disable compute and replace the canvas.
        # Both must still release the device and allow the next acquisition.
        self.assertEqual(output.count("render.blood backend:"), 8, output)
        if "backend: GPU" in output:
            self.assertEqual(output.count("backend: GPU"), 8, output)
            self.assertEqual(output.count("glass=1 failed=0"), 8, output)
        # Allow small driver fluctuations after warmup, never a pool per open.
        for counts in zip(*samples[1:]):
            self.assertLessEqual(counts[-1], counts[0] + 2, samples)

    def test_egl_coexistence(self):
        try:
            egl = c.CDLL("libEGL.so.1")
        except OSError:
            self.skipTest("EGL is unavailable")
        egl.eglGetCurrentDisplay.restype = c.c_void_p
        egl.eglGetCurrentContext.restype = c.c_void_p
        egl.eglMakeCurrent.argtypes = [c.c_void_p] * 4
        with tempfile.TemporaryDirectory() as tmp:
            lib = Path(tmp) / "backend.so"
            subprocess.run(["cc", "-std=c11", "-shared", "-fPIC", ROOT / "gpu/backend.c",
                            "-ldl", "-o", lib], check=True)
            driver = c.CDLL(str(lib))
            driver.rb_stop.restype = None
            # Use a separate instance of the native loader as a host application.
            # Both instances share the system EGL display, but own distinct contexts.
            host_lib = Path(tmp) / "host.so"
            host_lib.write_bytes(lib.read_bytes())
            host = c.CDLL(str(host_lib))
            host.rb_stop.restype = None
            if host.rb_start() != 0:
                self.skipTest("no surfaceless EGL OpenGL 4.3 context")
            try:
                display = egl.eglGetCurrentDisplay()
                context = egl.eglGetCurrentContext()
                api = egl.eglQueryAPI()
                self.assertTrue(display and context)
                # A probe on the same thread must leave the host bound.
                self.assertNotEqual(driver.rb_start(), 0)
                driver.rb_stop()
                self.assertEqual(egl.eglGetCurrentContext(), context)
                self.assertEqual(egl.eglGetCurrentDisplay(), display)
                self.assertEqual(egl.eglQueryAPI(), api)

                # The display is shared even when no context is current.
                self.assertTrue(egl.eglMakeCurrent(display, None, None, None))
                self.assertTrue(egl.eglBindAPI(0x30A0))  # EGL_OPENGL_ES_API
                for _ in range(2):
                    self.assertEqual(driver.rb_start(), 0)
                    self.assertNotEqual(egl.eglGetCurrentContext(), context)
                    driver.rb_stop()
                    driver.rb_stop()
                    self.assertEqual(egl.eglQueryAPI(), 0x30A0)
                    self.assertIsNone(egl.eglGetCurrentContext())
                self.assertTrue(egl.eglBindAPI(api))
                self.assertTrue(egl.eglMakeCurrent(display, None, None, context))
                self.assertEqual(egl.eglGetCurrentContext(), context)

                # Host takes the thread back while the renderer is live.
                # Its desktop GL selection must survive renderer teardown.
                self.assertTrue(egl.eglMakeCurrent(display, None, None, None))
                self.assertTrue(egl.eglBindAPI(0x30A0))
                self.assertEqual(driver.rb_start(), 0)
                self.assertTrue(egl.eglBindAPI(api))
                self.assertTrue(egl.eglMakeCurrent(display, None, None, context))
                driver.rb_stop()
                self.assertEqual(egl.eglGetCurrentContext(), context)
                self.assertEqual(egl.eglGetCurrentDisplay(), display)
                self.assertEqual(egl.eglQueryAPI(), api)
            finally:
                driver.rb_stop()
                host.rb_stop()


if __name__ == "__main__":
    unittest.main()
