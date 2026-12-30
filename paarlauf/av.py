"""Inspect recorded audiovisual observations. No binary loading or media playback."""

import hashlib
import math
import re
import struct
from pathlib import Path

from .report import (
    STATUSES,
    group_attempts,
    label,
    number,
    read_input,
    record,
    require,
    validate_plan,
)

CPU = "cpu-av-mac-v1"
MORPH = "morphdemo-v1.1"
SUITES = (CPU, MORPH)
SCORES = ("movement", "music", "sync", "coherence")
COMMON = ("built", "movement", "audible", "standalone")
METRICS = (
    "init_ms",
    "peak_bytes",
    "cpu_s",
    "median_ms",
    "p95_ms",
    "missed",
    "underruns",
    "clipped",
    "drift_ms",
    "frames",
    "sample_pairs",
)


def human(reviews):
    reviewers = set()
    require(isinstance(reviews, list), "reviews")
    for review in reviews:
        record(review, "review", ("reviewer", *SCORES))
        label(review["reviewer"], "reviewer")
        require(review["reviewer"] not in reviewers, "reviewer")
        reviewers.add(review["reviewer"])
        for k in SCORES:
            number(review[k], k, integer=True, minimum=1)
            require(review[k] <= 5, k)
    return [k for k in SCORES if len({r[k] for r in reviews}) > 1]


def recordings(items):
    seen = set()
    require(isinstance(items, list), "recordings")
    for item in items:
        record(item, "recording", ("id", "sha256", "width", "height", "duration_s", "evidence_id"))
        for k in ("id", "evidence_id"):
            label(item[k], k)
            require(re.fullmatch("[a-zA-Z0-9_-]{1,128}", item[k]), k)
        require(item["id"] not in seen, "recording.id")
        seen.add(item["id"])
        label(item["sha256"], "sha256")
        require(re.fullmatch("[0-9a-f]{64}", item["sha256"]), "sha256")
        for k in ("width", "height", "duration_s"):
            number(item[k], k, integer=k != "duration_s")
            require(item[k] > 0, k)


def assess(plan, row):
    cpu = plan["suite"] == CPU
    host_keys = ("os", "arch", "gpu", "environment")
    obs = row.get("observations")
    if row["status"] != "completed" and not obs:
        return {
            "attempt_id": row["attempt_id"],
            "adaptation": True,
            "technical": "failed" if row["status"] else "unknown",
            "failed": [row["status"]] if row["status"] else [],
            "unknown": ["observations"],
            "host": None,
            "artifacts": [],
            "disagreements": [],
            "reviews": [],
            "recordings": [],
        }
    record(obs, "observations", ("host", "artifacts", "reviews", "recordings"))
    host = obs["host"]
    record(host, "host", (*host_keys, "exclusive"))
    for k in host_keys:
        label(host[k], k)
    failed, unknown = [], []

    def check(key, value):
        require(value is None or type(value) is bool, key)
        if value is None:
            unknown.append(key)
        elif not value:
            failed.append(key)

    check("exclusive", host["exclusive"])
    check("environment", host["environment"] == plan["conditions"]["environment"])
    check(
        "host",
        (host["os"], host["arch"]) == ("macOS", "arm64")
        if cpu
        else (host["os"], host["arch"], host["gpu"]) == ("NixOS", "x86_64", "RTX 5090"),
    )
    if row["status"] is None:
        unknown.append("attempt")
    elif row["status"] != "completed":
        failed.append(row["status"])
    classes = ("cpu",) if cpu else ("65536", "16384", "4096")
    flags = COMMON + (
        ("cpu_only", "timed_live") if cpu else ("auto_exit", "escape", "realtime", "spec_passed")
    )
    seen = set()
    require(isinstance(obs["artifacts"], list), "artifacts")
    for item in obs["artifacts"]:
        record(
            item,
            "artifact",
            ("class", "status"),
            (*flags, "bytes", "duration_s", *(METRICS if cpu else ())),
        )
        name = item["class"]
        require(name in classes and name not in seen, "artifact.class")
        seen.add(name)
        prefix = name + "."
        require(item["status"] in STATUSES, "artifact.status")
        if item["status"] != "completed":
            failed.append(prefix + item["status"])
        for key in flags:
            check(prefix + key, item.get(key))
        for key in ("bytes", "duration_s", *(METRICS if cpu else ())):
            value = item.get(key)
            if value is None:
                unknown.append(prefix + key)
                continue
            number(
                value,
                key,
                integer=key
                in ("bytes", "peak_bytes", "frames", "sample_pairs", "missed", "underruns", "clipped"),
            )
            if key == "bytes":
                check(prefix + key, value > 0 if cpu else value == int(name))
            elif key == "duration_s":
                check(prefix + key, value == 60 if cpu else 50 <= value <= 70)
            elif key in ("frames", "sample_pairs"):
                check(prefix + key, value == (1800 if key == "frames" else 2880000))
    failed.extend(k + ".missing" for k in classes if k not in seen)
    recordings(obs["recordings"])
    return {
        "attempt_id": row["attempt_id"],
        "adaptation": True,
        "technical": "failed" if failed else "unknown" if unknown else "passed",
        "failed": failed,
        "unknown": unknown,
        "host": host,
        "artifacts": obs["artifacts"],
        "disagreements": human(obs["reviews"]),
        "reviews": obs["reviews"],
        "recordings": obs["recordings"],
    }


