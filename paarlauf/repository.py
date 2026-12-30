"""Replay recorded multi-file changes against a pinned Git commit in disposable workers.

The controller reads the explicit source files of one commit through Git plumbing only.
It never checks out, writes refs, runs hooks or applies filters. Each recorded variant
replaces some of those files. A fresh offline worker loads the resulting snapshot in
memory and returns call results. Hidden expectations stay in the controller.
"""

import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from .exchange import canonical, digest
from .local import locked, persist
from .replay import check_control
from .report import read_float, record, require, unique_fields
from .runner import IMAGE, Docker, Stopped, checked, create_args

EVALUATOR = "js-modules-v1"
WALL = 30
MAX_FILES = 16
MAX_FILE = 65536
MAX_INPUT = 262144
PATH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)*\.js")
NAME = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]{0,63}")
VARIANT = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,15}")
TASK = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
COMMIT = re.compile(r"[0-9a-f]{40}")

# Runs only inside the worker. Relative CommonJS requires resolve within the snapshot.
# Every call starts with an empty module cache, so checks cannot share module state.
SCRIPT = r"""
const files = input.files
const resolve = (from, request) => {
  if (!/^\.\.?\//.test(request)) throw new Error('external module')
  const parts = from.split('/').slice(0, -1)
  for (const part of request.split('/')) {
    if (part === '.' || part === '') continue
    if (part === '..') { if (!parts.length) throw new Error('outside snapshot'); parts.pop() }
    else parts.push(part)
  }
  const path = parts.join('/')
  return path.endsWith('.js') ? path : path + '.js'
}
return input.calls.map(call => {
  const cache = new Map()
  const load = path => {
    if (!Object.prototype.hasOwnProperty.call(files, path)) throw new Error('missing module')
    if (cache.has(path)) return cache.get(path).exports
    const module = {exports: {}}
    cache.set(path, module)
    Function('module', 'exports', 'require', files[path])(
      module, module.exports, request => load(resolve(path, request)))
    return module.exports
  }
  try {
    const fn = load(call.module)[call.export]
    if (typeof fn !== 'function') return {error: 'export'}
    const value = fn(...call.args)
    return {value: value === undefined ? null : value}
  } catch (e) {
    return {error: 'throw'}
  }
})
"""


def worker_args(job, seconds):
    """Reuse the hardened runtime worker and swap only its inline program."""
    args = create_args(job, "runtime", seconds)
    require(args[-2] == "-e", "worker command")
    args[-1] = (
        "const input=JSON.parse(require('fs').readFileSync(0,'utf8'));"
        "const result=(()=>{\n"
        + SCRIPT
        + "\n})();if(result!==undefined)console.log(JSON.stringify(result))"
    )
    return args


class Worker(Docker):
    def run_modules(self, job, data, deadline, control):
        payload = json.dumps(data).encode()
        require(len(payload) <= MAX_INPUT, "worker input")
        control()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise Stopped("timeout")
        try:
            cid = checked(self.cmd + worker_args(job, remaining))
            require(re.fullmatch("[a-f0-9]{64}", cid), "container ID")
            details = json.loads(checked(self.cmd + ["inspect", cid]))[0]
            require(
                not details.get("Mounts")
                and not details["HostConfig"]["Privileged"]
                and details["HostConfig"]["NetworkMode"] == "none"
                and details["HostConfig"]["ReadonlyRootfs"],
                "container isolation",
            )
            control()
            if time.monotonic() >= deadline:
                raise Stopped("timeout")
            return self.attach(cid, payload, "runtime", deadline, control)
        finally:
            self.clean(job)


class Repository:
    """Read-only Git access without user or system config, hooks, locks or prompts."""

    def __init__(self, path):
        require(path.is_dir(), "repository directory")
        self.path = path.resolve()
        self.env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "LC_ALL": "C",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
            # No transport at all: no lazy fetch of promisor objects, no protocol.
            "GIT_ALLOW_PROTOCOL": "",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_CEILING_DIRECTORIES": str(self.path.parent),
        }
        top = self.git("rev-parse", "--show-toplevel").decode().strip()
        require(Path(top).resolve() == self.path, "repository root")

    def git(self, *args, limit=MAX_FILE):
        cmd = [
            "git",
            "--no-optional-locks",
            "--no-replace-objects",
            "--literal-pathspecs",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.hooksPath=" + os.devnull,
            "-C",
            str(self.path),
            *args,
        ]
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                env=self.env,
                timeout=10,
                check=True,
            )
        except (subprocess.SubprocessError, OSError):
            raise ValueError("Git read failed; check the repository, commit and paths") from None
        require(len(proc.stdout) <= limit, "git output size")
        return proc.stdout

    def commit(self, base):
        require(isinstance(base, str) and COMMIT.fullmatch(base), "base commit")
        resolved = self.git("rev-parse", "--verify", "--end-of-options", base + "^{commit}")
        require(resolved.decode().strip() == base, "base commit")

    def read(self, base, path):
        entry = self.git("ls-tree", "-z", "--full-tree", base, "--", path).split(b"\0")[0]
        meta, _, name = entry.partition(b"\t")
        parts = meta.split()
        # Regular files only: symlinks (120000), submodules and trees are rejected.
        require(
            name.decode() == path
            and len(parts) == 3
            and parts[0] in (b"100644", b"100755")
            and parts[1] == b"blob",
            "regular file " + path,
        )
        raw = self.git("cat-file", "blob", parts[2].decode(), limit=MAX_FILE)
        try:
            return raw.decode("utf-8")
        except UnicodeError:
            raise ValueError("invalid encoding in " + path) from None

    def fingerprint(self):
        """Hash HEAD, refs and the index without invoking filters or status."""
        index = Path(
            self.git("rev-parse", "--path-format=absolute", "--git-path", "index").decode().strip()
        )
        try:
            head = self.git("rev-parse", "--verify", "-q", "HEAD^{commit}")
        except ValueError:
            head = b""  # unborn branch
        refs = self.git("for-each-ref", "--format=%(refname) %(objectname)", limit=1 << 22)
        state = hashlib.sha256(head + b"\0" + refs + b"\0")
        if index.is_file():
            state.update(index.read_bytes())
        return state.hexdigest()


