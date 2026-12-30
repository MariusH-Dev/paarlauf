"""Single-file stdin/stdout tasks. Only the pinned Docker worker runs a compiler or submission."""

import time
import uuid

from .report import record, require

LANGUAGES = {"python": "Python 3", "c": "C17", "cpp": "C++17", "js": "JavaScript (Node.js)"}
MAX_OUTPUT = 2048
COMPILED = ("c", "cpp")
PROBES = {
    "python": "print(input())",
    "js": "process.stdout.write(require('fs').readFileSync(0))",
    "c": "#include <stdio.h>\nint main(void){int c;while((c=getchar())!=EOF)putchar(c);return 0;}",
    "cpp": "#include <iostream>\nint main(){std::cout << std::cin.rdbuf();}",
}


def validate_limits(limits):
    record(limits, "program limits", ("cpus", "memory_mib", "seconds"))
    require(
        all(type(v) is int for v in limits.values())
        and limits["cpus"] in (1, 2)
        and limits["memory_mib"] in (192, 256, 512)
        and 1 <= limits["seconds"] <= 10,
        "program limits",
    )


def run(docker, control, language, source, stdin, limits):
    validate_limits(limits)
    require(isinstance(language, str) and language in LANGUAGES, "program language")
    require(
        isinstance(source, str) and source.strip() and "\0" not in source and len(source.encode()) <= 16384,
        "program source",
    )
    require(isinstance(stdin, str) and len(stdin.encode()) <= 2048, "program input")
    payload = dict(language=language, source=source, stdin=stdin, limits=limits)
    raw = docker.run(
        uuid.uuid4().hex, "program", payload, time.monotonic() + 25 + limits["seconds"], control
    )
    header, separator, output = raw.partition(b"\n")
    require(separator and len(header) <= 128 and len(output) <= MAX_OUTPUT, "program result")
    if header in (b"build", b"runtime", b"timeout", b"output"):
        require(not output, "unexpected failed program output")
        return dict(status=header.decode(), stdout="")
    fields = header.split()
    require(
        len(fields) == 6 and fields[0] == b"ok" and all(f.isdigit() for f in fields[1:]),
        "program measurements",
    )
    wall, cpu, rss, build, size = map(int, fields[1:])
    require(
        0 < wall <= limits["seconds"] * 10**9
        and 0 <= cpu <= 60_000_000
        and 0 <= rss <= limits["memory_mib"] * 1024,
        "execution measurements",
    )
    require(
        (0 < build <= 15_000_000_000 and 0 < size <= 8 * 1024**2)
        if language in COMPILED
        else (build == size == 0),
        "build measurements",
    )
    try:
        text = output.decode()
    except UnicodeError:
        return dict(status="output", stdout="")
    result = dict(status="ok", stdout=text, wall_ns=wall, cpu_us=cpu, build_ns=build)
    if rss:
        result["rss_kib"] = rss
    if size:
        result["binary_bytes"] = size
    return result


def verify(docker, control, languages, limits):
    require(
        isinstance(languages, (list, tuple))
        and languages
        and all(isinstance(key, str) and key in PROBES for key in languages),
        "program languages",
    )
    for key in dict.fromkeys(languages):
        value = uuid.uuid4().hex + "\n"
        row = run(docker, control, key, PROBES[key], value, limits)
        require(row["status"] == "ok" and row["stdout"] == value, "program toolchain " + key)


