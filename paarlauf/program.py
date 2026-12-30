"""One text program per contender. Expected answers stay in this controller."""

import hashlib
import json
import re
import time

from . import judge
from . import program_worker as worker
from .exchange import digest
from .local import save_source
from .report import label, record, require, unique_fields
from .terminal import emit

SUITE = "stdio-program-v1"
METRICS = ("wall_ns", "cpu_us", "rss_kib", "build_ns", "binary_bytes")
STATUSES = ("ok", "mismatch", "language", "size", "build", "runtime", "timeout", "output")
EXTENSIONS = {"python": "py", "js": "js", "c": "c", "cpp": "cpp"}
SOURCES = tuple("solution." + ext for ext in (*EXTENSIONS.values(), "txt"))


def instructions(spec):
    choices = ", ".join(f"{key} ({worker.LANGUAGES[key]})" for key in spec["languages"])
    limits = spec["limits"]
    target = (
        f"Use {choices}. Return source only."
        if len(spec["languages"]) == 1
        else f"Choose from {choices}. First line: language: <key> (use a listed lowercase key). "
        "Then source only."
    )
    return (
        f"Write one complete standalone Linux program. {target} "
        "At most 16384 UTF-8 bytes. No markdown or commentary. "
        "Read UTF-8 text from stdin once until EOF. Print only the requested UTF-8 answer "
        "(max 2048 bytes) to stdout. CRLF and LF are equivalent. One final newline is optional. "
        "The source field is a public JSON example with input and expected strings. "
        "Use the standard library only. No network, external files, packages or child processes. "
        f"Limits per test: {limits['cpus']} CPU, {limits['memory_mib']} MiB, "
        f"{limits['seconds']} seconds of program runtime. Every hidden test must pass."
    )


def validate(spec, example, checks):
    record(spec, "program", ("languages", "limits", "reference"))
    languages = spec["languages"]
    require(
        isinstance(languages, list)
        and 1 <= len(languages) <= len(worker.LANGUAGES)
        and all(isinstance(k, str) and k in worker.LANGUAGES for k in languages)
        and len(set(languages)) == len(languages),
        "available program languages",
    )
    worker.validate_limits(spec["limits"])
    ref = spec["reference"]
    record(ref, "reference", ("language", "source"))
    source = ref["source"]
    require(
        ref["language"] in languages
        and isinstance(source, str)
        and source.strip()
        and len(source.encode()) <= 16384
        and "\0" not in source,
        "reference program",
    )
    require(isinstance(checks, list) and 1 <= len(checks) <= 8, "program checks")
    inputs, labels = set(), set()
    for i, case in enumerate([example, *checks]):
        record(case, "program case", ("input", "expected") + (("label", "weight") if i else ()))
        for key in ("input", "expected"):
            value = case[key]
            require(
                isinstance(value, str)
                and len(value.encode()) <= 2048
                and "\0" not in value
                and "\r" not in value,
                "program " + key,
            )
        require(case["input"] not in inputs, "distinct public and hidden inputs")
        inputs.add(case["input"])
        if i:
            label(case["label"], "criterion")
            name = case["label"].casefold()
            require(len(case["label"]) <= 80 and name not in labels, "distinct criterion names")
            labels.add(name)
            require(type(case["weight"]) is int and 1 <= case["weight"] <= 100, "criterion weight")


def prepare(args, variants):
    require(
        args.repo is None and all(v["workflow"] in ("direct", "self-check") for v in variants),
        "program comparison",
    )
    example = json.loads(args.source, object_pairs_hook=unique_fields)
    checks = json.loads(judge.snapshot(args.checks, 65536)[0], object_pairs_hook=unique_fields)
    validate(args.program, example, checks)
    return checks, digest(checks)


def conditions(spec, checks, environment, source):
    return dict(
        rubric=digest(
            [
                SUITE,
                "exact text, optional final LF, all required",
                [[c["label"], c["weight"]] for c in checks],
            ]
        ),
        environment=environment + " " + digest([worker.PROGRAM, spec["limits"], spec["languages"]]),
        fixtures=digest([source, spec["reference"]]),
    )


