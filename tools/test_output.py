"""Run both built demos against emulated terminal replies on a Linux PTY."""
import fcntl
import os
import pty
import re
import select
import struct
import subprocess
import termios
import time
import unittest

from check_backend import ROOT, capture

ST = b"\x1b\\"
ACK = b"\x1b_Gi=31;OK" + ST
DA = b"\x1b[?61;4;6;7;14;21;22;23;24;28;32;42;52c"
TEXT = b"\x1b[?61;6;7;21;22;23;24;28;32;42c"
SIXEL = b'\x1bP0;1;0q"1;1;'
BLOCK = "▀".encode()


def decode_sixel(frame):
    """Decode the emitted RGB palette, color planes and run lengths independently."""
    width, height, payload = re.fullmatch(rb"(\d+);(\d+)(.*)", frame).groups()
    w, h = int(width), int(height)
    indices = [-1] * (w*h)
    colors = {}
    x = y = 0
    tokens = re.compile(rb"#(\d+)(?:;2;(\d+);(\d+);(\d+))?|\$|-|(?:!(\d+))?([?-~])")
    at = 0
    while at < len(payload):
        match = tokens.match(payload, at)
        if not match:
            raise ValueError(f"Unexpected SIXEL command at {at}")
        at = match.end()
        if match[0] == b"$":
            x = 0
        elif match[0] == b"-":
            x = 0
            y += 6
        elif match[1]:
            color = int(match[1])
            if match[2]:
                colors[color] = bytes(round(int(match[i])*2.55) for i in (2, 3, 4))
        else:
            count = int(match[5] or 1)
            bits = match[6][0] - 63
            if x+count > w or count == 0:
                raise ValueError("Column outside the frame")
            for row in range(6):
                if bits & (1 << row):
                    if y+row >= h:
                        raise ValueError("Row outside the frame")
                    i = (y+row)*w+x
                    indices[i:i+count] = [color]*count
            x += count
    if not 1 <= len(colors) <= 256 or max(colors) > 255:
        raise ValueError("Invalid palette")
    # Missing pixels or undefined colors also fail the lookup.
    return w, h, b"".join(colors[index] for index in indices)


