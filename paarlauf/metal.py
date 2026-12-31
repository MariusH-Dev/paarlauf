"""Lichtspur: original, bounded audiovisual tasks for Apple GPUs."""

import hashlib
import json
import platform
import tempfile
import time
from pathlib import Path

from . import ram, score
from .process import run_process
from .report import require
from .runner import Stopped

SUITE = "ram-metal-v1"
CHECKS = ["source-size", "frame-change", "audio-variation"]
WORKER = Path(__file__).with_name("metal_worker.m")
BRIEFS = {
    4: "Lass Lichtspuren wie Glühwürmchen über einem See kreisen. Aus einzelnen Impulsen entsteht ein gemeinsamer Rhythmus.",
    16: "Ein Lichternetz wächst aus der Dunkelheit zu einer Hafenstadt. Fenster spiegeln sich im Wasser. Lass den Klang mit der Stadt erwachen.",
    64: "Zeige eine Reise durch eine Polarnacht. Ein Sternenfeld wird zu Polarlichtern, die sich in einer Eislandschaft spiegeln. Verknüpfe Klangfarbe und Bewegung.",
}


def supported():
    return platform.system() == "Darwin" and platform.machine() == "arm64"


def instructions(kib):
    require(kib in ram.LIMITS, "Metal size")
    return score.RULES + f"\nScore budget: {1024 * kib} UTF-8 bytes including whitespace and comments."


def library():
    return [
        dict(
            id=f"lichtspur-{kib}",
            category="Bild & Musik",
            level="Apple Metal",
            summary=brief,
            contract=instructions(kib),
            settings=dict(
                name=f"Lichtspur · Metal · {kib} KiB",
                renderer=SUITE,
                ram_kib=kib,
                repo=None,
                function="render",
                source=score.STARTER,
                task=brief + " Gestalte 60 Sekunden in drei erkennbaren Phasen mit fließenden Übergängen. "
                "Synchronisiere Bild und Ton. Verwende nur eigene Motive und eigene Musik.",
                checks=json.dumps(CHECKS),
                a="direct",
                b="direct",
                wall_s=300,
                usd=2,
            ),
        )
        for kib, brief in BRIEFS.items()
    ]


def environment():
    # Keep compiler and harness changes distinct even when prompts remain unchanged.
    code = WORKER.read_bytes() + Path(score.__file__).read_bytes()
    return f"Apple Metal · macOS {platform.mac_ver()[0]} · " + hashlib.sha256(code).hexdigest()


class Renderer:
    """Build the trusted host in a private directory for this experiment only."""

    def __init__(self, directory, control):
        require(supported(), "Apple Silicon")
        self.executable = str(Path(directory) / "lichtspur")
        command = [
            "/usr/bin/clang",
            "-O2",
            "-fobjc-arc",
            "-framework",
            "Foundation",
            "-framework",
            "Metal",
            "-o",
            self.executable,
            str(WORKER.resolve()),
        ]
        status, _ = run_process(command, b"", time.monotonic() + 45, control)
        require(status == 0, "Metal compiler")
        status, output = run_process([self.executable, "--probe"], b"", time.monotonic() + 15, control)
        require(status == 0, "Metal probe")
        probe = json.loads(output)
        require(isinstance(probe, dict), "Metal probe data")
        self.device = probe.get("device")
        require(
            isinstance(self.device, str)
            and self.device.startswith("Apple ")
            and self.device.isprintable()
            and len(self.device) < 128,
            "Metal device",
        )

    def render(self, source, evidence, control):
        evidence.update(language="metal", device=self.device, bytes=len(source.encode()))
        if evidence["bytes"] > evidence["limit"]:
            evidence["status"] = "oversize"
            return None
        try:
            functions = score.translate(source)
        except ValueError as exc:
            evidence["status"] = "formula"
            if str(exc).startswith("line "):
                evidence["error_line"] = int(str(exc).split()[1])
            return None
        # The model cannot provide a shader, host arguments, filenames or native code.
        status, output = run_process(
            [self.executable],
            functions.encode("ascii"),
            time.monotonic() + 30,
            control,
            output_limit=ram.SIZE + 2048,
        )
        if status != 0:
            evidence["status"] = "runtime"
            return None
        header, _, capture = output.partition(b"\n")
        require(len(header) <= 2048 and len(capture) == ram.SIZE, "Metal capture")
        metadata = json.loads(header)
        require(
            isinstance(metadata, dict) and metadata.get("device") == self.device, "Metal device consistency"
        )
        for key in ("build_ns", "buffer_bytes"):
            require(type(metadata.get(key)) is int and metadata[key] > 0, "Metal measurements")
            evidence[key] = metadata[key]
        for key in ("samples_ns", "gpu_samples_ns"):
            samples = metadata.get(key)
            require(
                isinstance(samples, list)
                and len(samples) == 3
                and all(type(n) is int and 0 < n <= 30_000_000_000 for n in samples),
                "Metal times",
            )
            evidence[key] = samples
        evidence["gpu_ns"] = sorted(evidence["gpu_samples_ns"])[1]
        evidence["min_ns"], evidence["render_ns"], evidence["max_ns"] = sorted(evidence["samples_ns"])
        evidence["status"] = "ok"
        return capture


def check(args):
    """Run an offline calibration, or measure an explicit, local formula score."""
    if args.score:
        require(args.score.stat().st_size <= 65536, "score size")
        source = args.score.read_bytes().decode("utf-8")
    else:
        # A calibration signal, not a scored model attempt.
        source = score.STARTER.replace("a = 0", "a = 0.02 * sin(2*pi*220*t)")
    try:
        with tempfile.TemporaryDirectory() as work:
            renderer = Renderer(work, lambda: None)
            evidence = dict(suite=SUITE, limit=args.kib * 1024, calibration=args.score is None)
            capture = renderer.render(source, evidence, lambda: None)
            if capture is not None:
                evidence["movement"], evidence["sound"] = ram.metrics(capture)
            return evidence
    except Stopped as exc:
        raise ValueError("Metal check timed out") from exc


def commands(sub):
    p = sub.add_parser("metal-check", help="check the Mac GPU or measure a local Lichtspur score offline")
    p.add_argument("--score", type=Path)
    p.add_argument("--kib", type=int, choices=ram.LIMITS, default=16)
    p.set_defaults(run=check)