def load(path, limit, name):
    require(path.is_file(), name + " file")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    require(0 < len(raw) <= limit, name + " size")
    try:
        return json.loads(
            raw.decode("utf-8"), object_pairs_hook=unique_fields, parse_float=read_float
        ), hashlib.sha256(raw).hexdigest()
    except (UnicodeError, ValueError, RecursionError):
        raise ValueError(name + ": expected UTF-8 JSON with unique fields") from None


def validate_task(task):
    # "prompt" is the visible assignment for repo-experiment; repo-replay ignores it.
    record(task, "task", ("schema_version", "task_id", "base", "files"), ("prompt",))
    require(type(task["schema_version"]) is int and task["schema_version"] == 1, "schema_version")
    require(isinstance(task["task_id"], str) and TASK.fullmatch(task["task_id"]), "task_id")
    files = task["files"]
    require(isinstance(files, list) and 1 <= len(files) <= MAX_FILES, "task files (1-16)")
    for path in files:
        require(
            isinstance(path, str) and PATH.fullmatch(path) and ".." not in path.split("/"), "task file path"
        )
    # Hash only after every entry is known to be a string.
    require(len(set(files)) == len(files), "unique task files")
    if "prompt" in task:
        require(
            isinstance(task["prompt"], str)
            and task["prompt"].strip()
            and len(task["prompt"].encode()) <= 8192,
            "task prompt",
        )


def validate_candidates(candidates, files):
    record(candidates, "candidates", ("schema_version", "variants"))
    require(
        type(candidates["schema_version"]) is int and candidates["schema_version"] == 1, "schema_version"
    )
    variants = candidates["variants"]
    require(isinstance(variants, list) and 2 <= len(variants) <= 4, "variants (2-4)")
    ids = set()
    for variant in variants:
        record(variant, "variant", ("id", "files"))
        require(
            isinstance(variant["id"], str)
            and VARIANT.fullmatch(variant["id"])
            and variant["id"] not in ids,
            "variant id",
        )
        ids.add(variant["id"])
        validate_files(variant["files"], files)


def validate_files(changed, files):
    """A patch replaces whole task files. Keys are checked as strings before any set logic."""
    require(isinstance(changed, dict) and len(changed) <= MAX_FILES, "variant files")
    for path, source in changed.items():
        require(isinstance(path, str) and path in files, "variant file path")
        require(isinstance(source, str) and len(source.encode()) <= MAX_FILE, "variant source")


def validate_checks(checks, files):
    require(isinstance(checks, list) and 1 <= len(checks) <= 32, "checks (1-32)")
    for check in checks:
        record(check, "check", ("module", "export", "args", "expected"))
        require(check["module"] in files, "check module")
        require(isinstance(check["export"], str) and NAME.fullmatch(check["export"]), "check export")
        require(isinstance(check["args"], list), "check args")
        canonical(check["expected"])


def normal(value):
    """JSON has one number type: 90 and 90.0 match, true and 1 do not."""
    if type(value) is float and value.is_integer():
        return int(value)
    if isinstance(value, list):
        return [normal(v) for v in value]
    if isinstance(value, dict):
        return {k: normal(v) for k, v in value.items()}
    return value


def evaluate(worker, job, files, checks, control):
    calls = [{k: c[k] for k in ("module", "export", "args")} for c in checks]
    outputs = worker.run_modules(job, {"files": files, "calls": calls}, time.monotonic() + WALL, control)
    require(
        isinstance(outputs, list)
        and len(outputs) == len(checks)
        and all(isinstance(o, dict) and len(o) == 1 and o.keys() <= {"value", "error"} for o in outputs),
        "worker result",
    )
    # The controller compares canonical JSON; a thrown error or missing export is a defect.
    return sum(
        "value" not in out or canonical(normal(out["value"])) != canonical(normal(check["expected"]))
        for out, check in zip(outputs, checks, strict=True)
    )