class TerminalOutput(unittest.TestCase):
    def render(self, name, marker, replies=(), mode="auto", pixels=(1280, 720), cell="", resize=False, display=""):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 36, 128, *pixels))
        before = termios.tcgetattr(slave)
        env = dict(os.environ, TERM="xterm-256color", RENDER_DEBUG="1", RENDER_CELL=cell,
                   RENDER_PROTOCOL=mode, RENDER_BACKEND="cpu", RENDER_DISPLAY_CELL=display)
        with subprocess.Popen([ROOT / "examples" / name / name], stdin=slave, stdout=slave,
                              stderr=subprocess.PIPE, env=env) as proc:
            data = bytearray()
            deadline = time.monotonic()+6

            def read_until(token):
                start = 0
                while data.find(token, start) < 0:
                    start = max(0, len(data)-len(token))
                    left = deadline-time.monotonic()
                    if left <= 0 or not select.select([master], [], [], left)[0]:
                        self.fail(f"{name} timed out waiting for {token!r}, tail {data[-80:]!r}")
                    data.extend(os.read(master, 65536))

            try:
                if mode == "auto":
                    read_until(b"\x1b[c")
                    self.assertIn(b"a=q,t=d,f=24;", data)
                    for reply in replies:
                        os.write(master, reply)
                        time.sleep(.004)
                read_until(marker)
                if resize:
                    # An unmeasured SIXEL terminal first shows an ANSI preview.
                    # The new PTY metrics should upgrade it without a second probe.
                    size = struct.pack("HHHH", 31, 128, 1280, 620)
                    fcntl.ioctl(slave, termios.TIOCSWINSZ, size)
                    read_until(SIXEL)
                os.write(master, b"q")
                read_until(b"\x1b[?1049l")
                self.assertEqual(proc.wait(timeout=2), 0)
                log = proc.stderr.read()
            finally:
                if proc.poll() is None:
                    proc.kill()
        self.assertEqual(before, termios.tcgetattr(slave))
        if mode != "auto":
            self.assertNotIn(b"a=q", data)
        if marker != b"a=T,":
            self.assertNotIn(b"a=T,", data)
            self.assertNotIn(b"a=d,", data)
        return bytes(data), log

    def test_split_kitty_ack_wins_and_preserves_keys(self):
        data, log = self.render("liquid", b"a=T,", (ACK[:5], ACK[5:]+DA+b"p"))
        self.assertIn(b"PAUSED", data)
        self.assertIn(b"protocol: kitty", log)
        self.assertIn(b"a=d,d=I", data)

    def test_split_windows_report_and_pixel_quality(self):
        data, log = self.render("braki", SIXEL, (DA[:16], DA[16:32], DA[32:]+b"\x1b[6;20;10t"),
                                pixels=(0, 0))
        self.assertIn(b"protocol: sixel", log)
        w, h, rgb = decode_sixel(data.split(SIXEL)[1].split(ST)[0])
        self.assertEqual((w, h), (1280, 720))
        reference, _, _ = capture("braki", RENDER_BACKEND="cpu")
        errors = [abs(a-b) for a, b in zip(rgb, reference, strict=True)]
        print(f"Braki SIXEL channel error: mean {sum(errors)/len(errors):.2f}, max {max(errors)}")
        self.assertLess(sum(errors)/len(errors), 3)
        self.assertLess(max(errors), 65)

    def test_forced_sixel_scales_fixed_canvas_and_partial_band(self):
        data, _ = self.render("liquid", SIXEL, mode="sixel", pixels=(0, 0), cell="10x20")
        w, h, _ = decode_sixel(data.split(SIXEL)[1].split(ST)[0])
        self.assertEqual((w, h), (1280, 640))

    def test_resize_supplies_missing_sixel_geometry(self):
        data, log = self.render("braki", BLOCK, (DA,), pixels=(0, 0), resize=True)
        self.assertEqual(data.count(b"a=q,t=d"), 1)
        self.assertIn(b"protocol: sixel", log)
        w, h, _ = decode_sixel(data.split(SIXEL)[1].split(ST)[0])
        self.assertEqual((w, h), (1100, 618))

    def test_virtual_sixel_grid(self):
        data, log = self.render("braki", SIXEL, (DA,), display="14x32")
        self.assertIn(b"display=14.0x32.0", log)
        self.assertIn(b"canvas=1280x731", log)
        self.assertEqual(decode_sixel(data.split(SIXEL)[1].split(ST)[0])[:2], (1280, 640))

    def test_ansi_edit_and_code_view(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        env = dict(os.environ, RENDER_PROTOCOL="ansi", RENDER_BACKEND="cpu", RENDER_CELL="")
        size = struct.pack("HHHH", 39, 142, 1988, 1209)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, size)
        with subprocess.Popen([ROOT / "examples/braki/braki"], stdin=slave, stdout=slave,
                              stderr=subprocess.PIPE, env=env) as proc:
            def frame():
                data = bytearray()
                while not data.endswith(b"\x1b[0m"):
                    if not select.select([master], [], [], 3)[0]:
                        self.fail(f"Timed out reading ANSI frame {data[-80:]!r}")
                    data.extend(os.read(master, 65536))
                return re.sub(rb"\x1b\[[0-9;]*m", b"", data).decode()

            try:
                self.assertIn("Release version", frame())
                os.write(master, b"\t\rCompile\r")
                self.assertIn("Compile", frame())
                os.write(master, b"t")
                self.assertIn("n0 = io[Compile]", frame())
                size = struct.pack("HHHH", 24, 80, 1120, 744)
                fcntl.ioctl(slave, termios.TIOCSWINSZ, size)
                self.assertIn("diagram[Release pipeline]", frame())
                os.write(master, b"\x1b[B")
                self.assertIn("{n4:no} > {n6}", frame())
                os.write(master, b"q")
                self.assertEqual(proc.wait(timeout=3), 0)
            finally:
                if proc.poll() is None:
                    proc.kill()

    def test_ansi_fallbacks_and_override(self):
        for replies, mode in [((TEXT,), "auto"), ((), "auto"), ((), "ansi"),
                              ((b"\x1b_Gi=31;EINVAL" + ST + TEXT,), "auto")]:
            with self.subTest(replies=replies, mode=mode):
                data, log = self.render("braki", BLOCK, replies, mode)
                self.assertIn(b"protocol: ansi", log)
                plain = re.sub(rb"\x1b\[[0-9;]*m", b"", data).decode()
                for label in ("Release version", "Review code", "Build package", "Canvas", "Code"):
                    self.assertIn(label, plain)
                self.assertIn("╭─", plain)
                self.assertIn("↓", plain)
                self.assertNotIn(SIXEL, data)


if __name__ == "__main__":
    unittest.main()
