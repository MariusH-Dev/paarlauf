"""Private, per-approval Claude request diagnostics. Never store headers in study data."""

import hashlib
import http.client
import json
import re
import selectors
import shutil
import ssl
import subprocess
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from .process import environment
from .report import record, require

GIST = "5b3d76ea21f5f698aefded47a9cea3b1"
REVISION = "e142f08fd2d1de0adc914355112d6f2b56386959"
SHA256 = "9583a8063fc0711774f8d4a983abe8e1255e10239bbdbb601203e1bd416f4099"
current = ContextVar("claude_analyzer", default=None)


def home():
    return Path.home() / ".paarlauf" / "claude"


def verify(source):
    require(hashlib.sha256(source).hexdigest() == SHA256, "agent-proxy checksum")
    return source.decode()


def private_folder():
    folder = home()
    for path in (folder.parent, folder):
        path.mkdir(mode=0o700, exist_ok=True)
        require(
            not path.is_symlink() and path.is_dir() and not path.stat().st_mode & 0o077,
            "private analyzer folder",
        )
    return folder


def install(args):
    """Explicit, pinned install. A preview never downloads anything."""
    tls = ssl.create_default_context()
    if not tls.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
        tls.load_verify_locations("/etc/ssl/cert.pem")
    conn = http.client.HTTPSConnection("api.github.com", timeout=15, context=tls)
    try:
        conn.request("GET", f"/gists/{GIST}/{REVISION}", headers={"User-Agent": "Paarlauf"})
        response = conn.getresponse()
        require(response.status == 200, "agent-proxy download")
        obj = json.loads(response.read(256 * 1024))
        source = obj["files"]["proxy.mjs"]["content"].encode()
    except (http.client.HTTPException, KeyError, TypeError, AttributeError) as exc:
        raise ValueError("invalid agent-proxy download") from exc
    finally:
        conn.close()
    verify(source)
    target = private_folder() / "proxy.mjs"
    if target.exists():
        program()
    else:
        with target.open("xb") as stream:
            stream.write(source)
    return dict(installed=True, sha256=SHA256, node=bool(shutil.which("node")))


def commands(sub):
    cmd = sub.add_parser(
        "install-analyzer", help="download the pinned Matt Pocock agent-proxy for local diagnostics"
    )
    cmd.set_defaults(run=install)


def bridge():
    return Path(__file__).with_name("analyzer.mjs").read_text(encoding="utf-8")


def program():
    path = home() / "proxy.mjs"
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size < 128 * 1024,
        "installed agent-proxy",
    )
    source = verify(path.read_bytes())
    # Use only the pinned audit and Markdown table. The original server also logs responses.
    estimate = source[source.index("const estTokens") :].splitlines()[0]
    audit = source[source.index("function auditRequest") : source.index("function printAudit")]
    return estimate + "\n" + audit + "\n" + bridge()


def available():
    try:
        return bool(shutil.which("node") and program())
    except (OSError, ValueError):
        return False


class Capture:
    def __init__(self):
        self.program = program()
        require(shutil.which("node"), "Node.js")
        self.folder = private_folder() / uuid.uuid4().hex
        self.info = dict(folder=self.folder.name, count=0, gaps=0)

    @property
    def count(self):
        return self.info["count"]


def approve(data):
    record(data, "start", ("id", "confirm"), ("analyzer",))
    require(data["confirm"] is True and isinstance(data["id"], str), "confirmation")
    if "analyzer" in data:
        require(data["analyzer"] == "private-v1", "analyzer consent")
        return Capture()


@contextmanager
def scope(capture):
    token = current.set(capture)
    try:
        yield
    finally:
        current.reset(token)


def mark(plan):
    if current.get() is not None:
        plan["conditions"]["environment"] += " claude-analyzer-v1"


def bind(job, capture, target):
    if capture is None:
        return target
    # A resumed series gets a new directory for the newly approved segment.
    if re.fullmatch("[a-f0-9]{32}", job["id"]):
        capture.folder = capture.folder.with_name(job["id"] + "-" + capture.folder.name[:12])
        capture.info["folder"] = capture.folder.name
    job["analyzer"] = capture.info

    def run(*args):
        with scope(capture):
            target(*args)

    return run


@contextmanager
def endpoint():
    """Only the opted-in Claude child receives this one-call capability URL."""
    capture = current.get()
    if capture is None:
        yield None
        return
    folder = capture.folder
    folder.mkdir(mode=0o700, exist_ok=True)
    require(not folder.is_symlink() and not folder.stat().st_mode & 0o077, "diagnostic directory")
    before = capture.count
    with subprocess.Popen(
        ["node", "--input-type=module", "-e", capture.program],
        cwd=folder,
        env=environment(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        umask=0o077,
    ) as proc:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdout, selectors.EVENT_READ)
                require(selector.select(4), "analyzer startup")
                url = proc.stdout.readline(128).decode("ascii").strip()
            require(re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}/[a-f0-9]{48}", url), "analyzer address")
            yield url
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            capture.info["count"] = sum(1 for _ in folder.glob("*.request.json"))
            if capture.count == before:
                capture.info["gaps"] += 1
