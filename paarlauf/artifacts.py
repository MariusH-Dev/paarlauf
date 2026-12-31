"""Read local source as text or reveal known artifacts in Finder. Never launch a submission."""

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from collections import Counter

from . import agent_replay, metal, native, program, ram, workcopy
from .exchange import digest
from .experiment import LIVE_SUITES
from .report import record, require, unique_fields
from .study import read

NATIVE_SOURCES = ("solution.c", "solution.cpp", "solution.s", "solution.txt")
SOURCES = NATIVE_SOURCES + ("solution.js", "initial.js", "solution.py")
TEXT_FILES = SOURCES + ("review.json", "judgment.json")
MAX_SOURCE = 2 * 1024 * 1024
MAX_PATCH = 4 * 1024 * 1024


def available(folder, plan, attempts):
    if (
        plan["origin"] != "local"
        or plan["suite"] not in LIVE_SUITES
        or plan["suite"] == agent_replay.SUITE
        or folder.is_symlink()
        or any((folder / f).is_symlink() for f in ("plan.json", "attempts.json"))
    ):
        return {}
    files = {}
    allowed = ("solution.js", "initial.js", "review.json", "judgment.json")
    if plan["suite"] in (ram.SUITE, native.SUITE, metal.SUITE):
        source = NATIVE_SOURCES if plan["suite"] == native.SUITE else ("solution.js",)
        if plan["suite"] == metal.SUITE:
            source = ("solution.txt",)
        allowed = source + ("capture.bin", "judgment.json")
    if plan["suite"] == program.SUITE:
        allowed = program.SOURCES
    # A slot directory alone cannot identify one of several attempts.
    counts = Counter(row["slot_id"] for row in attempts)
    for spec in plan["slots"]:
        slot = spec["id"]
        if (
            counts[slot] != 1
            or not re.fullmatch("[A-H]", spec["variant_id"])
            or slot != spec["variant_id"] + str(spec["repetition"])
            or (folder / slot).is_symlink()
        ):
            continue
        for name in allowed:
            path = folder / slot / name
            if not path.is_symlink() and path.is_file():
                files.setdefault(slot, []).append(name)
    return files


def _study(workspace, studies, data):
    key, index, slot = data["id"], data["study"], data["slot"]
    require(
        isinstance(key, str)
        and re.fullmatch("[a-f0-9]{32}", key)
        and type(index) is int
        and 0 <= index <= len(studies)
        and isinstance(slot, str),
        "artifact selection",
    )
    folder = studies[index - 1] if index else workspace / key
    require(
        not folder.is_symlink()
        and all(not (folder / f).is_symlink() for f in ("plan.json", "attempts.json")),
        "study folder",
    )
    plan, rows, groups = read(folder)
    require(
        plan["study_id"] == key
        and plan["origin"] == "local"
        and plan["suite"] in LIVE_SUITES
        and slot in groups,
        "study identity",
    )
    return folder, plan, rows, groups[slot]


def _selection(workspace, studies, data, *, named=False):
    fields = ("id", "study", "slot")
    record(data, "artifact", fields + ("name",) if named else fields)
    require(isinstance(data["slot"], str) and re.fullmatch("[A-H]1", data["slot"]), "legacy slot")
    folder, plan, rows, _ = _study(workspace, studies, data)
    slot = data["slot"]
    names = available(folder, plan, rows).get(slot)
    require(names, "artifact missing")
    name = data["name"] if named else names[0]
    require(name in names, "artifact name")
    return (folder / slot / name).absolute()


def source(workspace, studies, data, *, named=False):
    path = _selection(workspace, studies, data, named=named)
    require(path.name in (TEXT_FILES if named else SOURCES), "text file")
    raw = _read(path.parent.parent, path.name, MAX_SOURCE, path.parent.name)
    return {"name": path.name, "text": raw.decode("utf-8")}


