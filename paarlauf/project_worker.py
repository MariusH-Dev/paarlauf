"""Temporary project directories in isolated containers. Never evaluate commands locally."""

import json
import math
import re
import subprocess
import time
import uuid
from contextlib import contextmanager

from . import runner
from .report import require

PROGRAM = r"""
import base64, hashlib, json, os, sqlite3, stat, subprocess, sys
from pathlib import Path
action = json.load(sys.stdin)
kind = action["action"]
root = Path("/build/repo")
if kind == "load":
    root.mkdir()
os.chdir(root)
def answer(value):
    print(json.dumps(value), flush=True)
def command(cmd):
    # Bound output on disk by the private tmpfs, then clip before crossing the boundary.
    import tempfile
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        proc = subprocess.run(cmd, stdout=out, stderr=err, stdin=subprocess.DEVNULL)
        out.seek(0)
        err.seek(0)
        text = out.read(8193)
        return dict(exit=proc.returncode, stdout=text[:8192].decode(errors="replace"),
                    stderr=err.read(4096).decode(errors="replace"), truncated=len(text)>8192)
def install(files):
    for name,(mode,content) in files.items():
        p=Path(name)
        assert not p.is_absolute() and ".." not in p.parts
        p.parent.mkdir(parents=True,exist_ok=True)
        with p.open("xb") as f:
            f.write(base64.b64decode(content,validate=True))
        p.chmod(0o755 if mode else 0o644)
if kind == "load":
    status=Path("/proc/self/status").read_text().splitlines()
    assert os.getuid()==65534 and any(s.split()==["NoNewPrivs:","1"] for s in status)
    assert any(s.split()==["Seccomp:","2"] for s in status)
    for flags in Path("/sys/class/net").glob("*/flags"):
        assert flags.parent.name=="lo" or not (int(flags.read_text(),16) & 1)
    assert os.statvfs("/").f_flag & os.ST_RDONLY
    assert 0 < int(Path("/sys/fs/cgroup/memory.max").read_text()) <= 1024**3
    assert 0 < int(Path("/sys/fs/cgroup/pids.max").read_text()) <= action["max_pids"]
    install(action["files"])
    if action["git"]:
        subprocess.run(["git","init","-q"],check=True,stdout=subprocess.DEVNULL)
        subprocess.run(["git","add","-f","--","."],check=True,stdout=subprocess.DEVNULL)
        date="2000-01-01T00:00:00Z"
        subprocess.run(["git","-c","user.name=Paarlauf","-c","user.email=local@example.invalid",
                        "commit","-qm","Snapshot"],check=True,stdout=subprocess.DEVNULL,
                       env=dict(os.environ,GIT_AUTHOR_DATE=date,GIT_COMMITTER_DATE=date))
    answer({"ready":True})
elif kind == "diff":
    base=action["base"]
    seen=set()
    delta={}
    size=0
    for directory,dirs,files in os.walk(".",onerror=lambda e:sys.exit(1)):
        for name in list(dirs):
            p=Path(directory)/name
            if p.is_symlink(): raise ValueError("link")
            if str(p)==".git": dirs.remove(name)
        for name in files:
            p=Path(directory)/name
            key=str(p)
            st=p.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_size>16777216:raise ValueError("file")
            seen.add(key)
            if len(seen)>21024:raise ValueError("count")
            with os.fdopen(os.open(p,os.O_NOFOLLOW|os.O_NONBLOCK|os.O_RDONLY),"rb") as f:
                raw=f.read(16777217)
            mode=bool(st.st_mode & 0o111)
            if base.get(key)!=[mode,hashlib.sha256(raw).hexdigest()]:
                size+=len(raw)
                if size>16777216:raise ValueError("size")
                delta[key]=[mode,base64.b64encode(raw).decode()]
    delta.update({k:None for k in set(base)-seen})
    answer(delta)
elif kind == "run":
    answer(command(["/bin/sh","-c",action["command"]]))
elif kind == "sql":
    try:
        with sqlite3.connect(action["database"]) as db:
            rows=db.execute(action["query"]).fetchmany(101)
            answer({"rows":repr(rows[:100])[:6000],"changes":db.total_changes,"more":len(rows)>100})
    except sqlite3.Error as exc:
        answer({"error":str(exc)[:500]})
elif kind == "browser":
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as driver:
            engine=os.environ.get("PAARLAUF_BROWSER","chromium")
            if engine=="firefox":
                browser=driver.firefox.launch(headless=True)
            elif engine=="chromium":
                browser=driver.chromium.launch(headless=True,chromium_sandbox=True)
            else:
                raise ValueError("unsupported browser engine")
            page=browser.new_page()
            page.goto((root/action["path"]).as_uri(),timeout=10000)
            result=page.evaluate(action["script"])
            answer({"result":json.dumps(result,ensure_ascii=False)[:6000]})
            browser.close()
    except Exception as exc:
        answer({"error":str(exc)[:500]})
elif kind == "mcp":
    import shlex
    proc=None
    def send(method,params,tid=None):
        data=dict(jsonrpc="2.0",method=method,params=params)
        if tid is not None:data["id"]=tid
        proc.stdin.write((json.dumps(data)+"\n").encode())
        proc.stdin.flush()
        if tid is not None:
            for i in range(32):
                msg=json.loads(proc.stdout.readline(131072))
                if msg.get("id")==tid:return msg
            raise ValueError("missing response")
    try:
        proc=subprocess.Popen(shlex.split(action["server"]),stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL)
        init=send("initialize",dict(protocolVersion="2025-06-18",capabilities={},
                  clientInfo=dict(name="Paarlauf",version="1")),1)
        if "result" not in init:raise ValueError("initialization")
        send("notifications/initialized",{})
        msg=send("tools/call",dict(name=action["tool"],arguments=action["arguments"]),2)
        answer({"reply":json.dumps(msg,ensure_ascii=False)[:6000]})
    except Exception as exc:
        answer({"error":str(exc)[:500]})
    finally:
        if proc is not None:
            proc.kill()
            proc.wait()
else:
    raise ValueError("unknown action")
"""


