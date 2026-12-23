"""Regression tests for EGL ownership and the GPU verification CLI on Linux."""
import ctypes as c
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class BackendTests(unittest.TestCase):
    def test_optimized_python_still_requires_gpu(self):
        env = dict(os.environ, LIBGL_ALWAYS_SOFTWARE="1")
        run = subprocess.run([sys.executable, "-O", ROOT / "tools/check_backend.py", "--require-gpu"],
                             env=env, capture_output=True, text=True, timeout=60)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("required a GPU but selected CPU", run.stderr)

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
            finally:
                driver.rb_stop()
                host.rb_stop()


if __name__ == "__main__":
    unittest.main()
