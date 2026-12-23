"""Compare deterministic Kitty RGB frames from both release examples on Linux."""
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

ROOT = Path(__file__).resolve().parents[1]
CHUNK = re.compile(rb"\x1b_G[^;]*?m=([01]);([^\x1b]*)\x1b\\")


def capture(name, **settings):
    env = dict(os.environ, TERM="xterm-kitty", RENDER_GPU_DEBUG="1", RENDER_CELL="")
    env.pop("RENDER_BACKEND", None)
    env.update(settings)
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 36, 128, 1280, 720))
    saved = termios.tcgetattr(slave)
    try:
        with subprocess.Popen([ROOT / "examples" / name / name], stdin=slave, stdout=slave,
                              stderr=subprocess.PIPE, env=env) as proc:
            data = bytearray()
            deadline = time.monotonic() + 20
            try:
                # Pause, reset and slice together for deterministic spray,
                # independent of startup time and simulation ticks.
                sent = False
                done = False
                while proc.poll() is None or select.select([master], [], [], 0)[0]:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"{name} did not render or exit")
                    if not select.select([master], [], [], .1)[0]:
                        continue
                    data.extend(os.read(master, 65536))
                    if done:
                        continue
                    if name == "liquid" and not sent and b"a=T," in data:
                        os.write(master, b"prx")
                        sent = True
                    start = data.find(b"PAUSED") if sent else 0
                    end = data.find(b"m=0;", start) if start >= 0 else -1
                    if end >= 0 and data.find(b"\x1b\\", end) >= 0:
                        os.write(master, b"q")
                        done = True
                log = proc.stderr.read().decode()
                assert proc.returncode == 0 and saved == termios.tcgetattr(slave), log
                assert data.endswith(b"\x1b[?1049l"), log
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(master)
        os.close(slave)
    count = data.count(b"a=T,")
    if name == "liquid":
        assert b"PAUSED" in data and count >= 2
        data = data[data.index(b"PAUSED"):]
    payload = bytearray()
    for more, chunk in CHUNK.findall(data):
        payload.extend(base64.b64decode(chunk, validate=True))
        if more == b"0":
            break
    rgb = zlib.decompress(payload)
    assert len(rgb) == (768*384 if name == "liquid" else 1280*720)*3
    return rgb, log, count


def check(name, kernel, require_gpu):
    cpu, log, _ = capture(name, RENDER_BACKEND="cpu")
    assert "CPU (requested)" in log, log
    fallback, log, _ = capture(name, GALLIUM_DRIVER="llvmpipe", LIBGL_ALWAYS_SOFTWARE="true")
    assert "CPU (hardware unavailable)" in log and cpu == fallback, log
    auto, log, count = capture(name)
    print(name, *[line for line in log.splitlines() if line.startswith("render.blood")])
    if "backend: GPU " not in log:
        assert not require_gpu and "CPU (hardware unavailable)" in log and cpu == auto, log
        return
    assert re.search(rf"{kernel}={count}\b", log) and "failed=0" in log, log
    # Compare the actual frame after text, overlays and RGB quantization.
    errors = [abs(a-b) for a, b in zip(cpu, auto)]
    mean, peak = sum(errors)/len(errors), max(errors)
    print(f"{name} mean channel error {mean:.5f}/255, peak {peak}/255")
    assert mean < .1 and peak <= 8


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-gpu", action="store_true", help="fail if auto selects CPU")
    args = parser.parse_args()
    check("liquid", "field", args.require_gpu)
    check("braki", "glass", args.require_gpu)
