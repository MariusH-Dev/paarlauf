# Repository replay

`repo-replay` compares recorded multi-file changes against one pinned commit of a local Git repository. It evaluates JavaScript CommonJS modules only. It runs no agent and no model. Variants are recorded outputs that you supply.

```sh
python3 -m paarlauf doctor
python3 -m paarlauf repo-replay runs/price --control runs/control.json \
  --repo path/to/repo --task task.json --candidates candidates.json --checks checks.json
```

## Inputs

The task names the commit and the explicit source files. Keep it free of local paths, which is why the repository comes in through `--repo`.

```json
{"schema_version": 1, "task_id": "price-boundary", "base": "<40-hex commit>",
 "files": ["src/price.js", "src/rates.js"]}
```

Candidates hold two to four recorded variants. Each variant replaces only files listed in the task. An empty `files` object replays the unchanged base.

```json
{"schema_version": 1, "variants": [
  {"id": "A", "files": {}},
  {"id": "B", "files": {"src/price.js": "..."}}]}
```

Hidden checks call one export with JSON arguments. Workers receive `module`, `export` and `args`. The controller keeps `expected` and compares canonical JSON, where `90` and `90.0` match and `true` and `1` do not. A thrown error or a missing export counts as a defect.

```json
[{"module": "src/price.js", "export": "total", "args": [100], "expected": 90}]
```

Limits: 1 to 16 task files, 64 KiB per file, 256 KiB per worker input, 1 to 32 checks and 30 seconds per variant.

## Guarantees

- **Pinned snapshot.** The controller resolves the full commit ID and reads each path with `ls-tree` and `cat-file`. Later commits, uncommitted edits, symlinks, submodules and paths outside the task are excluded or rejected.
- **Unchanged repository.** Git runs without system or user config, hooks, fsmonitor, optional locks, prompts, replace objects or any transport (`GIT_ALLOW_PROTOCOL` empty, `GIT_NO_LAZY_FETCH=1`), and never checks out or writes. A fingerprint of HEAD, refs and the index is taken before and after the run. The result reports it as `repo_unchanged`.
- **Isolated worker.** Every variant gets a fresh container with the hardened flags of the [runner](RUNNER.md) and the same isolation probes. Only the inline program differs. Modules load from memory with relative `require` only. Each check starts with an empty module cache.
- **Traceable result.** `DIR/repository.json` records hashes of task, candidates, hidden checks, base snapshot, image and evaluator, plus the status, defects and snapshot hash of each variant. A rerun returns the stored verdict. Changed inputs are refused. A variant interrupted mid-run is marked `failed` with `interrupted: true` and is not repeated. A cancelled or revoked control file stops the run before the next Git read or variant.

## Agent experiment

`repo-experiment` asks two to four text-only agents for a multi-file patch on the same pinned snapshot, then judges the answers exactly like `repo-replay`. Without `--live` it prints the plan (contenders, rule hashes, file sizes, prompt size, number of hidden checks) and contacts no provider and no Docker.

```sh
python3 -m paarlauf repo-experiment runs/price-agents --control runs/control.json \
  --repo path/to/repo --task task.json --contenders contenders.json --checks checks.json
```

The task needs a `prompt` field with the visible assignment (at most 8 KiB). Contenders pick a provider (`claude-code`, `codex`, `pi` or a local server), a model, an effort for Claude Code and Codex, and optional workflow rules of up to 4 KiB. Two contenders on the same provider with different rules compare workflows. Two providers compare agents.

```json
{"schema_version": 1, "contenders": [
  {"id": "A", "provider": "claude-code", "model": "sonnet", "effort": "low", "rules": "..."},
  {"id": "B", "provider": "codex", "model": "<model>", "effort": "low", "rules": "..."}]}
```

Before sending any tasks, the controller verifies the local Docker worker. Each agent receives the task prompt, its own rules and the committed base files, through the existing adapters with no tools, no MCP, no session and a temporary working directory. Hidden checks never leave the controller. The answer must be exactly `{"files": {"<task path>": "<full new content>"}}` with unique keys, at least one file, only task paths and the replay size limits. A Markdown fence around it is tolerated, anything else is a `failed` outcome with the reason. Budgets apply per contender (`--wall-s`, `--tokens`, and `--usd` for Claude Code). `DIR/agents.json` stores the plan, every call and every patch. Each contender is asked at most once. An interrupted call stays `failed` with `interrupted: true`, and a cancel stops before the next agent. Answered patches go to `DIR/repository.json`.

## Tests

`tests/test_repo_experiment.py` uses mocked adapters only. It covers the preview without calls, hidden checks staying out of every prompt, per-contender rules, strict patch parsing, cancel and resume without repeated calls, and contender validation. `tests/test_repository.py` builds an anonymized two-module fixture repository in a temporary directory. It covers the pinned snapshot, hidden expectations, cached verdicts, path and symlink rejection, interruption and the worker flags. The live worker test runs only with `PAARLAUF_DOCKER=1` and the pinned image from the runner.

## Limits

Only JavaScript modules whose behavior is visible through exported functions can be checked. There is no build step, no package dependency and no test runner from the repository itself. A replay covers one task and one commit and supports no claim beyond that case. A Git repository from an untrusted source must still be treated as untrusted, even though the controller only reads objects from it.
