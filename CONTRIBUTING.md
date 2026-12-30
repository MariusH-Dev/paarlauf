# Contributing to Paarlauf

Start with the [study design](docs/DESIGN.md) and [report contract](docs/CONTRACT.md).
Use a synthetic case to describe the behavior you want to change. Keep patches
small and include a regression test, user-facing documentation and any fixture
updates together. Explain changes to stored data and how to roll them back.

## Local checks

Use Python 3.11 or newer on macOS or Linux, Git and Node.js 22 or newer.
The default suites use local fixtures. They start temporary loopback servers
and never require a provider account. Keep optional Docker tests disabled
unless you have provisioned the [runner](docs/RUNNER.md).

```sh
python3 -m unittest discover -s tests
node --test tests/*.cjs
python3 -m paarlauf check-regression examples/plan.v1.json examples/attempts.v1.json
python3 -m paarlauf report examples/plan.v1.json examples/attempts.v1.json --report-id demo-report-1 | diff -u docs/report.example.json -
```

Run `ruff check .` and `ruff format --check .` for Python. Use Prettier on
the dashboard, browser tests and Node scripts. Keep the package free of
runtime dependencies. Build a wheel and source distribution with
`python3 -m build` inside a development environment with `build` installed.

For browser changes install Playwright locally with
`npm install --no-save --package-lock=false playwright`, then
`npx playwright install chromium` and `node tools/check_dashboard.cjs`.
Set `PAARLAUF_BROWSER_CHANNEL=chrome` to use an existing Chrome installation.
The test starts a temporary server, blocks model dispatches and checks five
viewport sizes. Set `PAARLAUF_SCREENSHOT=docs/dashboard.png` to refresh
the synthetic example after a design change.

## Where to start in the code

| Area | Entry points |
| --- | --- |
| Commands and offline simulation | [CLI](paarlauf/cli.py), [simulation](paarlauf/simulation.py), [replay](paarlauf/replay.py) |
| Study lifecycle | [Scheduling](paarlauf/local.py), [recording](paarlauf/study.py), [accounting](paarlauf/report.py) |
| Provider and worker boundaries | [Experiments](paarlauf/experiment.py), [repository agents](paarlauf/agent_replay.py), [worker isolation](paarlauf/runner.py) |
| Local web app | [HTTP server](paarlauf/ui.py), [live session](paarlauf/ui_live.py), [dashboard](paarlauf/web/shell.js) |
| Analysis and persistence | [Pair analysis](paarlauf/web/leaderboard.js), [regressions](paarlauf/regression.py), [SQLite](paarlauf/exchange.py) |

Keep the dashboard in German and the technical reference in English.
Distinguish missing measurements from zero and completed execution from
acceptance. Keep [sensitive material](SECURITY.md) out of fixtures and
screenshots.

## Check an installed build

After building in a clean checkout, install the wheel in a fresh virtual
environment and run the smoke test in isolated mode.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --no-deps dist/*.whl
.venv/bin/python -I tools/check_distribution.py
```

CI also checks the report fixture, browser flows, package metadata and
Git history. The workflow has read-only repository permissions.
