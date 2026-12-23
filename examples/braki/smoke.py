"""Run the built editor on a Linux PTY without a graphics terminal."""
import base64
import fcntl
import os
from pathlib import Path
import pty
import re
import select
import struct
import subprocess
import termios
import time
import zlib


def resize(cols, rows):
    size = struct.pack("HHHH", rows, cols, cols * 10, rows * 20)
    fcntl.ioctl(slave, termios.TIOCSWINSZ, size)


def receive(marker):
    data = bytearray()
    deadline = time.monotonic() + 5
    while marker not in data:
        if not select.select([master], [], [], max(0, deadline - time.monotonic()))[0]:
            raise AssertionError(f"missing {marker!r}, last bytes {data[-128:]!r}")
        data.extend(os.read(master, 65536))
    return data


def frame(keys=b""):
    if keys:
        os.write(master, keys)
    data = receive(b"m=0;")
    # The last chunk can be split across multiple PTY reads.
    if b"\x1b\\" not in data.split(b"m=0;")[-1]:
        data.extend(receive(b"\x1b\\"))
    chunks = re.findall(rb"\x1b_G[^;]*?m=[01];([^\x1b]*)\x1b\\", data)
    rgb = zlib.decompress(b"".join(base64.b64decode(chunk, validate=True) for chunk in chunks))
    assert len(rgb) == 1280 * 720 * 3
    return rgb


master, slave = pty.openpty()
resize(128, 36)
saved = termios.tcgetattr(slave)
with subprocess.Popen([Path(__file__).with_name("braki").resolve()],
                      stdin=slave, stdout=slave, stderr=slave,
                      env=dict(os.environ, TERM="xterm-kitty")) as app:
    try:
        initial = frame()
        os.write(master, b"\x1b[<35;40;12M")
        assert not select.select([master], [], [], 0.25)[0], "idle motion redrew the editor"
        code = frame(b"t")
        assert code != initial and frame(b"t") == initial
        drag = frame(b"\x1b[<0;76;16M\x1b[<32;80;17M\x1b[<0;80;17m")
        assert drag != initial
        assert frame(b"\rpq\r") != drag
        assert frame(b"t") != code
        resize(30, 8)
        receive(b"Resize to")
        resize(80, 24)
        assert frame() != code
        os.write(master, b"q")
        receive(b"\x1b[?1049l")
        assert app.wait(timeout=3) == 0 and termios.tcgetattr(slave) == saved
    finally:
        if app.poll() is None:
            app.kill()
        os.close(master)
        os.close(slave)
print("Editor PTY checks passed")