def _read(root, name, limit, slot=None):
    flags = os.O_RDONLY | os.O_NOFOLLOW
    folder = os.open(root, flags | os.O_DIRECTORY)
    try:
        if slot is not None:
            sub = os.open(slot, flags | os.O_DIRECTORY, dir_fd=folder)
            os.close(folder)
            folder = sub
        fd = os.open(name, flags | os.O_NONBLOCK, dir_fd=folder)
    finally:
        os.close(folder)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "regular source")
        raw = stream.read(limit + 1)
    require(len(raw) <= limit, "source size")
    return raw


def _patch(folder, row):
    # Only the validated journal ID becomes a filename. Patch keys stay in memory.
    attempt = row["attempt_id"]
    require(re.fullmatch("[a-f0-9]{32}", attempt), "patch identity")
    raw = _read(folder, attempt + ".patch.json", MAX_PATCH)
    patch = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
    obs = row.get("observations", {})
    project = "checkpoints" in obs
    require(
        isinstance(patch, dict)
        and len(patch) <= (1024 if project else 256)
        and sorted(patch) == obs.get("files_changed")
        and digest(patch) == obs.get("patch_sha256"),
        "patch integrity",
    )
    for path, change in patch.items():
        (workcopy.path if project else agent_replay.file_path)(path)
        record(change, "change", ("before", "after"))
        require(
            change["before"] != change["after"]
            and all(v is None or isinstance(v, str) for v in change.values()),
            "changed text",
        )
    return {"patch": patch}


def evidence(workspace, studies, data):
    """Bind the browser selection to the complete plan and journal before reading anything private."""
    record(data, "evidence", ("id", "study", "revision", "slot", "variant", "round", "attempt", "name"))
    folder, plan, rows, group = _study(workspace, studies, data)
    slot, attempt, name = data["slot"], data["attempt"], data["name"]
    spec = next(s for s in plan["slots"] if s["id"] == slot)
    require(
        data["revision"] == digest([plan, rows])
        and spec["variant_id"] == data["variant"]
        and type(data["round"]) is int
        and spec["repetition"] == data["round"]
        and type(attempt) is int
        and 1 <= attempt <= len(group),
        "evidence identity",
    )
    if plan["suite"] == agent_replay.SUITE:
        require(name == "patch.json", "patch selection")
        return _patch(folder, group[attempt - 1])
    names = available(folder, plan, rows).get(slot, [])
    require(name in names, "file selection")
    metadata = group[0].get("observations", {}).get("ram")
    if name == "capture.bin":
        raw = _read(folder, name, ram.SIZE, slot)
        require(
            len(raw) == ram.SIZE
            and isinstance(metadata, dict)
            and metadata.get("sha256") == hashlib.sha256(raw).hexdigest(),
            "recording hash",
        )
        return raw
    require(name in TEXT_FILES, "text selection")
    raw = _read(folder, name, MAX_SOURCE, slot)
    if plan["suite"] in (ram.SUITE, native.SUITE, metal.SUITE) and name in SOURCES:
        require(
            isinstance(metadata, dict) and metadata.get("source_sha256") == hashlib.sha256(raw).hexdigest(),
            "RAM source",
        )
    elif plan["suite"] == program.SUITE:
        metadata = group[0].get("observations", {}).get("program")
        require(
            isinstance(metadata, dict) and metadata.get("source_sha256") == hashlib.sha256(raw).hexdigest(),
            "program source",
        )
    elif name == "solution.js" and "judgment.json" in names:
        judgment = json.loads(
            _read(folder, "judgment.json", MAX_SOURCE, slot), object_pairs_hook=unique_fields
        )
        inputs = judgment.get("inputs") if isinstance(judgment, dict) else None
        require(
            isinstance(inputs, dict)
            and inputs.get("hidden_checks") == plan["conditions"]["hidden_checks"]
            and inputs.get("solution_sha256") == hashlib.sha256(raw).hexdigest(),
            "graded source",
        )
    return {"name": name, "text": raw.decode("utf-8")}


def reveal(workspace, studies, data):
    require(sys.platform == "darwin", "Finder")
    path = _selection(workspace, studies, data)
    try:
        subprocess.run(
            ["/usr/bin/open", "-R", str(path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=5,
        )
    except subprocess.SubprocessError:
        raise ValueError("Finder unavailable") from None
    return {"shown": True}
