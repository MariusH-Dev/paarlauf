"""Native MorphDemo contract. Only the disposable Linux worker compiles or runs source."""

import json
import re
import time
import uuid

from .report import require

SUITE = "ram-native-v1"
CHECKS = ["object-size", "frame-change", "audio-variation"]
LANGUAGES = {"c": "C17", "cpp": "C++17", "asm": "GNU Assembler"}
STARTER = """// Interface only. Choose your own implementation.
void render(int frame, unsigned char *rgb, short *audio);
// 128 × 72 RGB, 15 fps. 800 signed mono samples per frame."""
HEADER = 512
FAILURES = ("language", "build", "oversize", "runtime")


def target(platform):
    targets = {"linux/arm64": "Linux AArch64 (AAPCS64)", "linux/amd64": "Linux x86-64 (System V ABI)"}
    require(platform in targets, "native platform")
    return targets[platform]


def instructions(kib):
    language = (
        "Independently choose C17, C++17 or GNU assembly and the implementation technique that best meet "
        "the artistic task and object budget. Within those constraints minimize median time "
        "over three fresh runs, including startup and output."
    )
    return (
        language
        + " Return source only. First line must be // language: c, // language: cpp or // language: asm "
        "matching your choice. Implement void render(int frame, unsigned char *rgb, short *audio) "
        "with normal language linkage. No main. For assembly, target worker_target, export render "
        "with the C ABI, and use position-independent GNU assembler source without preprocessing. "
        "The language marker is removed before assembly. For C/C++ include required standard headers. "
        f"The entire relocatable object file must fit {kib * 1024} bytes (GCC -Os for C/C++), "
        "including symbols and relocations. C++ has no exceptions or RTTI. Linux, one CPU, no GPU. "
        "Optimize for fast offline rendering of 900 frames (0..899, 15 fps) with continuous "
        "motion and music each second. Each call gets zeroed 128x72 packed RGB (row-major) and "
        "800 signed 16-bit mono samples at 12000 Hz. State may persist. Avoid rapid flashes. "
        "Use only computation and the given buffers. No external assets, I/O, threads or processes."
    )


# Literal script passed as a fixed argument. Candidate text only ever travels over stdin.
PROGRAM = r'''
import json, os, re, subprocess as sp, sys, time
data = json.load(sys.stdin)
clock = time.monotonic_ns
formats = {"c": "c", "cpp": "c++", "asm": "assembler"}
main = b"""
#include <stdio.h>
#include <string.h>
void render(int, unsigned char *, short *);
int main(void) {
    unsigned char rgb[128*72*3];
    short audio[800];
    for(int frame=0; frame<900; ++frame) {
        memset(rgb, 0, sizeof rgb);
        memset(audio, 0, sizeof audio);
        render(frame, rgb, audio);
        if(fwrite(rgb, sizeof rgb, 1, stdout)!=1 || fwrite(audio, sizeof audio, 1, stdout)!=1)
            return 1;
    }
    if(fflush(stdout)) return 1;
    /* Hold the process while the supervisor reads its post-exec memory high-water mark. */
    (void)getchar();
    return 0;
}
"""

def compile_demo(lang, source, result, limit):
    cmd = ["/usr/bin/gcc", "-Os"]
    if lang == "cpp":
        cmd = ["/usr/bin/g++", "-Os", "-std=gnu++17", "-fno-exceptions", "-fno-rtti"]
    elif lang == "c":
        cmd.append("-std=gnu17")
    def build(args, text):
        sp.run(cmd+args, input=text, stdout=sp.DEVNULL, stderr=sp.DEVNULL, check=True)
    start = clock()
    try:
        build(["-c", "-x", formats[lang], "-", "-o", "/tmp/render.o"], source)
        result["bytes"] = os.stat("/tmp/render.o").st_size
        if result["bytes"] > limit:
            return "oversize"
        harness = "c++" if lang == "cpp" else "c"
        build(["/tmp/render.o", "-x", harness, "-", "-lm", "-Wl,-z,noexecstack", "-o", "/build/demo"], main)
        result["binary_bytes"] = os.stat("/build/demo").st_size
    except sp.CalledProcessError:
        return "build"
    finally:
        result["build_ns"] = clock()-start
    return "ok"

def record(result):
    video, audio = bytearray(), bytearray()
    start = clock()
    with sp.Popen(["/build/demo"], stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL) as proc:
        for i in range(900):
            video.extend(proc.stdout.read(27648))
            audio.extend(proc.stdout.read(1600))
        if len(video)!=24883200 or len(audio)!=1440000:
            return "runtime", ()
        # wait4's ru_maxrss can include the Python parent's address space before exec.
        with open(f"/proc/{proc.pid}/status", "rb") as info:
            high_water = re.search(rb"VmHWM:\s+(\d+) kB", info.read())
        proc.stdin.close()
        if proc.stdout.read(1):
            proc.kill()
            return "runtime", ()
        _, status, usage = os.wait4(proc.pid, 0)
        proc.returncode = os.waitstatus_to_exitcode(status)
        if proc.returncode:
            return "runtime", ()
    result.setdefault("samples_ns", []).append(clock()-start)
    result.setdefault("cpu_us", []).append(round((usage.ru_utime+usage.ru_stime)*1000000))
    result.setdefault("rss_kib", []).append(int(high_water[1]) if high_water else 0)
    return "ok", (video, audio)

if data.get("probe"):
    for lang in formats:
        source = (b".text\n.globl render\nrender:\n ret\n" if lang=="asm"
                  else b"void render(int i,unsigned char*r,short*a){}")
        if compile_demo(lang, source, {}, 4096)!="ok":
            sys.exit(1)
        sp.run(["/build/demo"], stdin=sp.DEVNULL, stdout=sp.DEVNULL, check=True)
    print("ready")
else:
    result, capture = {}, ()
    result["status"] = compile_demo(data["language"], data["source"].encode(), result, data["limit"])
    if result["status"]=="ok":
        for trial in range(3):
            result["status"], capture = record(result)
            if result["status"]!="ok":
                break
            if trial<2:
                capture = ()
    sys.stdout.buffer.write(json.dumps(result).encode().ljust(512))
    for block in capture:
        sys.stdout.buffer.write(block)
'''


