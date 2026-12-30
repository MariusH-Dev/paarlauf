"""Trusted synthetic CPU producer for the macOS timing and capture harness."""

import hashlib
import math
import platform
import statistics
import struct
import time
from contextlib import contextmanager
from pathlib import Path

from .report import require


@contextmanager
def reserve(path):
    """Participating inference and playback processes must take the same lock."""
    import fcntl

    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def tick(index):
    phase = index * math.tau / 240
    x = round(300 * (1 + math.sin(phase)))
    y = round(160 * (1 + math.cos(phase)))
    dark = bytes((12, 24, 46, 255))
    light = bytes((247, 185, 74, 255))
    line = dark * x + light * 40 + dark * (600 - x)
    frame = dark * (640 * y) + line * 40 + dark * (640 * (320 - y))
    pcm = bytearray(1600 * 8)
    for i in range(1600):
        t = (index * 1600 + i) / 48000
        tone = 0.3 * math.sin(math.tau * 220 * t) + 0.1 * math.sin(math.tau * 330 * t)
        struct.pack_into("<ff", pcm, i * 8, tone * (1 - x / 600), tone * x / 600)
    return frame, pcm


def demo(args):
    import resource

    require(platform.system() == "Darwin" and platform.machine() == "arm64", "Apple Silicon host")
    with reserve(args.device_lock):
        start = time.monotonic()
        cpu_start = time.process_time()
        video, audio = hashlib.sha256(), hashlib.sha256()
        timings = []
        missed = 0
        for index in range(1800):
            before = time.monotonic()
            frame, pcm = tick(index)
            require(len(frame) == 921600 and len(pcm) == 12800, "tick")
            video.update(frame)
            audio.update(pcm)
            elapsed = time.monotonic() - before
            timings.append(elapsed * 1000)
            wait = start + (index + 1) / 30 - time.monotonic()
            if wait < 0:
                missed += 1
            else:
                time.sleep(wait)
        wall = time.monotonic() - start
        return {
            "schema_version": 1,
            "origin": "synthetic",
            "suite": "cpu-av-mac-v1",
            "host": {"os": "macOS", "arch": "arm64", "exclusive": None},
            "rgba_sha256": video.hexdigest(),
            "pcm_sha256": audio.hexdigest(),
            "artifact": {
                "class": "cpu",
                "status": "completed",
                "built": True,
                "bytes": Path(__file__).stat().st_size,
                "duration_s": 60,
                "standalone": True,
                "frames": 1800,
                "sample_pairs": 2880000,
                "timed_live": True,
                "cpu_only": None,
                "init_ms": None,
                "median_ms": statistics.median(timings),
                "p95_ms": sorted(timings)[1709],
                "missed": missed,
                "peak_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "cpu_s": time.process_time() - cpu_start,
                "underruns": None,
                "drift_ms": abs(wall - 60) * 1000,
                "clipped": 0,
                "movement": True,
                "audible": True,
            },
        }


def commands(sub):
    p = sub.add_parser("av-demo", help="time 60 seconds of synthetic CPU output on Apple Silicon")
    p.add_argument("--device-lock", type=Path, default=Path.home() / ".paarlauf" / "device.lock")
    p.set_defaults(run=demo)