def normalize(output):
    return output.replace("\r\n", "\n").removesuffix("\n")


def check(docker, control, language, source, case, limits):
    result = worker.run(docker, control, language, source, case["input"], limits)
    status = result["status"]
    if status == "ok" and normalize(result["stdout"]) != normalize(case["expected"]):
        status = "mismatch"
    return dict(status=status, **{k: result[k] for k in METRICS if k in result})


def prove(docker, control, args, checks):
    """Run a private reference on the public example, then each weighted case."""
    platform = docker.verify()["platform"]
    spec = args.program
    worker.verify(docker, control, spec["languages"], spec["limits"])
    ref = spec["reference"]
    for i, case in enumerate([json.loads(args.source), *checks]):
        result = check(docker, control, ref["language"], ref["source"], case, spec["limits"])
        if result["status"] != "ok":
            return dict(error=result["status"], case=i)
    control()
    args.proven_platform = platform
    return dict(
        platform=platform,
        languages=spec["languages"],
        limits=spec["limits"],
        points=sum(c["weight"] for c in checks),
        instructions=instructions(spec),
    )


def score(cases):
    earned = sum(c["weight"] for c in cases if c["status"] == "ok")
    total = sum(c["weight"] for c in cases)
    return dict(earned=earned, total=total, score=round(earned * 100 / total, 2))


def evaluate(docker, directory, raw, spec, checks, control, observations):
    start = time.monotonic()
    head, _, source = raw.partition("\n")
    match = re.fullmatch(r"language:\s*([a-z]+)\s*", head)
    languages = spec["languages"]
    language = match[1] if match and match[1] in languages else None
    if not match and len(languages) == 1:
        language, source = languages[0], raw
    failure = None
    if not language or not source.strip():
        failure, source = "language", raw
    if len(source.encode()) > 16384 or "\0" in source:
        failure = "size"
    cases = []
    evidence = observations["program"] = dict(language=language, cases=cases, limits=spec["limits"])
    if failure != "size":
        save_source(directory / ("solution." + EXTENSIONS.get(language, "txt")), source)
        evidence["source_sha256"] = hashlib.sha256(source.encode()).hexdigest()
    for i, case in enumerate(checks, 1):
        control()
        emit("Docker", f"Programm · Test {i} von {len(checks)}")
        result = (
            dict(status=failure)
            if failure
            else check(docker, control, language, source, case, spec["limits"])
        )
        cases.append(dict(label=case["label"], weight=case["weight"], **result))
    control()
    defects = sum(c["status"] != "ok" for c in cases)
    evidence.update(score(cases))
    verdict = dict(
        status="completed",
        accepted=not defects,
        defects=defects,
        judge_cost_usd=0,
        judge_s=round(time.monotonic() - start, 6),
    )
    return verdict, source if failure != "size" else None


def summary(evidence, count):
    """Project bounded fields from untrusted journal data. Recompute weighted totals."""
    if not isinstance(evidence, dict):
        return None
    try:
        cases = evidence.get("cases")
        language = evidence.get("language")
        require(language is None or language in tuple(worker.LANGUAGES), "language")
        limits = evidence.get("limits")
        worker.validate_limits(limits)
        require(isinstance(cases, list) and 1 <= len(cases) == count <= 8, "case results")
        for case in cases:
            record(case, "result", ("label", "weight", "status"), METRICS)
            label(case["label"], "criterion")
            require(
                len(case["label"]) <= 80
                and case["status"] in STATUSES
                and type(case["weight"]) is int
                and 1 <= case["weight"] <= 100,
                "result",
            )
            for key in METRICS:
                if key in case:
                    require(type(case[key]) is int and 0 <= case[key] < 2**53, "measurement")
        return dict(language=language, cases=cases, limits=limits, **score(cases))
    except ValueError:
        return None
