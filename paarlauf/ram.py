"""Fixed-size RGB and PCM recordings for native, Metal and legacy JS submissions."""

import hashlib
import time
import uuid

from . import native
from .local import persist, save_source
from .report import require

SUITE = "ram-av-v1"
LIMITS = (4, 16, 64)
FRAME = 128 * 72 * 3
FRAMES = 15 * 60
SAMPLES = 12000 * 60
SIZE = FRAME * FRAMES + SAMPLES * 2
CHECKS = ["source-size", "frame-change", "audio-variation"]
STARTER = """function render(frame, rgb, audio) {
  // 128 × 72 RGB, 15 fps. 800 signed mono samples per frame.
}"""
PROGRAM = """
const render = Function(input.source + '\\n;return render')()
const out = Buffer.alloc(128*72*3*900+720000*2)
for(let i=0;i<900;i++){
  const rgb=new Uint8ClampedArray(128*72*3), audio=new Int16Array(800)
  render(i,rgb,audio)
  out.set(rgb,i*rgb.length)
  out.set(new Uint8Array(audio.buffer),900*rgb.length+i*1600)
}
process.stdout.write(out)
"""


def instructions(kib):
    return (
        f"Return only JavaScript source (maximum {kib * 1024} UTF-8 bytes), no markdown. "
        "Define synchronous render(frame, rgb, audio). Called for integer frames 0..899 at 15 fps. "
        "Fill a fresh Uint8ClampedArray rgb (128x72 row-major packed RGB, 0..255) and a fresh "
        "Int16Array audio (800 mono samples at 12000 Hz, signed 16-bit) on every call. "
        "State may persist between frames. No imports, tools, DOM, files, timers or external assets. "
        "Both motion and sound must continue through every second. Avoid rapid flashes."
    )


def metrics(raw):
    require(isinstance(raw, bytes) and len(raw) == SIZE, "RAM capture size")
    # Inspect the recorded signal outside the worker. DC and static frames do not count.
    frames = memoryview(raw)[: FRAME * FRAMES]
    samples = memoryview(raw)[FRAME * FRAMES :].cast("h")
    motion = sound = True
    for start in range(0, FRAMES, 15):
        block = frames[start * FRAME : (start + 15) * FRAME]
        motion &= block[:-FRAME] != block[FRAME:]
        audio = samples[start * 800 : (start + 15) * 800]
        sound &= max(audio) - min(audio) >= 256
    return motion, sound


def evaluate(worker, directory, source, kib, control, observations, *, compiled=False, gpu=False):
    extension = (
        {"c": "c", "cpp": "cpp", "asm": "s"}.get(native.language_of(source), "txt") if compiled else "js"
    )
    if gpu:
        extension = "txt"
    save_source(directory / ("solution." + extension), source)
    start = time.monotonic()
    encoded = source.encode()
    evidence = dict(limit=kib * 1024, movement=None, sound=None)
    observations["ram"] = evidence
    evidence["source_sha256"] = hashlib.sha256(encoded).hexdigest()
    raw = None
    if gpu:
        raw = worker.render(source, evidence, control)
    elif compiled:
        raw = native.render(worker, source, evidence, start + 30, control)
    else:
        evidence["bytes"] = len(encoded)
        if len(encoded) <= evidence["limit"]:
            raw = worker.run(uuid.uuid4().hex, "ram", {"source": source}, start + 30, control)
    if raw is not None:
        control()
        evidence["movement"], evidence["sound"] = metrics(raw)
        evidence["sha256"] = hashlib.sha256(raw).hexdigest()
        (directory / "capture.bin").write_bytes(raw)
        defects = 2 - int(evidence["movement"]) - int(evidence["sound"])
    else:
        defects = 1
    verdict = dict(
        status="completed",
        accepted=not defects,
        defects=defects,
        judge_cost_usd=0,
        judge_s=round(time.monotonic() - start, 6),
    )
    persist(directory / "judgment.json", dict(verdict, evidence=evidence))
    return verdict