class Inputs:
    """Validated task, hidden checks and the committed base files of one repository."""

    def __init__(self, **values):
        self.__dict__.update(values)


def prepare(args, control):
    task, task_hash = load(args.task, 16384, "task")
    validate_task(task)
    checks, checks_hash = load(args.checks, 65536, "checks")
    validate_checks(checks, task["files"])
    control()
    repo = Repository(args.repo)
    before = repo.fingerprint()
    repo.commit(task["base"])
    base = {}
    for path in task["files"]:
        control()
        base[path] = repo.read(task["base"], path)
    return Inputs(
        task=task,
        task_sha256=task_hash,
        checks=checks,
        checks_sha256=checks_hash,
        repo=repo,
        before=before,
        base=base,
    )


def replay(args):
    def control():
        check_control(args.control, WALL * 4)

    try:
        control()
        candidates, candidates_hash = load(args.candidates, MAX_INPUT, "candidates")
        inputs = prepare(args, control)
        validate_candidates(candidates, inputs.task["files"])
        task, checks, base, repo, before = (
            inputs.task,
            inputs.checks,
            inputs.base,
            inputs.repo,
            inputs.before,
        )
        fingerprint = {
            "task_sha256": inputs.task_sha256,
            "candidates_sha256": candidates_hash,
            "hidden_checks": inputs.checks_sha256,
            "base": task["base"],
            "snapshot_sha256": digest(base),
            "image": IMAGE,
            "evaluator": EVALUATOR,
        }
        args.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with locked(args.directory), tempfile.TemporaryDirectory() as config:
            result = run(
                args.directory / "repository.json",
                Worker(config),
                task,
                candidates,
                base,
                checks,
                fingerprint,
                control,
            )
            result["repo_unchanged"] = repo.fingerprint() == before
            persist(args.directory / "repository.json", result)
            control()
            return result
    except Stopped:
        raise ValueError("queue paused, cancelled or unauthorized") from None


def run(path, worker, task, candidates, base, checks, fingerprint, control):
    if path.exists():
        result, _ = load(path, 1 << 20, "repository result")
        require(
            isinstance(result, dict) and result.get("inputs") == fingerprint,
            "changed repository inputs; use a new directory",
        )
        for row in result["variants"]:
            if row["status"] is None:
                worker.clean(row["attempt_id"])
                row.update(status="failed", interrupted=True)
        persist(path, result)
    else:
        result = {
            "schema_version": 1,
            "task_id": task["task_id"],
            "base": task["base"],
            "inputs": fingerprint,
            "platform": None,
            "repo_unchanged": None,
            "variants": [],
            "judge_s": 0,
        }
    if all(row["status"] for row in result["variants"]) and len(result["variants"]) == len(
        candidates["variants"]
    ):
        return result
    result["platform"] = worker.verify()["platform"]
    control()
    done = {row["id"] for row in result["variants"]}
    for variant in candidates["variants"]:
        if variant["id"] in done:
            continue
        files = {**base, **variant["files"]}
        job = uuid.uuid4().hex
        row = {
            "id": variant["id"],
            "attempt_id": job,
            "status": None,
            "accepted": None,
            "defects": None,
            "checks": len(checks),
            "files_changed": sorted(p for p, s in variant["files"].items() if s != base[p]),
            "snapshot_sha256": digest(files),
            "elapsed_s": None,
        }
        result["variants"].append(row)
        persist(path, result)
        start = time.monotonic()
        try:
            defects = evaluate(worker, job, files, checks, control)
            control()
            row.update(status="completed", accepted=not defects, defects=defects)
        except Stopped as exc:
            row["status"] = str(exc)
        except (OSError, ValueError, RecursionError):
            row["status"] = "failed"
        worker.clean(job)
        row["elapsed_s"] = round(time.monotonic() - start, 6)
        result["judge_s"] = round(result["judge_s"] + row["elapsed_s"], 6)
        persist(path, result)
        if row["status"] == "cancelled":
            # A revoked or paused queue ends the whole run, not just this variant.
            raise Stopped("cancelled")
    return result


def commands(sub):
    p = sub.add_parser("repo-replay", help="evaluate recorded multi-file changes on a pinned Git commit")
    p.add_argument("directory", type=Path)
    p.add_argument("--control", required=True, type=Path, help="local queue permission file")
    p.add_argument("--repo", required=True, type=Path, help="local Git repository, read only")
    p.add_argument("--task", required=True, type=Path)
    p.add_argument("--candidates", required=True, type=Path)
    p.add_argument("--checks", required=True, type=Path, help="hidden checks, never sent to workers")
    p.set_defaults(run=replay)
    from . import repo_experiment

    repo_experiment.commands(sub)
