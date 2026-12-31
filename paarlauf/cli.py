"""Compare coding workflows on the same task and account for every attempt."""

import argparse
import json
from collections.abc import Sequence
from importlib import import_module
from pathlib import Path

from . import __version__, completed, regression, simulation
from .report import read_input, render_report

# Only bundled modules register commands. No plugin discovery or provider calls.
COMMAND_MODULES = (
    "agent_replay",
    "analyzer",
    "av",
    "capture",
    "community",
    "exchange",
    "experiment",
    "feed",
    "hardware",
    "judge",
    "metal",
    "nights",
    "regression",
    "replay",
    "repository",
    "runner",
    "setup",
    "simulation",
    "study",
    "ui",
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="paarlauf", description=__doc__)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    command = sub.add_parser("compare", help="summarize one completed JSON study")
    command.add_argument("study", type=Path)
    command.add_argument("--json", action="store_true", help="emit a JSON report")
    command = sub.add_parser("report", help="summarize a v1 plan and recorded attempts as JSON")
    command.add_argument("plan", type=Path)
    command.add_argument("attempts", type=Path)
    command.add_argument("--report-id", required=True, help="unique ID for this report revision")
    command.add_argument("--supersedes")

    for name in COMMAND_MODULES:
        import_module(f".{name}", __package__).commands(sub)
    return parser


def dispatch(args: argparse.Namespace) -> None:
    if args.command == "ui":
        from .ui import serve

        serve(args)
        return
    if args.command == "report":
        print(render_report(args.plan, args.attempts, args.report_id, args.supersedes))
        return
    if args.command == "compare":
        result = completed.compare(read_input(args.study, "study"))
        if not args.json:
            completed.display(result)
            return
    else:
        result = args.run(args)

    if args.command == "simulate" and args.summary:
        print(simulation.summary(result))
        return
    print(json.dumps(result, indent=2, allow_nan=False))
    if args.command == "check-regression":
        raise SystemExit(regression.EXIT_CODES[result["status"]])


def main(argv: Sequence[str] | None = None) -> None:
    parser = build_parser()
    try:
        dispatch(parser.parse_args(argv))
    except (ValueError, OverflowError, RecursionError) as exc:
        parser.error(str(exc))
    except OSError as exc:
        # Keep OS details useful for bind failures without printing the input path.
        parser.error(
            str(exc) if exc.errno is not None and exc.filename is None else "cannot access local resource"
        )
