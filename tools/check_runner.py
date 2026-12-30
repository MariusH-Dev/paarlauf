"""Opt-in local acceptance check. Uses only synthetic cases and a provisioned image."""

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def run(*args):
    return json.loads(subprocess.check_output([sys.executable, "-m", "paarlauf", *args]))


def verify(work):
    control = ["--control", "examples/control.json"]
    probes = run("doctor")
    assert probes["isolated"] and probes["child_cleanup"]
    for case, expected in (("minimum", [0, 1]), ("maximum", [1, 1])):
        command = ["replay", work / case, *control, "--case", case]
        report = run(*command)
        assert [v["accepted"] for v in report["variants"]] == expected
        assert report == run(*command)

    def judge(name, solution):
        return ["judge", work / name, *control, "--solution", solution, "--checks", "examples/checks.json"]

    success = run(*judge("good", "examples/eligible.js"))
    assert success["accepted"] and success["defects"] == 0
    busy = work / "busy.js"
    busy.write_text("function solve() { for (;;) {} }")
    command = judge("interrupted", busy)
    log = work / "interrupted" / "judgment.json"
    with subprocess.Popen([sys.executable, "-m", "paarlauf", *command]) as child:
        try:
            for _ in range(300):
                if log.exists() or child.poll() is not None:
                    break
                time.sleep(0.1)
            time.sleep(1)
            assert child.poll() is None
            before = json.loads(log.read_text())
            assert before["status"] is None
        finally:
            if child.poll() is None:
                child.kill()
    recovered = run(*command)
    assert recovered["attempt_id"] == before["attempt_id"]
    assert recovered["status"] == "failed" and recovered == run(*command)
    timeout = run(*judge("timeout", busy))
    assert timeout["status"] == "timeout" and timeout["accepted"] is None
    print("Isolation, paired review, independent judging, restart and timeout passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        verify(Path(directory))
