"""Run the built editor on a Linux PTY without a graphics terminal."""
import argparse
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


def resize(cols, rows, cw=10, ch=20):
    size = struct.pack("HHHH", rows, cols, cols * cw, rows * ch)
    fcntl.ioctl(slave, termios.TIOCSWINSZ, size)


def receive(marker):
    data = bytearray()
    deadline = time.monotonic() + 5
    while marker not in data:
        if not select.select([master], [], [], max(0, deadline - time.monotonic()))[0]:
            raise AssertionError(f"missing {marker!r}, last bytes {data[-128:]!r}")
        data.extend(os.read(master, 65536))
    return data


def frame(keys=b"", size=(1280, 720)):
    if keys:
        os.write(master, keys)
    data = receive(b"m=0;")
    # The last chunk can be split across multiple PTY reads.
    if b"\x1b\\" not in data.split(b"m=0;")[-1]:
        data.extend(receive(b"\x1b\\"))
    chunks = re.findall(rb"\x1b_G[^;]*?m=[01];([^\x1b]*)\x1b\\", data)
    rgb = zlib.decompress(b"".join(base64.b64decode(chunk, validate=True) for chunk in chunks))
    header = re.search(rb"s=(\d+),v=(\d+),c=(\d+),r=(\d+),", data)
    w, h, cols, rows = map(int, header.groups())
    assert (w, h) == size and len(rgb) == w * h * 3
    if size == (2015, 1131):
        assert (cols, rows) == (155, 39)
    return rgb


def collect(seconds):
    data = bytearray()
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not select.select([master], [], [], max(0, deadline - time.monotonic()))[0]:
            break
        data.extend(os.read(master, 65536))
    return data


def animation():
    # The decision node has five incident wires. Measure only after the
    # fade completes. A PTY measures submitted frames, not screen refresh.
    os.write(master, b"\x1b[<35;104;25M")
    collect(0.85)
    start = time.monotonic()
    data = collect(1.0)
    duration = time.monotonic() - start
    count = data.count(b"_Ga=T,")
    assert count >= 2, "no sustained wire animation"
    patches = data.count(b"f=32,z=1,")
    assert (patches > 0) == (not args.full)
    print(f"2015x1131 decision hover: {count/duration:.1f} frames/s, "
          f"{len(data)/duration/1e6:.2f} MB/s, {patches} patches")
    os.write(master, b"m")
    collect(0.45)
    assert not collect(0.1), "motion toggle did not stop animation"


parser = argparse.ArgumentParser()
parser.add_argument("--full", action="store_true", help="disable cropped overlays")
args = parser.parse_args()
master, slave = pty.openpty()
resize(128, 36)
saved = termios.tcgetattr(slave)
with subprocess.Popen([Path(__file__).with_name("braki").resolve()],
                      stdin=slave, stdout=slave, stderr=slave,
                      env=dict(os.environ, TERM="xterm-kitty", RENDER_PROTOCOL="kitty", RENDER_CELL="",
                               RENDER_FULL_FRAMES="1" if args.full else "0")) as app:
    try:
        initial = frame()
        assert not collect(0.12), "redrew without input"
        # Pan Run tests past the left raster edge. A stuck glyph scanline
        # would time out here before the return drag or any exit key.
        assert frame(b"h\x1b[<0;91;15M\x1b[<32;41;15M\x1b[<0;41;15m") != initial
        assert frame(b"\x1b[<0;41;15M\x1b[<32;91;15M\x1b[<0;91;15mv") == initial
        move = b"\x1b[<35;33;10M"
        assert frame(move) != initial
        os.write(master, move)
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
        assert frame(size=(800, 460)) != code
        resize(182, 39, 13, 29)
        native = frame(size=(2015, 1131))
        resize(182, 39, 0, 0)
        receive(b"\x1b[14t")
        os.write(master, b"\x1b[6;2")
        time.sleep(.005)
        assert frame(b"9;13t", (2015, 1131)) == native
        # The Canvas tab maps back to logical x=610, y=28 on this grid.
        canvas = frame(b"\x1b[<0;88;2M\x1b[<0;88;2m", (2015, 1131))
        assert canvas != native and frame(b"t", (2015, 1131)) == native
        frame(b"t", (2015, 1131))
        animation()
        os.write(master, b"q")
        receive(b"\x1b[?1049l")
        assert app.wait(timeout=3) == 0 and termios.tcgetattr(slave) == saved
    finally:
        if app.poll() is None:
            app.kill()
        os.close(master)
        os.close(slave)
print("Editor PTY checks passed")
