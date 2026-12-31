"""Shared CLI process controls. No ambient API keys or checkout in the cwd."""

import os
import selectors
import signal
import subprocess
import tempfile
import time

from . import terminal
from .runner import Stopped


def environment():
    keys = ("HOME", "PATH", "USER", "LOGNAME", "LANG", "TMPDIR", "SHELL")
    return {k: os.environ[k] for k in keys if k in os.environ}


def cli_version(program, name):
    with tempfile.TemporaryDirectory() as work:
        try:
            return subprocess.check_output(
                [program, "--version"],
                env=environment(),
                cwd=work,
                timeout=10,
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
        except (OSError, subprocess.SubprocessError):
            raise ValueError(name + " unavailable") from None


def _exchange(proc, payload, deadline, control, stream, output_limit):
    output = bytearray()
    position = 0
    with selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ)
        if payload:
            selector.register(proc.stdin, selectors.EVENT_WRITE)
        else:
            proc.stdin.close()
        while selector.get_map() or proc.poll() is None:
            control()
            seconds = deadline - time.monotonic()
            if seconds <= 0:
                raise Stopped("timeout")
            if not selector.get_map():
                time.sleep(min(seconds, 0.02))
                continue
            for key, event in selector.select(min(seconds, 0.12)):
                if event == selectors.EVENT_WRITE:
                    payload = payload[os.write(key.fd, payload[:512]) :]
                    if not payload:
                        selector.unregister(key.fd)
                        proc.stdin.close()
                    continue
                chunk = os.read(key.fd, 65536)
                if not chunk:
                    selector.unregister(key.fd)
                    continue
                output.extend(chunk)
                if len(output) > output_limit:
                    raise ValueError("provider output limit")
                if stream:
                    while (end := output.find(b"\n", position)) >= 0:
                        stream.line(output[position:end])
                        position = end + 1
    return bytes(output)


def run_process(
    command, payload, deadline, control, *, stream=None, claude_url=None, output_limit=16 * 1024 * 1024
):
    control()
    if time.monotonic() >= deadline:
        raise Stopped("timeout")
    env = environment()
    if claude_url and command[0] == "claude":
        env["ANTHROPIC_BASE_URL"] = claude_url
    with (
        tempfile.TemporaryDirectory() as work,
        subprocess.Popen(
            command,
            cwd=work,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        ) as proc,
    ):
        try:
            observer = terminal.Stream(stream) if stream and terminal.active() else None
            output = _exchange(proc, payload, deadline, control, observer, output_limit)
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        return proc.returncode, output
