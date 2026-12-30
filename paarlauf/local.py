"""Shared plan scheduling and atomic JSON replacement for local runs."""

import json
import os
import random
import tempfile
from contextlib import contextmanager, suppress
from pathlib import Path


@contextmanager
def locked(directory):
    import fcntl

    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def schedule(pairs, seed, ids=("A", "B")):
    rng = random.Random(seed)
    slots = []
    for rep in range(1, pairs + 1):
        for name in rng.sample(ids, len(ids)):
            slot_id = f"{name}{rep}" if len(name) == 1 else f"{name}-{rep}"
            slots.append({"id": slot_id, "variant_id": name, "repetition": rep, "position": len(slots) + 1})
    return slots


def save_source(path, source):
    """Create a private source file once, without following an existing link."""
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as out:
        out.write(source.encode("utf-8"))


def persist(path: Path, value: object) -> None:
    """Replace a journal atomically, removing private staging data if writing fails."""
    staged = tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
    try:
        with staged:
            json.dump(value, staged, indent=2, allow_nan=False)
            staged.flush()
            os.fsync(staged.fileno())
        os.replace(staged.name, path)
    except BaseException:
        with suppress(FileNotFoundError):
            os.unlink(staged.name)
        raise

    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