def verify(docker, control):
    raw = docker.run(uuid.uuid4().hex, "native", {"probe": True}, time.monotonic() + 15, control)
    require(raw == b"ready\n", "native toolchain")


def language_of(source):
    marker = re.fullmatch(r"//\s*language:\s*([a-z]+)\s*", source.partition("\n")[0])
    return marker[1] if marker and marker[1] in LANGUAGES else None


def render(docker, source, evidence, deadline, control):
    language = language_of(source)
    if not language:
        evidence["status"] = "language"
        return None
    evidence["language"] = language
    if language == "asm":
        source = source.partition("\n")[2].rstrip("\r\n") + "\n"
    payload = dict(source=source, language=language, limit=evidence["limit"])
    raw = docker.run(uuid.uuid4().hex, "native", payload, deadline, control)
    require(len(raw) >= HEADER, "native result")
    meta = json.loads(raw[:HEADER])
    require(
        isinstance(meta, dict) and meta.get("status") in ("ok", "build", "oversize", "runtime"),
        "native status",
    )
    status = meta["status"]
    for key in ("bytes", "build_ns"):
        if key == "bytes" and status == "build" and key not in meta:
            continue
        require(type(meta.get(key)) is int and 0 < meta[key] <= 30_000_000_000, "native measurement")
        evidence[key] = meta[key]
    require((evidence.get("bytes", 0) > evidence["limit"]) == (status == "oversize"), "object size")
    evidence["status"] = status
    if status != "ok":
        require(len(raw) == HEADER, "unexpected recording")
        return None
    samples = meta.get("samples_ns")
    require(
        isinstance(samples, list)
        and len(samples) == 3
        and all(type(n) is int and 0 < n <= 30_000_000_000 for n in samples),
        "render times",
    )
    require(
        type(meta.get("binary_bytes")) is int and 0 < meta["binary_bytes"] <= 8 * 1024**2, "executable size"
    )
    for key, maximum in (("cpu_us", 30_000_000), ("rss_kib", 192 * 1024)):
        values = meta.get(key)
        require(
            isinstance(values, list)
            and len(values) == 3
            and all(type(n) is int and 0 <= n <= maximum for n in values),
            "resource samples",
        )
    evidence["binary_bytes"] = meta["binary_bytes"]
    evidence["cpu_samples_us"] = meta["cpu_us"]
    evidence["cpu_us"] = sorted(meta["cpu_us"])[1]
    evidence["rss_samples_kib"] = meta["rss_kib"]
    if all(meta["rss_kib"]):
        evidence["peak_rss_kib"] = max(meta["rss_kib"])
    evidence["samples_ns"] = samples
    evidence["min_ns"], evidence["render_ns"], evidence["max_ns"] = sorted(samples)
    return raw[HEADER:]
