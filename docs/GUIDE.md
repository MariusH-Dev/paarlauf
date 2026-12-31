# Paarlauf field guide

Use the [quick start](../README.md) to try the synthetic demos. This guide covers the details of planning and running your own study. Run all commands from the repository root.

- [Start a private workspace](#start-in-a-private-workspace)
- [Design a benchmark](#create-your-own-benchmark)
- [Run a model series](#compare-several-models-in-one-series)
- [Open the dashboard](#open-the-local-dashboard)
- [Choose a template](#start-from-a-benchmark-template)
- [Compare agents on a Git file](#compare-coding-agents-on-a-git-file)
- [Simulate a review](#run-a-simulated-experiment)
- [Import a report](#try-it-offline)
- [Record a paired comparison](#plan-your-own-paired-comparison)
- [Read a report](#report-a-planned-study)
- [Summarize completed runs](#compare-a-legacy-study)

## Start in a private workspace

Run `./install.sh` for a dedicated virtual environment, or use Python directly from the checkout. The installer may download build tools. Start a separate offline dashboard on a free port with `python3 -m paarlauf ui --port 0 --workspace runs/trial`.

Use **Einrichtung** for providers and hardware, **Neuer Vergleich** for repository work, **Läufe** for scheduled jobs and **Bibliothek** for community collections.

| Dashboard | What to try |
| --- | --- |
| [Einrichtung](SETUP.md) | Detect CLIs and installed local models. Save two defaults for new series. Explicitly approved connectivity probes can incur charges. |
| [Hardware & Messung](HARDWARE.md) | Record a host profile before a series and take a CPU and memory sample. Inspect inference and program timings separately under **Durchläufe**. |
| [Lichtspur](SUITES.md#lichtspur-on-apple-silicon) | Choose **Neuer Vergleich → Lichtspur · Metal** to render a minute of animation and sound on an Apple Silicon GPU with one model or two variants. |
| [Repository-Agenten](AGENTS_REPLAY.md) | Select a pre-fix commit and allowlisted files. Compare edits, shell tests, optional skills, instructions and independent review against held-out checks. |
| [Benchmark-Nächte](NIGHTS.md) | Save model profiles, draft a UTC window and review the total allowance. A live-enabled server processes approved entries even after a restart. |
| [Community](COMMUNITY.md) | Inspect versioned local collections or download one from a pinned GitHub commit. Export minimized HTML and JSON to local files. Publishing is manual. |

Use `--library` for live templates or `--repo PATH` to also register a trusted repository. For example, from a full clone of Paarlauf, try `python3 -m paarlauf ui --repo . --port 0 --workspace runs/trial`. Use a new workspace to avoid picking up existing approvals. Inspect the preview before allowing calls.

See the [external benchmark radar](BENCHMARK_RADAR.md) for 17 candidate suites and the [optional discovery and review process](BENCHMARK_CURATION.md) for how to evaluate additions. Discovery reads public metadata only.

## Create your own benchmark

### Compare standalone programs without Git

Choose **Neuer Vergleich → Benchmark-Designer → Eigenes Programm**. The comparison goal sets the initial A/B variants. For a provider comparison, select the same model on both servers. Start in **Einrichtungsassistent** for five guided steps or **Manuelle Einrichtung** for all fields on one page. **Beispiel laden** fills a small integer task. You can save private copies offline. Use the [Docker runner](RUNNER.md#single-file-programs-in-the-benchmark-designer) and start the dashboard with `python3 -m paarlauf ui --library` for reference checks, AI drafts and live runs.

1. Write a prompt and one visible example as plain text. Or choose **Mit AI erstellen** and describe the desired behavior, languages, edge cases and limits. Try “Read a list of integers and print its longest increasing run length. Allow Python and C++, use 256 MiB and include an empty list.” Approve one [drafting request](SETUP.md#ai-drafts), review the proposal and choose **In den Editor übernehmen**.
2. Allow one or more of Python 3, C17, C++17 and JavaScript. With multiple languages each model chooses its own. Set CPU, memory and runtime limits per case. Provide a private reference program and 1–8 distinct hidden text cases with names and point weights. Inspect model-generated code and expected outputs carefully.
3. Choose two variants independently, including two local models if desired. Set the work budget and optionally configure **Quellcode bewerten** for a separate, blinded source assessment. **Vorlage speichern** keeps a private copy including reference and checks in your local library.
4. Authorize **Referenz in Docker prüfen**. The private reference must reproduce the visible example and every hidden answer. A failure identifies the affected case and blocks the run. Review the recipients, prompt and costs before separately approving **Beide starten**.
5. Open the result to see the language, points, status and resource readings for each test. In the example, passing only the zero case earns 1 of 4 points. Acceptance requires every hidden test to pass. Timings and optional AI scores remain separate.

These single-file programs use standard input and output and the pinned image's standard libraries. Go and Rust are unavailable in that image. Program copies support individual pairs only. See the [synthetic draft format](../examples/program.json) and [program contract](CONTRACT.md#standalone-programs) for limits and storage.

### Compare a JavaScript function

Open **Neuer Vergleich** and choose **Eigene Funktion** to write a JavaScript task from scratch without a repository. Enter the starter function, describe the task, select two variants and add a hidden test. Use **Vorlage speichern** to reuse the task in your local library.

Choose **Einrichtungsassistent** for step-by-step guidance or **Manuelle Einrichtung** to edit everything at once. Switch between them while editing to keep your values and file selections. In the assistant, **+ Testfall hinzufügen** adds a single input and expected result to the test list. For a repository task, enter a command and its expected output instead. A live run still requires a separate preview and approval.

The same choice appears for **Einzelne Git-Funktion**, **Repository vergleichen**, **Manuell erfassen** and **Simulation starten**. For multi-file changes or other languages, use [Repository vergleichen](AGENTS_REPLAY.md). Library tasks open directly in their existing editor.

### Draft a benchmark from a description

Start with `python3 -m paarlauf ui --library` or `--repo .` for Git tasks. Choose **Neuer Vergleich → Eigene Funktion → Mit AI erstellen**. Try “Merge overlapping time intervals. Include unordered input, adjacent intervals and an empty list.” Select Codex, Claude Code or Pi via your installed CLI, or an installed LM Studio or Ollama model. Approve one drafting request.

Review the generated task, expected outputs and optional grading guidelines. **In den Editor übernehmen** copies the proposal into the regular editor. Pick the competing models and budget there. Drafting consumes its own model usage. A benchmark run still needs its own approval.

**Einzelne Git-Funktion**, **Repository vergleichen** and **Manuell erfassen** also support AI drafts. Include relevant function names or relative file paths in your description. Paarlauf sends no repository or attachment automatically. Verify proposed commands, paths and answers before use. See [drafting details and limits](SETUP.md#ai-drafts).

## Compare several models in one series

Start with the [runner setup](RUNNER.md) and configure the providers you want to use. To try the dashboard without providers, skip to the [offline example](#open-the-local-dashboard).

```sh
python3 -m paarlauf doctor
python3 -m paarlauf ui --library
```

1. Choose **Neuer Vergleich → Neue Serie** and select tasks from the [108 editable templates](LIBRARY.md) or your saved copies.
2. Set up [2–8 variants](CONTENDERS.md) with a provider, model, effort and workflow. For example, compare two Codex effort levels with Claude Code on the same two tasks. Two repetitions give 12 runs. Check recipients, limits and optional reviewers before confirming.
3. Use **Läufe → Terminal** to follow progress. You can [pause and resume](SERIES.md) between tasks. Open **Verlauf → [Leaderboard](LEADERBOARD.md)** for coverage, costs, results per task and changes since the previous comparable series. Under **Entscheidungshilfe**, inspect matched rounds, uncertainty, outliers, disruptions and work per success. Open an individual round for source diffs and recordings. Use **[Blind Arena](ARENA.md)** to vote before revealing the two labels.

For [Matt Pocock’s Claude request analyzer](CLAUDE_ANALYZER.md), run `python3 -m paarlauf install-analyzer` with Node.js available and opt in at preview. Complete JSON request bodies stay in plaintext under `~/.paarlauf/claude/` until manually removed. Treat them as sensitive.

The [repository CLI](REPOSITORY.md) compares recorded or agent-generated changes to selected CommonJS files from one commit. Use [check-regression](REGRESSION.md) in CI to enforce thresholds on saved v1 study data without calling providers.

## Open the local dashboard

```sh
python3 -m paarlauf ui
```

The German-language dashboard opens in your browser. The built-in shopping cart example uses **synthetic data**. Switch between costs, time and defects. In the example, review increases work cost per start from $4.20 to $5.10. Nine of ten slots pass with review and seven pass without it, so work cost per success falls from $6.00 to $5.67. This illustrates the calculation on one fictional task.

Choose **Beispiel ansehen → Nur Unterschiede** and open the rejected A cell in round 2. Compare the synthetic boundary case at €100 with B and open **Code-Diff öffnen**. Browser Back returns to the filtered matrix. Other rounds have measurements without example files. Under **Artefakte**, select an exact study round and variant. Use **Verlauf** to find a different study by date, status, suite or source.

- **Verlauf → Daten öffnen** previews a v1 report, a legacy study such as `examples/completed.json`, or a plan and attempt log together. Select both JSON files at once for per-slot details. Reloading clears file previews. **Export** previews the summary before download. For minimized public files use **Bibliothek → Community** and inspect the preview before sharing.
- **Neuer Vergleich → Simulation starten** runs the built-in offline experiment below. Choose a task, the number of pairs, time limit and seed. **Experiment starten** runs both workflows and opens the results. **Durchläufe** lists completed steps and timeouts.
- **Neuer Vergleich → Manuell erfassen** creates a manual A/B study. Choose the task prompt, fixtures, rubric and hidden checks. The browser hashes those four files locally. Run the workflows separately in the order under **Durchläufe**, then use **Ergebnis erfassen** to log each outcome. Leave unavailable fields blank.
- **Bibliothek** lets you search, filter and customize the bundled tasks. The default server can save personal copies without dispatching model calls.
- **Neuer Vergleich → Einzelne Git-Funktion** opens a live comparison on a file from an approved Git repository.
- **Verlauf** switches between studies. The UI saves new plans and attempts under `runs/ui/<study_id>/` by default. Keep this directory private. You can use the same files with the CLI.

**Klassische Ansicht** switches this tab to the previous controls. Select **Neue Oberfläche** in the footer to return. Switching reloads the page and clears unsaved drafts and file previews. Both views use the same local journals. Switching has no effect on a running job.

The server listens on `127.0.0.1:8765`. Keep the terminal URL private. Use `--no-open` to print it without opening a browser, `--port 0` for a free port, or `--workspace PATH` for a different directory. Stop with Ctrl+C. To follow an existing CLI study or store in read-only mode, add `--study runs/study` (repeatable) or `--store runs/demo.db` once those resources exist. These views refresh every five seconds.

## Start from a benchmark template

```sh
python3 -m paarlauf ui --library
```

This enables live template runs without a Git checkout. Use **Bibliothek → Anpassen**. Edit the prompt and starting code, choose a comparison, check the limits and use **Kopie speichern** to keep a reusable local copy. Look under **Eigene Vorlagen** next time. Saved copies contain plaintext prompts, code, tests and settings under `runs/ui/templates/` by default. Keep the workspace and session URL private.

Under **Weitere Filter und Messwerte**, select one or more measurements. A template must support every selection. Combine these filters with search and category. They reflect the saved configuration, so a graphics function with test cases appears under **Funktionstests**. **Bildgenerierung** covers procedural animations. **Codequalität** is optional on every template. **Bewertung aktiv** appears when a saved copy already includes grading. **Alle Filter löschen** clears all filters.

- **Bild & Musik** offers 4, 16 and 64 KiB [MorphDemo adaptations](SUITES.md#local-ram-demos). Each agent independently chooses C17, C++17 or GNU assembly for the worker CPU and a rendering technique. The limit applies to the compiled object file. Compare the chosen languages, executable sizes, build times, median render and CPU times, peak resident memory and throughput on one CPU over three runs. Older attempts retain only the original readings. After a successful capture choose **Aufnahmen vergleichen**. Play the synchronized 60-second recordings and switch the audio between A and B.
- 105 function tasks cover debugging, refactoring, parsing, algorithms, graphics, audio and more. Edit the JSON tests before preview. Models may already know these public practice cases. Use [template JSON](LIBRARY.md#share-a-task) to exchange tasks and tests locally.
- The templates use original prompts and tests inspired by [MorphCook](https://github.com/TheMorpheus407/morphcook/blob/main/SPEC.md), [MorphDemo, MorphHealth and MorphRig](https://www.youtube.com/watch?v=pPtrMoBfduQ), [Coding Challenge 2](https://www.youtube.com/watch?v=GldayZtzes0) and [Coding Challenge 3](https://www.youtube.com/watch?v=VYVlXnbXhaQ). Their results apply only to these local tasks.

In **Vergleich → Anbieter**, pair Claude Code, Codex or Pi with another CLI or a local model. Choose a Codex model from its local CLI catalog or enter an ID under **Eigene Modell-ID**. Pi expects a provider/model ID. Start a trusted LM Studio server on port 1234 or Ollama on port 11434 and select an installed model. Use **Neu laden** after changing the local catalog. Check the [runner requirements](RUNNER.md#pi-and-local-models) and provider settings before approval.

**Beide starten** sends the task and starting code to both selected providers. Only Claude has an estimated USD allowance. Other providers have no USD cap and their prices stay unknown. The comparison changes the interface and model together. Compare outcomes and time first. Token counts use different tokenizers.

**Terminal** opens automatically for live dashboard runs. Follow the active variant, elapsed time, CLI events, reported tokens and Docker checks. It is read-only. The last 160 events stay in memory until the next run or server shutdown. Prompts, generated source, raw CLI diagnostics and private reasoning are omitted. Older reports retain the recorded attempt details under **Durchläufe**.

Use **Vergleich → Artefakte → Quelltext öffnen** to read the saved file directly in the dashboard. Browse the files of A and B in the Code-Explorer or use **Kopieren** to copy an entire file without line numbers. Select **Code-Diff** to compare saved submissions side by side or inline and jump between changes. If a JavaScript draft and final solution are both available, choose **Entwurf ↔ Lösung** in its folder. This works for local live runs and explicitly watched CLI experiments. Older RAM runs may have only a recording or judgment. Source cannot be reconstructed from a digest.

On macOS, **Im Finder zeigen** selects the artifact in its private run folder (`A1` through `H1`). The same folder can contain the review, judgment and recording. Treat generated files as untrusted and inspect them as text. Never execute them on the host.

### Optional source grading

In **Vergleich**, enable **Quellcode bewerten** and select a reviewer and model. Keep the four suggested guidelines or enter 1–10 of your own, one per line. Save an inline template to reuse them. Grading is off by default.

The reviewer receives the task, guidelines and one final submission per call. Check the destination before confirming, especially for private code. Up to two additional model calls can incur charges. The coding agents do not see the guidelines. After the technical checks, **Quellcodebewertung** shows both submissions side by side with a short reason and 0–5 points per rule. Rules count equally. A total out of 100 requires a score for every rule. These are model opinions and do not change acceptance, defects or performance measurements. Download the assessment separately with **Bewertung**. See [CLI setup and limitations](RUNNER.md#optional-source-grading).

## Compare coding agents on a Git file

### From the dashboard

```sh
python3 -m paarlauf ui --repo .
```

Run this in a trusted checkout. Repeat `--repo PATH` for additional repositories. Keep the terminal URL private. Anyone with access to this session can view committed JavaScript files from the selected repositories and start calls using your CLI accounts or local servers. This also enables the library.

1. Select **Neuer Vergleich → Einzelne Git-Funktion** and pick a setup mode. Choose a repository and file at HEAD, enter a function name, title and task. In Paarlauf, **Beispiel laden** fills a practice task with five cases.
2. In **Vergleich**, choose **Anbieter**, **Workflow**, **Modell** or **Effort**. Clear the seconds, USD or token field to remove that limit. Larger values such as USD 25 and 500,000 tokens are supported. Each variant gets its own allowance. Only Claude supports the estimated USD limit. Paste or upload a JSON array such as `[{"input":17,"expected":false},{"input":18,"expected":true}]`.
3. Use **Vorschau prüfen** to inspect the commit, full source, task and budget. This step is local. Check the [runner requirements](RUNNER.md#one-live-claude-code-pair) before approving. The final confirmation uses the selected accounts, including when you choose the example.

Watch the status and inspect **Durchläufe**. **Abbrechen** stops the active job. Closing the tab leaves it running. The dashboard saves the journal and results under the configured workspace. Stop the server with Ctrl+C and restart without `--repo` and `--library` to disable live execution.

### From the CLI

Preview one pair from a local checkout. The following example reads one committed file and creates a short practice task. The preview needs no model account or Docker.

```sh
mkdir -p runs
printf '%s\n' 'Return true only for integer ages of at least 18.' > runs/age-task.txt
python3 -m paarlauf experiment runs/age --repo . --revision HEAD \
  --source examples/eligible.js --function solve --name "Age check" \
  --task runs/age-task.txt --checks examples/checks.json --control examples/control.json \
  --a direct --b test-review --wall-s 60 --usd 1
```

The CLI defaults to USD 1 for Claude and 100,000 tokens per variant. Use `--usd 25 --tokens 500000` for larger limits. Use `--usd none` or `--tokens none` independently or together to disable those limits. Reported usage is still recorded. Time limits, provider restrictions and any separate source grading allowance still apply.

Pick one row for the comparison flags in the command above. Each run uses a fresh directory.

| Compare | Flags | Held fixed |
| --- | --- | --- |
| Agents | `--model sonnet --effort medium --codex-model gpt-6-sol --codex-effort medium` | Task, tests and workflow |
| Codex and LM Studio | `--codex-model gpt-6-sol --local-provider lmstudio --local-model MODEL_ID` | Task, tests and workflow |
| Pi and Ollama | `--pi-model PROVIDER/MODEL --local-provider ollama --local-model MODEL:TAG` | Task, tests and workflow |
| Workflows | `--a direct --b test-review` | Model and effort (defaults to Sonnet and low) |
| Models | `--model sonnet --model-b opus --effort medium` | Workflow and effort |
| Effort | `--model sonnet --effort low --effort-b high` | Workflow and model |

Agent, model and effort comparisons use `direct` by default. Add `--a test-review` to include review on both sides. The variants run sequentially in seeded order. Inspect the returned model IDs under **Durchläufe**. Effort is the requested setting. Support varies by model and the CLI does not confirm the effective level. One pair describes a single trial.

For a real decision, choose your own committed file and write private input/expected pairs that cover the requirements. Pin the full commit ID from the preview. The public practice checks only cover ages 17 and 18.

After [checking isolation and permissions](RUNNER.md#one-live-claude-code-pair), append **`--live`** to the experiment command to send the selected file and task to the selected providers. The work time limit applies separately to each variant. The `--usd` allowance applies only to Claude. The review runs in a fresh session and can trigger one repair. Only the local evaluator sees the withheld comparisons. View the finished study with `python3 -m paarlauf ui --study runs/age`.

## Run a simulated experiment

```sh
python3 -m paarlauf simulate --case minimum --pairs 3 --wall-s 60
python3 -m paarlauf simulate --case maximum --pairs 3 --wall-s 60
```

These commands use the same simulator as the dashboard and print a v1 report. No Docker, account, model, customer repository or actual spend is involved. Both agents use fixed rules and a virtual clock. B adds a boundary test and repairs only a reproduced failure. Each completed solution faces the same three checks.

| Built-in task | Without review (A) | With review (B) |
|---|---|---|
| Minimum age of 18, inclusive | Rejects age 18, fails after 30 s | Corrects the condition and passes after 60 s |
| Fewer than five items | Passes after 30 s | Also passes, taking 45 s |

Try `--case minimum --wall-s 45`. B times out before repair. The report retains 45 virtual seconds of work and leaves the defect measurement unknown. Repetitions exercise scheduling and accounting. They provide no evidence about a real model.

The CLI and browser share `runs/ui/sim-<id>/` by default. Each new run saves `plan.json`, `attempts.json` and `report.json`. To resume an interrupted run, select **Simulation fortsetzen** or repeat the CLI command with the original `--study-id sim-<id>` and the same options. Keep the study directory until recovery is complete. See the [simulation contract](CONTRACT.md#offline-simulation).

## Try it offline

```sh
python3 -m paarlauf import docs/report.example.json --store runs/demo.db \
  --plan examples/plan.v1.json --attempts examples/attempts.v1.json
python3 -m paarlauf feed --store runs/demo.db
python3 -m paarlauf list --store runs/demo.db | node tools/summary.mjs
```

Node 18+ is optional for the last command. Both example variants passed. B cost an extra $0.20 and took 30 more work seconds after a timeout. No defect counts were recorded, so this example cannot establish equal quality. Importing the same report twice leaves a single revision. Use `show demo-report-1 --store runs/demo.db` to retrieve it.

## Plan your own paired comparison

Copy [the template](../examples/plan.v1.json) and update the origin, task, base commit, factor, model configuration, CLI, workflows, environment, accounting and budget. Use `origin: "local"` for actual measurements. Keep inputs private. Reserve a fresh task before making a broader decision. The following self-contained rehearsal uses synthetic stand-ins for the four file inputs.

```sh
python3 -m paarlauf plan runs/study --template examples/plan.v1.json --pairs 2 --seed 42 \
  --prompt docs/DESIGN.md --fixtures examples/eligible.js --rubric docs/CONTRACT.md \
  --hidden-checks examples/checks.json
python3 -m paarlauf status runs/study
python3 -m paarlauf record runs/study pass --slot A1 --confirm-conditions \
  --started-at 2026-12-15T10:00:00Z --ended-at 2026-12-15T10:01:00Z \
  --elapsed-s 60 --tokens 600 --cost-usd 2 --judge-cost-usd 0.1 --defects 0
python3 -m paarlauf status runs/study
python3 -m paarlauf report runs/study/plan.json runs/study/attempts.json --report-id first
```

Use a new directory for each study. Follow dispatch positions in the generated plan. Confirm the observed variant and conditions before recording each result. Log `pass`, `reject`, `failed`, `timeout` or `cancelled`. Reuse a slot ID for a retry within the shared budget. Omit unknown measurements. For the [isolated judge](RUNNER.md) use `judged` and supply its verdict. See `python3 -m paarlauf record --help` for the full input list.

`status` shows pending slots in order and counts paired outcomes for each candidate against the baseline. Each pair can pass on both sides, only one side or neither. Unstarted and interrupted pairs stay unresolved. Keep separate studies for different tasks or conditions.

## Report a planned study

From the repository root, without installing anything, run

```sh
python3 -m paarlauf report examples/plan.v1.json examples/attempts.v1.json --report-id demo-report-1
```

The [synthetic plan](../examples/plan.v1.json) reserves one slot per workflow. The [attempt log](../examples/attempts.v1.json) includes a timeout and a successful retry for B. The [JSON report](report.example.json) counts that slot once and charges both attempts.

| Workflow | Accepted / planned | Attempts | Work USD | Judging USD | Work seconds |
|---|---:|---:|---:|---:|---:|
| A | 1 / 1 | 1 | 2.00 | 0.10 | 60 |
| B | 1 / 1 | 2 | 2.20 | 0.10 | 90 |

For your own data, freeze one plan per task and give each report revision a fresh ID. Follow the [v1 input contract](CONTRACT.md). Use explicit `null` for unavailable measurements. An unstarted slot or unresolved attempt makes `complete` false. A study can finish with failures or unknown costs. Inspect the counts and per-metric samples before drawing conclusions.

The command writes JSON to standard output. Invalid input exits with code 2 and a diagnostic on standard error. Keep your original plan and attempt records separately. Only an explicit import writes a report to the selected store. See the [exchange contract](CONTRACT.md) for revisions and the read-only consumer feed.

## Compare a legacy study

```sh
python3 -m paarlauf compare examples/completed.json
python3 -m paarlauf compare examples/completed.json --json
python3 -m unittest discover -s tests -v
```

The [synthetic example](../examples/completed.json) contains three runs each for a direct approach and a reviewed approach. Each group reports total defects, median handoff recall and median work cost. This format cannot describe retries or interrupted work. For a new study, use the [plan and attempt journal](CONTRACT.md).

### Legacy measurements

Use one JSON file per task, starting revision, model and scenario. The top-level strings `task`, `base`, `model` and `scenario` describe the shared conditions. Supply a `runs` array with one object per completed work chain.

| Field | Meaning |
| --- | --- |
| `id` | Unique run identifier in this file |
| `workflow` | Variant being compared |
| `defects` | Nonnegative integer count according to one frozen rubric |
| `recall` | Fraction of relevant facts reconstructed, between 0 and 1 |
| `cost_usd` | Total work-session cost for this chain under the same accounting rule |

Compare at least two variants with the same number of runs. The CLI rejects missing measurements and duplicate run IDs. It trusts the supplied metadata. Keep raw logs, prompts and credentials out of tracked files. Use the ignored `runs/` and `artifacts/` folders locally.

## Additional tools

- [Review replay and JavaScript judging](RUNNER.md) require a local Docker daemon and a pinned offline image.
- [Audiovisual checks](SUITES.md) cover recorded CPU and MorphDemo observations, raw frame/audio scanning and a local [blinded playback viewer](../tools/review.html).
- [Publication and feed](CONTRACT.md#consumer-feed) separate external references from local evidence. No URL is fetched and no result is published.
