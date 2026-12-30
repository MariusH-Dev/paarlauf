"""Disposable Linux workers. No host mounts or network. Worker programs receive bounded JSON."""

import json
import math
import os
import re
import selectors
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from . import agent_worker, native, program_worker, ram
from .report import require

IMAGE = "node@sha256:8a34c4ab3ea2c5cd194f07e317b2a8f09461d3c8b05c4e34c8ccd56d56024c4d"
LABEL = "org.paarlauf.worker"
PROGRAMS = {
    "ram": ram.PROGRAM,
    "native": native.PROGRAM,
    "program": program_worker.PROGRAM,
    "implement": """
const op = input.direction === 'minimum' ? '>' : '<'
return input.source.replace('false', 'value ' + op + ' ' + input.limit)
""",
    "review": """
return {value: input.task.limit, expected: input.task.inclusive}
""",
    "repair": """
return input.source.replace(/([<>]) /, '$1= ')
""",
    "runtime": """
const check = Function(input.source + '; return eligible')()
return input.values.map(value => check(value))
""",
    "submission": r"""
const solve = Function(input.source + '\n;return solve')()
return solve(input.value)
""",
    "probe": r"""
const fs = require('fs'), os = require('os')
const read = path => fs.readFileSync(path, 'utf8').trim()
const limit = key => read('/sys/fs/cgroup/' + key)
const [quota, period] = limit('cpu.max').split(' ').map(Number)
const status = read('/proc/self/status')
const flags = fs.statfsSync('/tmp')
let readonly = false
try { fs.writeFileSync('/var/tmp/forbidden', 'test') } catch(e) { readonly = e.code === 'EROFS' }
return {
  isolated: input.every(p => !fs.existsSync(p)),
  network: Object.keys(os.networkInterfaces()).every(k => k === 'lo'),
  limited: quota > 0 && quota <= period && +limit('memory.max') <= 192*1024*1024 &&
           +limit('pids.max') <= 32 && flags.blocks * flags.bsize <= 8*1024*1024,
  unprivileged: process.getuid() === 65534 && /NoNewPrivs:\s+1/.test(status) &&
                /CapEff:\s+0+\n/.test(status) && /Seccomp:\s+2/.test(status),
  readonly
}
""",
    "child": r"""
const child = require('child_process').spawn('/bin/sleep', ['120'])
child.on('spawn', () => console.log('ready'))
""",
}


class Stopped(Exception):
    """The controller ended a slot before evaluation."""


def create_args(job, program, seconds, limits=None):
    require((program in PROGRAMS or program == "agent") and 0 < seconds <= 60, "worker or wall budget")
    tmpfs = []
    cpus, memory = 1, 192
    if program == "program":
        program_worker.validate_limits(limits)
        cpus, memory = limits["cpus"], limits["memory_mib"]
    else:
        require(limits is None, "fixed worker limits")
    if program in ("agent", "native", "program"):
        tmpfs = ["--tmpfs=/build:rw,exec,nosuid,nodev,size=8m,mode=1777"]
    if program in ("native", "program"):
        command = ["/usr/bin/python3", "-I", "-c", PROGRAMS[program]]
    else:
        body = agent_worker.PROGRAM if program == "agent" else PROGRAMS[program]
        script = (
            "const input=JSON.parse(require('fs').readFileSync(0,'utf8'));"
            "const result=(()=>{\n"
            + body
            + "\n})();if(result!==undefined)console.log(JSON.stringify(result))"
        )
        command = ["/usr/local/bin/node", "--max-old-space-size=64", "--no-addons", "-e", script]
    return [
        "create",
        "--rm",
        "-i",
        "--name=paarlauf-" + job,
        "--label=" + LABEL + "=" + job,
        "--pull=never",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--pids-limit=32",
        f"--memory={memory}m",
        f"--memory-swap={memory}m",
        f"--cpus={cpus}",
        "--ipc=none",
        "--log-driver=none",
        "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=8m",
        *tmpfs,
        "--entrypoint=/usr/bin/timeout",
        IMAGE,
        "--signal=KILL",
        str(math.ceil(seconds)),
        *command,
    ]


def checked(cmd):
    try:
        proc = subprocess.run(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, check=True, text=True
        )
    except (subprocess.SubprocessError, OSError):
        raise ValueError("Docker command failed; check the local daemon and pinned image") from None
    return proc.stdout.strip()