# Compile a small, fixed supervisor inside the worker. fork from this process, not
# the Python build driver, so wait4's high-water mark has a small pre-exec floor.
# The candidate inherits only stdin and the pipe used for bounded output.
SUPERVISOR = r"""
#define _GNU_SOURCE
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static void expired(int sig) {
    (void)sig;
    if (write(1, "timeout\n", 8) != 8) _exit(2);
    _exit(0);
}
static long long nanos(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) _exit(2);
    return t.tv_sec * 1000000000LL + t.tv_nsec;
}
int main(int argc, char **argv) {
    int fd[2], status;
    struct rusage usage;
    char data[2049];
    size_t count = 0;
    if (argc < 5 || pipe(fd) || prctl(PR_SET_DUMPABLE, 0) || signal(SIGALRM, expired) == SIG_ERR) return 2;
    unsigned seconds = atoi(argv[1]);
    alarm(seconds);
    long long start = nanos();
    pid_t pid = fork();
    if (pid < 0) return 2;
    if (!pid) {
        close(fd[0]);
        if (dup2(fd[1], 1) < 0) _exit(127);
        close(fd[1]);
        execv(argv[4], argv+4);
        _exit(127);
    }
    close(fd[1]);
    while (count < sizeof(data)) {
        ssize_t n = read(fd[0], data+count, sizeof(data)-count);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) return 2;
        if (!n) break;
        count += n;
    }
    close(fd[0]);
    if (count == sizeof(data)) { puts("output"); return 0; }
    if (wait4(pid, &status, 0, &usage) != pid) return 2;
    long long wall = nanos()-start;
    alarm(0);
    if (wall > seconds * 1000000000LL) { puts("timeout"); return 0; }
    if (!WIFEXITED(status) || WEXITSTATUS(status)) { puts("runtime"); return 0; }
    long long cpu = (usage.ru_utime.tv_sec + usage.ru_stime.tv_sec)*1000000LL
                  + usage.ru_utime.tv_usec + usage.ru_stime.tv_usec;
    printf("ok %lld %lld %ld %s %s\n", wall, cpu, usage.ru_maxrss, argv[2], argv[3]);
    return fwrite(data, 1, count, stdout) == count ? 0 : 2;
}
"""

PROGRAM = (
    "supervisor = "
    + repr(SUPERVISOR)
    + r"""
import json, os, subprocess as sp, sys, time
data = json.load(sys.stdin)
limits = data["limits"]
def cgroup(key):
    with open("/sys/fs/cgroup/" + key) as handle:
        return handle.read()
quota, period = map(int, cgroup("cpu.max").split())
if quota != period * limits["cpus"] or int(cgroup("memory.max")) != limits["memory_mib"]*1024**2:
    sys.exit(2)
os.chdir("/build")
os.environ.clear()
os.environ.update(PATH="/usr/local/bin:/usr/bin:/bin", HOME="/tmp", LANG="C.UTF-8")
sp.run(["/usr/bin/gcc","-O2","-x","c","-","-o","./measure"], input=supervisor.encode(),
       check=True, stdout=sp.DEVNULL, stderr=sp.DEVNULL, timeout=5)
lang = data["language"]
build = size = 0
if lang in ("c", "cpp"):
    compiler, standard, fmt = ("gcc", "c17", "c") if lang == "c" else ("g++", "c++17", "c++")
    start = time.monotonic_ns()
    try:
        sp.run(["/usr/bin/"+compiler, "-std="+standard, "-O2", "-x", fmt, "-", "-lm", "-o", "./candidate"],
               input=data["source"].encode(), stdout=sp.DEVNULL, stderr=sp.DEVNULL, timeout=15, check=True)
    except (sp.CalledProcessError, sp.TimeoutExpired):
        print("build")
        sys.exit(0)
    build = time.monotonic_ns()-start
    size = os.stat("./candidate").st_size
    cmd = ["./candidate"]
else:
    cmd = {"python":["/usr/bin/python3", "-I", "program.py"],
           "js":["/usr/local/bin/node", "--no-addons", "program.cjs"]}[lang]
    with open(cmd[-1], "xb") as file:
        file.write(data["source"].encode())
# Preload a bounded pipe. The child sees ordinary stdin and EOF, not the request envelope.
reader, writer = os.pipe()
payload = data["stdin"].encode()
if os.write(writer, payload) != len(payload):
    sys.exit(2)
os.close(writer)
os.dup2(reader, 0)
os.close(reader)
os.dup2(os.open(os.devnull, os.O_WRONLY), 2)
os.execv("./measure", ["./measure", str(limits["seconds"]), str(build), str(size), *cmd])
"""
)
