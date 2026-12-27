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


def require(condition, message):
    # These are CLI acceptance criteria and must survive python -O.
    if not condition:
        raise SystemExit(message)


def capture(name, **settings):
    env = dict(os.environ, TERM="xterm-kitty", RENDER_PROTOCOL="kitty", RENDER_GPU_DEBUG="1", RENDER_CELL="")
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
                require(proc.returncode == 0, f"{name} exited with {proc.returncode}\n{log}")
                require(saved == termios.tcgetattr(slave), f"{name} left the PTY modified")
                require(data.endswith(b"\x1b[?1049l"), f"{name} did not restore the screen")
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(master)
        os.close(slave)
    count = data.count(b"a=T,")
    if name == "liquid":
        require(b"PAUSED" in data and count >= 2, "missing paused Liquid frame")
        data = data[data.index(b"PAUSED"):]
    payload = bytearray()
    for more, chunk in CHUNK.findall(data):
        payload.extend(base64.b64decode(chunk, validate=True))
        if more == b"0":
            break
    rgb = zlib.decompress(payload)
    require(len(rgb) == (768*384 if name == "liquid" else 1280*720)*3,
            f"{name} produced an unexpected frame size")
    return rgb, log, count


def check(name, kernel, require_gpu):
    cpu, log, _ = capture(name, RENDER_BACKEND="cpu")
    require("CPU (requested)" in log, f"{name} ignored forced CPU mode\n{log}")
    fallback, log, _ = capture(name, LIBGL_ALWAYS_SOFTWARE="1")
    require("CPU (hardware unavailable)" in log and cpu == fallback,
            f"{name} failed the software fallback check\n{log}")
    auto, log, count = capture(name)
    print(name, *[line for line in log.splitlines() if line.startswith("render.blood")])
    if "backend: GPU " not in log:
        require(not require_gpu, f"{name} required a GPU but selected CPU\n{log}")
        require("CPU (hardware unavailable)" in log and cpu == auto,
                f"{name} automatic fallback differs from forced CPU\n{log}")
        return
    require(count > 0 and re.search(rf"{kernel}={count}\b", log) and "failed=0" in log,
            f"{name} expected {count} completed {kernel} batches\n{log}")
    # Compare the actual frame after text, overlays and RGB quantization.
    errors = [abs(a-b) for a, b in zip(cpu, auto)]
    mean, peak = sum(errors)/len(errors), max(errors)
    print(f"{name} mean channel error {mean:.5f}/255, peak {peak}/255")
    require(mean < .1 and peak <= 8, f"{name} GPU output differs from CPU")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-gpu", action="store_true", help="fail if auto selects CPU")
    args = parser.parse_args()
    check("liquid", "field", args.require_gpu)
    check("braki", "glass", args.require_gpu)
