"""Smoke-test an installed wheel from outside the source checkout."""

import json
import subprocess
import sys
import tarfile
import tempfile
from importlib.metadata import distribution
from pathlib import Path

from paarlauf import __version__, ui
from paarlauf.ui_live import Live

ROOT = Path(__file__).resolve().parents[1]


def verify_package() -> None:
    installed = distribution("paarlauf")
    assert installed.version == __version__
    assert installed.metadata["License-Expression"] == "MIT"
    assert not installed.requires
    assert any(str(path).endswith(".dist-info/licenses/LICENSE") for path in installed.files)
    package = Path(ui.__file__).parent
    assert package.resolve() != (ROOT / "paarlauf").resolve(), "imported the source tree"
    assert (package / "metal_worker.m").is_file()
    assert (package / "analyzer.mjs").is_file()
    for name, _ in ui.ASSETS.values():
        assert (package / "web" / name).is_file(), name

    with tarfile.open(ROOT / "dist" / f"paarlauf-{__version__}.tar.gz") as archive:
        paths = {path.partition("/")[2] for path in archive.getnames()}
    expected = {"install.sh", "LICENSE", "CONTRIBUTING.md", "SECURITY.md", "README.md"}
    for folder in ("docs", "examples", "tests", "tools"):
        expected.update(
            str(path.relative_to(ROOT))
            for path in (ROOT / folder).rglob("*")
            if path.is_file() and "__pycache__" not in path.parts and not path.name.startswith(".")
        )
    assert expected <= paths, sorted(expected - paths)


def verify_cli(work: Path) -> None:
    script = Path(sys.executable).parent / "paarlauf"

    def run(*args: str | Path) -> bytes:
        return subprocess.check_output([script, *args], cwd=work)

    assert run("--version").decode().strip() == f"paarlauf {__version__}"
    assert len(Live(work, []).library()["builtins"]) == 108
    summary = run("simulate", "--summary")
    assert b"0/3" in summary and b"3/3" in summary
    example = ROOT / "examples"
    plan = example / "plan.v1.json"
    attempts = example / "attempts.v1.json"
    report = work / "report.json"
    report.write_bytes(run("report", plan, attempts, "--report-id", "demo-report-1"))
    assert report.read_bytes() == (ROOT / "docs" / "report.example.json").read_bytes()
    run("import", report, "--store", "demo.db", "--plan", plan, "--attempts", attempts)
    assert json.loads(run("feed", "--store", "demo.db"))


if __name__ == "__main__":
    verify_package()
    with tempfile.TemporaryDirectory() as folder:
        verify_cli(Path(folder))
    print(f"Verified the Paarlauf {__version__} source archive, installed wheel and CLI.")