class Docker:
    def __init__(self, config):
        binary = shutil.which("docker")
        require(binary, "Docker CLI")
        endpoint = os.environ.get("DOCKER_HOST") or checked(
            [binary, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"]
        )
        require(endpoint.startswith("unix:///"), "local Docker socket")
        # Empty client config prevents automatic proxy credential injection.
        self.cmd = [binary, "--config", str(config), "--host", endpoint]

    def clean(self, job):
        require(re.fullmatch("[a-f0-9]{32}", job), "job ID")
        listing = self.cmd + ["ps", "-aq", "--no-trunc", "--filter", "label=" + LABEL + "=" + job]
        for container in checked(listing).splitlines():
            require(re.fullmatch("[a-f0-9]{64}", container), "container ID")
            try:
                checked(self.cmd + ["rm", "-f", container])
            except ValueError:
                # The daemon may already have removed the stopped worker.
                require(not checked(listing), "worker cleanup")
        require(not checked(listing), "worker cleanup")

    def run(self, job, program, data, deadline, control=lambda: None):
        payload = json.dumps(data).encode()
        limit = {"ram": 400000, "native": 400000, "program": 128 * 1024, "agent": 2 * 1024**2}.get(
            program, 8192
        )
        require(len(payload) <= limit, "worker input")
        control()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise Stopped("timeout")
        try:
            limits = data["limits"] if program == "program" else None
            cid = checked(self.cmd + create_args(job, program, remaining, limits))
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
            return self.attach(cid, payload, program, deadline, control)
        finally:
            self.clean(job)

    def attach(self, cid, payload, program, deadline, control):
        with subprocess.Popen(
            self.cmd + ["start", "-ai", cid],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as proc:
            try:
                output = self.transfer(proc, payload, program, deadline, control)
            finally:
                if proc.poll() is None:
                    proc.kill()
            control()
            if time.monotonic() >= deadline:
                raise Stopped("timeout")
            if program in ("native", "program"):
                require(proc.returncode == 0, program + " worker")
                return bytes(output)
            if program == "ram":
                require(proc.returncode == 0 and len(output) == ram.SIZE, "RAM recording")
                return bytes(output)
            require(proc.returncode == 0 and len(output) <= 8192, "worker result")
            try:
                return json.loads(output)
            except (ValueError, RecursionError):
                raise ValueError("invalid worker output") from None

    @staticmethod
    def transfer(proc, payload, program, deadline, control, *, output_limit=None):
        # Bound both pipes before accepting any worker output in the controller.
        limit = output_limit or {
            "ram": ram.SIZE,
            "native": ram.SIZE + native.HEADER,
            "program": program_worker.MAX_OUTPUT + 129,
        }.get(program, 8192)
        output = bytearray()
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdin, selectors.EVENT_WRITE)
            selector.register(proc.stdout, selectors.EVENT_READ)
            while selector.get_map() or proc.poll() is None:
                control()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise Stopped("timeout")
                if not selector.get_map():
                    time.sleep(min(remaining, 0.02))
                    continue
                for key, event in selector.select(min(remaining, 0.15)):
                    if event == selectors.EVENT_WRITE:
                        payload = payload[os.write(key.fd, payload[:4096]) :]
                        if not payload:
                            selector.unregister(key.fd)
                            proc.stdin.close()
                    else:
                        chunk = os.read(key.fd, min(65536, limit + 1 - len(output)))
                        if not chunk:
                            selector.unregister(key.fd)
                            continue
                        output.extend(chunk)
                        require(len(output) <= limit, "worker output limit")
                        if program == "child" and b"ready" in output:
                            raise Stopped("cancelled")
        return output

    def verify(self):
        image = checked(self.cmd + ["image", "inspect", IMAGE, "--format", "{{.Os}}/{{.Architecture}}"])
        require(image in ("linux/arm64", "linux/amd64"), "worker platform")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "other-project").mkdir()
            paths = [root / "host-secret", root / "other-project" / "secret"]
            for p in paths:
                p.write_text(uuid.uuid4().hex)
            job = uuid.uuid4().hex
            try:
                checks = self.run(job, "probe", list(map(str, paths)), time.monotonic() + 15)
                require(
                    isinstance(checks, dict) and len(checks) == 5 and all(checks.values()),
                    "isolation probe " + str(checks),
                )
                self.run(job, "child", None, time.monotonic() + 15)
            except Stopped as exc:
                require(str(exc) == "cancelled", "isolation timeout")
            else:
                raise ValueError("cancellation probe failed")
        return {"image": IMAGE, "platform": image, **checks, "child_cleanup": True}


def doctor(args):
    with tempfile.TemporaryDirectory() as config:
        return Docker(config).verify()


def commands(sub):
    sub.add_parser("doctor", help="test disposable workers using synthetic probes").set_defaults(run=doctor)
