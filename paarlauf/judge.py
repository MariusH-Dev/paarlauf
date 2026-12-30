"""Evaluate a small, single-file JavaScript function in fresh offline containers."""

import hashlib
import json
import tempfile
import time
import uuid
from pathlib import Path

from .exchange import canonical
from .local import locked, persist
from .replay import check_control
from .report import read_input, record, require
from .runner import IMAGE, Docker, Stopped

WALL = 30


def snapshot(path, limit):
    require(path.is_file(), "regular input file")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    require(0 < len(raw) <= limit, "file size")
    try:
        return raw.decode("utf-8"), hashlib.sha256(raw).hexdigest()
    except UnicodeError:
        raise ValueError("invalid input encoding") from None


def load_checks(path, source):
    raw, tests_hash = snapshot(path, 16384)
    from .report import read_float, unique_fields

    try:
        checks = json.loads(raw, object_pairs_hook=unique_fields, parse_float=read_float)
        canonical(checks)
    except (ValueError, RecursionError):
        raise ValueError("invalid checks") from None
    validate_checks(checks, source)
    return checks, tests_hash


def validate_checks(checks, source):
    require(isinstance(checks, list) and 1 <= len(checks) <= 16, "checks (1-16)")
    for test in checks:
        record(test, "check", ("input", "expected"))
        require(len(json.dumps({"source": source, "value": test["input"]})) <= 8192, "worker input")


def judge(args):
    def control():
        check_control(args.control, WALL)

    try:
        control()
        source, patch_hash = snapshot(args.solution, 4096)
        checks, tests_hash = load_checks(args.checks, source)
        fingerprint = {
            "solution_sha256": patch_hash,
            "hidden_checks": tests_hash,
            "image": IMAGE,
            "evaluator": "js-function-v1",
        }
        args.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with locked(args.directory), tempfile.TemporaryDirectory() as config:
            path = args.directory / "judgment.json"
            if path.exists():
                result = read_input(path, "judgment")
                require(
                    isinstance(result, dict) and result.get("inputs") == fingerprint,
                    "changed judgment inputs; use a new directory",
                )
                if result.get("status") is None:
                    Docker(config).clean(result["attempt_id"])
                    result["status"] = "failed"
                    persist(path, result)
            else:
                result = execute(Docker(config), path, fingerprint, source, checks, control)
            control()
            return result
    except Stopped:
        raise ValueError("queue paused, cancelled or unauthorized") from None


def execute(docker, path, fingerprint, source, checks, control):
    isolation = docker.verify()
    control()
    job = uuid.uuid4().hex
    result = {
        "schema_version": 1,
        "attempt_id": job,
        "inputs": fingerprint,
        "platform": isolation["platform"],
        "status": None,
        "accepted": None,
        "defects": None,
        "checks": len(checks),
        "judge_cost_usd": 0,
        "judge_s": None,
    }
    persist(path, result)
    start = time.monotonic()
    try:
        defects = 0
        for test in checks:
            actual = docker.run(
                job, "submission", {"source": source, "value": test["input"]}, start + WALL, control
            )
            # JSON comparison distinguishes booleans from integers and ignores key ordering.
            defects += canonical(actual) != canonical(test["expected"])
        control()
        result.update(status="completed", accepted=not defects, defects=defects)
    except Stopped as exc:
        result.update(status=str(exc))
    except (OSError, ValueError, RecursionError):
        result.update(status="failed")
    docker.clean(job)
    result["judge_s"] = round(time.monotonic() - start, 6)
    persist(path, result)
    return result


def commands(sub):
    p = sub.add_parser("judge", help="evaluate an authorized JS solve(value) in isolated workers")
    p.add_argument("directory", type=Path)
    p.add_argument("--control", required=True, type=Path)
    p.add_argument("--solution", required=True, type=Path)
    p.add_argument("--checks", required=True, type=Path)
    p.set_defaults(run=judge)