def inspect(args):
    plan = read_input(args.plan, "plan")
    validate_plan(plan)
    require(plan["suite"] in SUITES, "AV suite")
    rows = read_input(args.attempts, "attempts")
    # Inspect before acceptance. A claimed pass is never sufficient for reporting.
    group_attempts(plan, rows, inspect_av=True)
    return {
        "schema_version": 1,
        "study_id": plan["study_id"],
        "suite": plan["suite"],
        "assessments": [assess(plan, row) for row in rows],
    }


def scan(video, audio):
    """Bounded offline scan of packed RGBA8 and little-endian stereo f32 pairs."""
    frame_size = 640 * 360 * 4
    frames = pairs = clipped = 0
    movement = audible = partial = False
    first = None
    hashes = [hashlib.sha256(), hashlib.sha256()]
    while frame := video.read(frame_size):
        require(frames < 1800, "extra frames")
        hashes[0].update(frame)
        if len(frame) != frame_size:
            partial = True
            break
        if first is None:
            first = frame
        elif not movement:
            movement = any(first[i::4] != frame[i::4] for i in range(3))
        frames += 1
    while block := audio.read(1600 * 8):
        require(pairs < 2880000, "extra audio")
        hashes[1].update(block)
        partial |= len(block) % 8 != 0
        pairs += len(block) // 8
        for (sample,) in struct.iter_unpack("<f", block[: len(block) // 8 * 8]):
            require(math.isfinite(sample), "PCM sample")
            audible |= abs(sample) > 0.0001
            clipped += abs(sample) > 1
    return {
        "frames": frames,
        "sample_pairs": pairs,
        "partial": partial,
        "movement": movement,
        "audible": audible,
        "clipped": clipped,
        "rgba_sha256": hashes[0].hexdigest(),
        "pcm_sha256": hashes[1].hexdigest(),
    }


def capture(args):
    require(args.rgba.is_file() and args.pcm.is_file(), "regular capture files")
    with args.rgba.open("rb") as video, args.pcm.open("rb") as audio:
        return scan(video, audio)


def commands(sub):
    p = sub.add_parser("av", help="inspect recorded technical and human AV evidence")
    p.add_argument("plan", type=Path)
    p.add_argument("attempts", type=Path)
    p.set_defaults(run=inspect)
    p = sub.add_parser("scan", help="scan raw 640x360 RGBA8 and stereo float32 captures")
    p.add_argument("rgba", type=Path)
    p.add_argument("pcm", type=Path)
    p.set_defaults(run=capture)
