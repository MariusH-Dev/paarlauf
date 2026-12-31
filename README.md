# Paarlauf

**Compare two coding workflows on the same task.** Does an independent review
catch enough defects to justify the extra time? Paarlauf records each attempt,
pairs outcomes by round, and shows what a successful result actually cost.

[Deutsch](docs/START_DE.md) · [Field guide](docs/GUIDE.md) · [Study design](docs/DESIGN.md) · [Contributing](CONTRIBUTING.md)

## Try a review in 30 seconds

From the repository root on macOS or Linux, run this with **Python 3.11+**.
The simulation uses the standard library, deterministic rules and a virtual
clock. It needs no credentials, model, network connection or container.

```sh
python3 -m paarlauf simulate --case minimum --pairs 3 --wall-s 60 --summary
```

```text
Synthetic · Mindestalter ab 18 Jahren

Workflow             Passed  Timeouts  Defects  Work s  Work USD
A  Ohne Review          0/3         0        3      90      1.80
B  Mit Test-Review      3/3         0        0     180      3.60

Virtual time and cost. No model calls. ? = incomplete measurement.
```

Both sides start with `age > 18`. The requirement includes 18. B writes a
boundary test, reproduces the failure and repairs the condition to `age >= 18`.
Set `--wall-s 45` and B runs out of time before the repair. Try `--case maximum`
to see the review add overhead when the first solution already passes.

These are synthetic checks of the measurement process. For real decisions,
hold back fresh tasks and use the same acceptance tests on both sides.

## Inspect the evidence

```sh
python3 -m paarlauf ui --port 0 --workspace runs/demo
```

Choose **Beispiel ansehen** in the German dashboard. This separate shopping-cart
example illustrates why cost per attempt and cost per success can move in
opposite directions. Choose **Nur Unterschiede** and open A in round 2 to inspect
the code diff at the €100 boundary.

![Paarlauf dashboard showing the synthetic shopping-cart example. Review adds two successes in ten paired rounds.](docs/dashboard.png)

## How the comparison works

1. **Freeze the task.** Fix the starting revision, checks, budget and conditions. Change one factor, or label the comparison as a bundle.
2. **Pair the runs.** Each round has one slot per variant. A seeded schedule varies dispatch order. Retries consume the same slot's budget.
3. **Check the output.** Record acceptance, defects, time and spend. Missing measurements stay unknown. Keep grading fees and model opinions separate from work cost and technical acceptance.
4. **Inspect a difference.** Trace a result to the corresponding attempts. Check interruptions, sample counts and uncertainty before acting on a score.

Without `--summary`, the simulator prints a JSON report. Each run also saves
`plan.json`, `attempts.json` and `report.json` in `runs/ui/sim-<id>/`. Use
`python3 -m paarlauf ui` to read that workspace. To check a timeout and retry
without running a simulation, regenerate the [reference report](docs/report.example.json).

```sh
python3 -m paarlauf report examples/plan.v1.json examples/attempts.v1.json --report-id demo-report-1
```

## Bring your own work

| Goal | Start here |
| --- | --- |
| Measure a workflow you already run | [Record results](docs/GUIDE.md#plan-your-own-paired-comparison) · [JSON contract and SQLite](docs/CONTRACT.md) |
| Try a real coding agent | [Providers](docs/SETUP.md) · [Docker checks](docs/RUNNER.md) · [Git snapshots](docs/AGENTS_REPLAY.md) |
| Test one model or compare two on a 60-second audiovisual demo | [Lichtspur on Apple Silicon](docs/SUITES.md#lichtspur-on-apple-silicon) · Check the GPU offline with `python3 -m paarlauf metal-check` |
| Compare several variants | [108 editable tasks](docs/LIBRARY.md) · [Series](docs/SERIES.md) · [Paired analysis](docs/LEADERBOARD.md) |
| Review or share evidence | [Blind votes](docs/ARENA.md) · [Local exports](docs/COMMUNITY.md) · [Regression checks](docs/REGRESSION.md) |

Use `python3 -m paarlauf --help` for all commands. For an installed CLI, run
`./install.sh` and use `.venv/bin/paarlauf`. Installation may download build
tools. The dashboard ships with the package and requires no frontend build.

**Live runs are optional.** A live-enabled dashboard can use configured provider
accounts and previously approved schedules. Review data recipients and costs
before authorizing a job. Keep the loopback session URL and workspace private.
See [security and data handling](SECURITY.md) before using your own repository.

## Project

Built by **Marius Hübbertz** · [MIT license](LICENSE)

The [task library](docs/LIBRARY.md) distinguishes local practice tasks from
[external references](docs/BENCHMARK_RADAR.md). External datasets, models,
container images and optional tools retain their own terms.
