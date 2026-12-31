# Isolated execution

Use a trusted local Docker daemon on a Unix socket, Python 3.11+ and a private run directory on macOS or Linux. Provision the pinned Node image separately. The runner always uses `--pull=never`. Confirm that you trust the image before provisioning it.

```sh
docker pull node@sha256:8a34c4ab3ea2c5cd194f07e317b2a8f09461d3c8b05c4e34c8ccd56d56024c4d
python3 -m paarlauf doctor
```

Every new run repeats the isolation probes. Two temporary canaries simulate host and neighboring-project data. The probe verifies a read-only root, unprivileged user, resource limits, no network interface except loopback, no new privileges and active seccomp. A second worker spawns a child, signals readiness and gets cancelled. The controller checks that the labeled container is gone. Unsupported Docker setups fail closed.

## Review replay

```sh
mkdir -p runs
cp examples/control.json runs/control.json
python3 -m paarlauf replay runs/demo --control runs/control.json --pairs 2 --seed 42
python3 -m paarlauf status runs/demo
python3 -m paarlauf replay runs/second --control runs/control.json --case maximum
```

The adapter edits a one-function JS snapshot. Both variants start with the same task. A rule chooses a strict inequality. B gets a fresh test-writing reviewer with just the task and proposed source. A separate worker runs the proposed boundary test. Only a reproduced failure triggers a repair. Final evaluations use the same withheld answers on both sides. The controller compares values, never a self-reported pass. The minimum case has an inclusive boundary, the maximum case a strict one. These public fixtures demonstrate the procedure and cannot serve as unseen evidence about a provider. No agent account or checkout is used.

The private directory contains the plan, attempt log (including synthetic patches and test hashes) and final report. Repeat the command with identical settings after interruption. The journal reserves an ID before dispatch, marks abandoned work failed and skips started slots. Use a fresh directory for an independent study. `status` and `report` can inspect existing data offline.

## Independently check a small solution

An authorized single UTF-8 JS file up to 4,096 bytes defines a synchronous `function solve(value)` returning JSON. Supply 1–16 pairs of `input` and `expected` as a JSON array, at most 16 KiB. Each encoded worker request must fit 8 KiB. Use JSON values whose numeric representation is stable in JavaScript. Avoid large integers and floating-point tolerance problems. Only the source and one input enter each new container. Expected answers stay in the controller. An extra log line makes the result invalid. Count mismatched cases as defects.

```sh
python3 -m paarlauf judge runs/check-a --control runs/control.json \
  --solution examples/eligible.js --checks examples/checks.json
```

The controller records hashes, status, counts and timing in `judgment.json`. Identical invocations reuse a verdict. A different input needs a new directory. A timeout, cancellation or invalid output leaves acceptance unknown. Link the verdict with `record ... judged --judgment runs/check-a/judgment.json` in a plan frozen with that exact checks file. Measure agent work independently. This command supplies only the judging outcome. Operator confirmation is still required for the solution, slot and execution conditions.

## Single-file programs in the benchmark designer

The dashboard uses a fresh offline container per case, including for the private reference. Before approving the reference check, inspect the task and code. Paarlauf verifies each selected language with a synthetic echo program. Only the current input and source enter each worker alongside fixed language and resource settings. Expected answers stay in the local controller. The reference check establishes that one program passes the examples. It cannot establish that the specification or expected answers are correct.

- Allow Python 3 (isolated mode), Node.js (CommonJS, native add-ons disabled), C17 or C++17. The last two use GCC or G++ with `-O2` and `-lm`. No project files or user-supplied build commands. Each source file can use up to 16 KiB, each input and output up to 2 KiB of UTF-8.
- Choose one or two CPUs, 192, 256 or 512 MiB of memory with no added swap and a runtime limit of 1–10 seconds per case. The worker checks the cgroup v2 settings. Compilation has a separate 15-second limit. Each case rebuilds from scratch. Startup and cleanup take additional time.
- The worker measures elapsed time from process creation through exit and output collection using a monotonic clock. CPU time combines user and system time. Peak resident memory is Linux `wait4`'s process high-water mark, omitted when unavailable. These measurements include interpreter startup and exclude Docker setup and compilation. They assume a single-process solution. Memory includes shared pages and can reflect a small pre-exec baseline. Native results also report build time and linked executable size.
- Treat timings as individual observations. Use repeated runs on the same hardware before drawing performance conclusions. These numbers do not affect the weighted correctness score. A compile error, runtime error, timeout or excessive output fails that case. An infrastructure failure cannot establish a valid result.

## One live Claude Code pair