def create_args(job, image, seconds, max_pids):
    return [
        "create",
        "--rm",
        "--name=paarlauf-" + job,
        "--label=" + runner.LABEL + "=" + job,
        "--pull=never",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        f"--pids-limit={max_pids}",
        "--memory=1024m",
        "--memory-swap=1024m",
        "--cpus=1",
        "--ipc=private",
        "--log-driver=none",
        "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777",
        "--tmpfs=/build:rw,exec,nosuid,nodev,size=512m,mode=1777",
        "--workdir=/build",
        "--no-healthcheck",
        "--entrypoint=/bin/sleep",
        image,
        str(seconds),
    ]


@contextmanager
def session(docker, image, files, deadline, control, *, git=False):
    """Only trusted, preprovisioned local images. No volumes, pulls or host services."""
    job = uuid.uuid4().hex
    control()
    require(
        not json.loads(
            runner.checked(docker.cmd + ["image", "inspect", image, "--format", "{{json .Config.Volumes}}"])
        ),
        "image volumes",
    )
    # Browser engines use many helper threads. Keep the standard worker at 128.
    max_pids = 128 if image == runner.IMAGE else 256
    seconds = math.ceil(deadline - time.monotonic())
    if seconds <= 0:
        raise runner.Stopped("timeout")
    try:
        cid = runner.checked(docker.cmd + create_args(job, image, seconds + 5, max_pids))
        require(re.fullmatch("[0-9a-f]{64}", cid), "container ID")
        details = json.loads(runner.checked(docker.cmd + ["inspect", cid]))[0]
        config = details["HostConfig"]
        require(
            not details["Mounts"]
            and not config["Privileged"]
            and config["NetworkMode"] == "none"
            and config["ReadonlyRootfs"]
            and not config["Binds"]
            and not config["Devices"],
            "project isolation",
        )
        runner.checked(docker.cmd + ["start", cid])

        def request(action):
            control()
            payload = memoryview(json.dumps(action, ensure_ascii=False).encode())
            cmd = docker.cmd + [
                "exec",
                "-i",
                "--env=HOME=/tmp",
                "--env=TMPDIR=/tmp",
                "--env=PYTHONDONTWRITEBYTECODE=1",
                cid,
                "/usr/bin/python3",
                "-I",
                "-c",
                PROGRAM,
            ]
            limit = (28 << 20) if action["action"] == "diff" else 100000
            with subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
            ) as proc:
                try:
                    output = docker.transfer(
                        proc,
                        payload,
                        "project",
                        min(deadline, time.monotonic() + 120),
                        control,
                        output_limit=limit,
                    )
                    require(proc.returncode == 0, "project command")
                finally:
                    if proc.poll() is None:
                        proc.kill()
            control()
            data = json.loads(output)
            require(isinstance(data, dict), "project response")
            return data

        require(
            request(dict(action="load", files=files, git=git, max_pids=max_pids)) == {"ready": True},
            "project bootstrap",
        )
        yield request
    finally:
        docker.clean(job)
