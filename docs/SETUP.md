# Install and check a provider

Run `./install.sh` from the checkout with Python 3.11 or newer. This creates or reuses `.venv` and installs the local package. The build backend may need internet access. You can also run `python3 -m paarlauf ui` directly from source offline. Use a fresh private workspace for testing. Keep the loopback session link private.

```sh
.venv/bin/paarlauf setup detect
.venv/bin/paarlauf doctor
.venv/bin/paarlauf ui --library --port 0 --workspace runs/trial
```

Open **Einrichtung → Umgebung erkennen**. The inventory reads visible Codex CLI catalog IDs and checks the local LM Studio and Ollama catalogs. Claude offers aliases. The inventory cannot establish model entitlement. A version check only establishes that a CLI responds. The setup checks CLI login status where supported, suppresses account details and does not read key files. Use the provider's own login command if necessary. See [runner requirements](RUNNER.md) for the pinned image and provider policies.

Choose two models and **Vorgaben speichern** for **Neue Serie**. Defaults are local, direct and low effort where supported. Recheck recipients and effort before approval. Saved series keep their own configurations. From the CLI you can save the same settings after detection with `paarlauf setup wizard --workspace runs/trial --a claude-code haiku --b codex MODEL_ID`. Remove or restore the private workspace's `settings.json` to roll back. No study migration is required. To uninstall, remove a dedicated virtual environment after deactivation.

## AI drafts

**Mit KI erstellen** is available for new tasks on a server started with `--library` or `--repo`. The two fixed simulations and the library editor keep their original flow. The drafting model is independent of every candidate, reviewer and saved series default.

| Entry | Proposed fields | Choose locally |
| --- | --- | --- |
| Eigenes Programm | Prompt, visible example, language choices, resource limits, weighted hidden tests, reference source and optional guidelines | Verify the proposed inputs and reference, choose variants, work budget and optional grading |
| Eigene Funktion | Title, JavaScript signature, prompt, hidden input/output pairs and optional guidelines | Variants, budget, optional grading |
| Einzelne Git-Funktion | Function name, title, prompt, checks and guidelines | Repository, Git file, variants and budget |
| Repository vergleichen | Task ID, relative paths, prompt, optional visible command and hidden acceptance commands | Repository, commit, agents, instructions and limits |
| Manuell erfassen | Task, type, two workflows, prompt, fixtures, rubric and hidden checks | Actual model, environment, starting revision and budget |

A draft request sends the description (up to 8 KiB UTF-8) and task format to the selected adapter. Keep secrets out of the description. Paarlauf supplies no existing draft fields, project files or test data. CLI providers may add their own context or retain requests. Use the existing CLI login for Codex, Claude Code or Pi. Pi needs a provider/model ID. For local inference the server checks the installed model catalog again before dispatch. Use a trusted server and check forwarding settings.

Each explicit approval allows one text-only invocation with a 120-second deadline, no automatic retry and no tools. Claude uses a USD 1 CLI allowance. Codex and Claude request low effort. Other providers have no USD limit here. Requests may count against subscriptions or incur charges even when the response is invalid. The dashboard shares the live worker slot with runs and connectivity probes. Usage is shown separately from measurements. Closing the page can discard the result while the request is still in progress.

The server checks the response format and field limits. A valid draft can still contain incorrect expected values, unavailable paths, or unsafe commands. Read the proposal before accepting it. Applying it replaces the indicated task fields and leaves execution settings and approvals under your control. No draft is executed or saved automatically. For a manual study, edit and download the four proposed text files before creating the study. Only their hashes are persisted. Function and program tasks can be saved as personal templates. A [program draft](../examples/program.json) includes untrusted reference code. Applying it never runs the reference. Authorize the Docker check separately before reviewing a live comparison. No storage migration is needed.

## Tiny connectivity probes

```sh
paarlauf setup verify --provider claude-code --model haiku
paarlauf setup verify --provider claude-code --model haiku --live
```

The first command previews the request. The second explicitly authorizes two fixed requests. Choose 1–3 via `--repeats`. Other supported provider IDs are `codex`, `lmstudio` and `ollama`. Use an installed local ID. Pi is detected but has no automatic probe. In the UI **2 Proben** requires a live-enabled server and confirmation. Each call asks only for OK in a temporary directory, with no tools or project files, a 60-second timeout and a Claude allowance of USD 0.15. The adapters can include their own context. Other prices are unknown. Use only trusted local servers. Loading a local model can consume substantial RAM. Local probes exercise the same streaming protocol as regular work calls and include [timing evidence](HARDWARE.md).

| Evidence | Scope |
| --- | --- |
| Opt-in live probes | Real CLI or loopback responses, elapsed seconds, tokens where reported |
| `tests/test_setup.py` | Synthetic catalogs and replies, validation, redaction and consent |
| `doctor` | Disposable Docker isolation checks independent of model connectivity |

Check `passed` and each status. A successful JSON command can describe a failed probe. A connection check does not evaluate code generation or establish long-run reliability.