Start with the [preview](GUIDE.md#compare-coding-agents-on-a-git-file). Use a trusted local Git repository, an authenticated Claude Code installation, the pinned Docker image and a new private output directory. Review the exact file at the chosen commit and task text for disclosure permission and secrets. Keep checks in a separate file. The default 120 work seconds per variant require at least 300 seconds in the control file. The README uses 60 seconds to fit the 180-second example. A preview reads inputs again on each invocation. Check the commit and input hashes before adding `--live`.

- Supply a repository-relative regular UTF-8 JS, MJS or CJS file up to 16 KiB, a function name and up to 4 KiB of task text. Each solution must be a standalone synchronous JavaScript function of one JSON argument, up to 3,800 bytes. The controller adds a wrapper for functions other than `solve`. The same check limits as `judge` apply. Leave space for the encoded solution in every worker request.
- For a workflow comparison choose two different workflows with `--a` and `--b`. `direct` requests a solution. `self-check` adds a verification instruction. `test-review` starts with the direct request. A fresh call sees the task, function name and candidate, then proposes one JSON example. A mismatch in Docker allows one new call with the original context, candidate and proposed example. The example can be wrong. Only the predeclared hidden checks determine acceptance.
- The trusted Claude CLI runs on the host in a temporary directory with tools, slash commands, MCP servers and session persistence disabled. It uses the local account and network. Paarlauf supplies the selected file as text and never checks out or executes the repository. Review your provider's retention and billing terms before transmitting anything. Paarlauf does not control provider logs, device policy or an active subscription.
- Use `--model` and `--effort` (defaults `sonnet`, `low`). To compare models add `--model-b`. To compare effort add `--effort-b` instead. For either comparison omit `--b` and select the shared workflow with `--a` (default `direct`). Each call in a variant uses the same settings, including review and repair. The CLI accepts requests for `low`, `medium`, `high`, `xhigh` and `max`. Check support for the chosen model. The actual effort is unverified.
- A new process handles each call. Check the delivered model IDs in `attempts.json`. Cache effects and provider variance can affect either workflow. No automatic retries or pushes occur.
- For interactive dispatch use [the dashboard](GUIDE.md#from-the-dashboard). Its preview pins the exact inputs until approval. The dashboard uses direct user confirmation and a local stop button. It has no queue control file or OS watcher. Use the CLI for externally managed control signals. The Git form defaults to Sonnet and low effort. The dashboard defaults to seed 42 and 100,000 tokens per variant. Both settings are editable. The time limit covers agent work per variant. Docker preflight and final checks take additional time.
- Ctrl+C interrupts work. Keep the journal and inspect the private directory before planning another run. Live jobs cannot resume or reuse a directory. Retain the original inputs to reproduce a plan. The dashboard can follow a CLI study with `ui --study PATH` once the first attempt has started. Do not execute files from the run directory on the host.

### Optional work limits

The CLI defaults to `--usd 1 --tokens 100000`. Use a positive amount or `none` for each flag. For example, `--usd none --tokens 500000` removes the estimated Claude dollar allowance and caps each variant at 500,000 tokens. In the dashboard, clear either field to disable that limit. Saved templates preserve blank fields. Review the effective settings before confirming.

For manual dashboard runs of functions, programs, recordings and series, set 1–300 seconds per variant or clear the seconds field to remove the work time limit. The evaluator keeps its own deadlines. Closing the tab leaves the job running. Use **Abbrechen** to stop it. [Scheduled nights](NIGHTS.md) require a finite work time limit.

For capped Claude calls the remaining allowance is passed to the CLI. With no USD cap the controller omits that argument. Token limits apply across work calls in a variant and are checked after each answer. A single answer can overrun a limit. Disabling a limit leaves usage recording, timeouts, the number of calls and provider restrictions in place. Optional source grading is accounted for separately.

## Claude Code and Codex

Use an authenticated local Codex installation for variant B. Select **Anbieter → Claude Code ↔ Codex** or pass `--codex-model MODEL` with optional `--codex-effort`. The latter defaults to Claude's requested effort. Pick low, medium, high or xhigh for Codex. Both CLIs run from separate temporary directories with an allowlisted environment. Shell environment API keys and custom Codex home paths are omitted. Each provider sees the common task and starter text. Any review and repair remain within that variant's CLI.

The adapter uses [Codex exec JSON events](https://developers.openai.com/codex/noninteractive/) in ephemeral read-only mode with user config ignored. It disables shell tools, web search, apps, hooks, plugins and subagents. It rejects tool activity and missing final usage. Check local policies and use trusted CLI installations. Both CLIs communicate with providers outside Docker. Only candidate evaluation runs inside the offline worker. Codex reports no verified USD price or delivered model in this event format. Its cost is unknown and uncapped. The token check happens after each answer.

For editable standalone inputs use `ui --library`. Review the complete prompt, starter, selected variants and call allowance before approving. Before dispatching a native pair, a separate offline worker compiles, links and starts synthetic C, C++ and assembly programs with GCC, G++ and GNU as from the pinned image. Only the worker invokes these tools. Generated source arrives on stdin and cannot supply command-line arguments. The [RAM renderer](SUITES.md#local-ram-demos) accepts direct or self-check workflows. A test review requires the ordinary JSON input/output contract.

## Pi and local models

Choose one or two of `--codex-model ID`, `--pi-model PROVIDER/MODEL` and `--local-provider lmstudio|ollama --local-model ID`. With one, Claude runs as A. With two, the pair follows Codex, Pi, local order and Claude is omitted. Check the preview before approving. Only the selected CLIs must be installed. The Codex dropdown reads visible IDs from the local CLI cache and offers manual entry. A cached ID does not guarantee account access.

Pi uses the locally configured provider account in JSON print mode. Configure authentication in Pi first. Shell API keys are omitted. Tools, extensions, MCP, skills, prompt templates, project context and session persistence are disabled. Pi may send requests to an external provider. Its effort uses provider defaults.

The local adapter contacts only IPv4 loopback on two fixed ports, without authentication, proxies or redirects. LM Studio uses port 1234 for [model listing](https://lmstudio.ai/docs/developer/rest/list) and [chat](https://lmstudio.ai/docs/developer/openai-compat/chat-completions). Ollama uses port 11434 for [tags](https://docs.ollama.com/api/tags) and [chat](https://docs.ollama.com/api/chat). Enable the API and check the server is trusted and configured for local inference. Known remote markers and cloud tags are filtered. A local address alone cannot establish where the server runs inference or stores prompts. Only model discovery runs during selection. Preflight checks availability again before either model receives the task. Loading the selected model can consume work time.

Local servers receive the same system and user content as the CLI variants, with no tools. The adapter requires a matching model ID, a completed text response and token counts. Responses over 2 MiB fail. Local calls report request phases and final counts. Claude, Codex and Pi also expose selected JSON events while running. The dashboard reads these from a bounded in-memory log. Restart without `--repo` or `--library` to disable live dispatch. No model server is started or stopped by Paarlauf.

## Optional source grading

Add `--code-review review.json` to both the `experiment` preview and the approved live invocation. Example file

```json
{
  "provider": "lmstudio",
  "model": "your-loaded-model-id",
  "guidelines": [
    "Names describe the purpose of each function.",
    "The code handles boundary values explicitly."
  ]
}
```

Use `lmstudio`, `ollama`, `claude-code`, `codex` or `pi` and an appropriate model ID. Supply 1–10 distinct guidelines of up to 400 printable characters each. Use a fixed model version when possible. The CLI control file needs another 240 seconds for the pair (420 seconds total with 60 seconds of work per agent). Each review gets 120 seconds. Claude Code receives a separate estimated USD 1 allowance per review. Claude and Codex request low effort. Other providers have no USD limit here. Review tokens are separate from work allowances.

The same reviewer receives separate text requests after the technical phase. Each includes the task, rules and one final answer without the generated JS wrapper. The controller omits agent labels, other candidates, scores and hidden checks. The answer itself can reveal its author or influence a reviewer through comments. Models can be biased or inconsistent. Inspect the reasons and original code before drawing conclusions. A failed review has no automatic retry.

Choose a trusted provider authorized to see both submissions. Guidelines and review results are kept in the private attempt journal. Saved templates retain the guidelines. Treat reasons and downloaded assessments as sensitive. To disable, uncheck grading or omit the flag on the next run. Existing runs are never sent for grading on load.

## Operations and boundaries

- The control file is a caller-managed queue signal. `authorized` must be true. Any true `foreground`, `locked`, `low_battery` or `cancel` stops dispatch, cancels the active worker and blocks export. Replace the file atomically. Resume by running again under an authorized policy. The static example simulates an idle host. A scheduler must supply live signals and coordinate concurrent jobs. There is no OS state watcher or global spend allocator.
- Reserve 45 seconds per replay slot or 30 seconds per judgment through `wall_s` for that run. Preflight, queueing and cleanup are separate. The offline replay uses no model. Workers default to one CPU and 192 MiB of memory. Single-file program limits can vary as described above. All workers have no additional swap, a 32-process limit and 8 MiB of non-executable temporary space. The native, program and agent workers also get an 8 MiB executable tmpfs. Both mounts disappear with the container. Ordinary worker output is limited to 8 KiB. The RAM renderer returns at most one fixed-size recording plus a 512-byte header in native mode. No bind mounts, daemon socket, host tools, package downloads, application credentials or outbound network are provided. Docker logging is disabled. Containers have an internal timeout, auto-removal and explicit cleanup by job label.
- Use only a trusted controller, daemon, local directory and control file. Docker shares a kernel with its Linux host. The probes cannot certify containment against kernel vulnerabilities. This is a local single-owner tool. Avoid untrusted multi-tenant infrastructure. Use disposable isolated infrastructure for hostile code. Workers cannot run repository build scripts, arbitrary host commands or native projects.
- Retain the private run directory until verification is complete. Delete it and any copies when authorization expires. Deleting a journal also deletes its restart protection. For recovery after a daemon outage, restore the same daemon and repeat with the original directory. Inspect `docker ps -a --filter label=org.paarlauf.worker` for orphaned workers. Never remove unrelated workloads. To disable execution, stop scheduling and use the offline commands only.
