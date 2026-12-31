# Benchmark series

Start `python3 -m paarlauf ui --library` with the [Docker runner](RUNNER.md) and your chosen model interfaces configured. The UI can also launch a series when started with `--repo PATH`. A series uses inline templates only. Keep the local URL and workspace private.

## Run a comparison

1. **Neuer Vergleich → Neue Serie** opens task selection. Alternatively open the [library](LIBRARY.md), select tasks and choose **Serie vorbereiten**. Search by name or filter by category. **Alle sichtbaren** adds the visible tasks and keeps earlier selections. To customize a prompt, starter, tests or optional source grading, save a copy in **Bibliothek** first. The series overrides the template's contestant and budget settings.
2. **Varianten wählen** lets you configure [two to eight variants](CONTENDERS.md). A is the reference. Choose a catalog entry or type a model ID. Check that the selected model supports the requested effort. Use a single difference to isolate a factor. Multiple differences measure the combined configuration. Use **A übernehmen** to reset the selected contender. A stays visible when switching between B and H. Changing providers clears the model field for an explicit new choice. An existing pair of saved defaults takes precedence over suggested starting values.

   The dashboard keeps the current draft in memory while you visit other pages. Choose **Neuer Vergleich → Entwurf fortsetzen** to return. Leaving a preview invalidates consent, including optional diagnostic recording. Use **Verlauf → Leaderboard → Erneut einrichten** to copy a previous series. The plain offline server supports editing. Enable live access to obtain a dispatchable preview.
3. Choose 1–64 tasks and 1–100 repetitions, up to 500 task and round combinations. The dashboard runs one study per combination in round order. Each study gets a fresh session per variant and a seeded execution order. The first study uses the supplied seed. Each later study increments it modulo 2³². A repeated order is possible.
4. **Vorschau prüfen** lists the maximum number of model calls, work time allowances, known USD allowances, recipients and planned order. Review each task and starter before approving. Optional grading sends final submissions to the selected reviewer. Hidden tests stay with the local evaluator. Docker and grading add time. A preview sends no task to a model.
5. Confirm the preview and choose **Serie starten**. Follow progress under **Läufe**. Closing a tab leaves the server running. **Nach der aktuellen Aufgabe pausieren** finishes the current study first. **Abbrechen** requests an immediate stop. Wait for confirmation. Already dispatched work can incur costs either way.

## Monitor a run

The progress bar counts slots with terminal attempts across the series. A rejection and an execution disruption both close a slot and have separate counts. A queue entry without local measurements contributes no completed slots. The active phase, elapsed time since launch and most recent event appear separately. Optional Claude diagnostics show observed capture counts and gaps.

Expand **Terminal** for the most recent 160 events. Timestamps are seconds since the latest launch. Scroll up or select **Mitlesen pausieren** to freeze the display while work continues. **Zum letzten Ereignis** returns to the live tail. The terminal is kept in server memory and can disappear on restart. The stored series journal remains available.

When contact is lost, the dashboard shows the last observed status and contact time. **Erneut verbinden** queries the server. Reconnecting, loading the page again and inspecting other results never request a new run. After an interruption **Fortsetzen** shows how many slots remain and opens a fresh preview for untouched studies. Review recipients and budgets, then decide separately about task approval and optional request logging. Reapprove [scheduled work](NIGHTS.md) through its night entry.

## Budgets

For a manually started series, set 1–300 seconds per variant and study or clear the seconds field to remove the work time limit. [Scheduled nights](NIGHTS.md) require a finite limit. Clear the USD or token field to omit that limit. A test review and any repair share the work allowance. Token use is checked after responses. A single response can exceed an allowance. Accounting varies by provider. Only Claude Code reports estimated USD costs here. Unpriced work remains unknown.

An optional series USD limit requires Claude Code for all work and grading, along with a finite per-run allowance. The sum of allowances must fit before approval. For three variants, two tasks and two rounds at USD 2 each, reserve USD 24 for work. Enabling Claude grading on one task adds six reviews at up to USD 1 each. Missing or excessive charges under a reservation block further dispatch. Use provider billing controls for an enforceable spending limit.

## History and recovery

Open **[Leaderboard](LEADERBOARD.md)** to inspect tasks and rounds. Resume pending studies with a fresh preview and consent. The server checks the stored configuration and queue, skips started studies and never automatically reissues interrupted calls. A preflight failure before a study directory exists can leave the task pending. Resolve the cause before resuming. **Erneut einrichten** creates an editable copy for a separate, potentially billable series. The [Blind Arena](ARENA.md) records independent human judgments.

Each series has a private `series/<id>/series.json` in the workspace (default `runs/ui/`). It contains plaintext settings, prompts, tests, grading instructions and queue entries. Each queue entry references a separate v1 study directory directly under the workspace. Back up the entire workspace with the server stopped. Retain the original studies and journals together. To roll back, use a separate workspace with the older version. Existing paired studies need no migration.

For a CI check on saved results, use [check-regression](REGRESSION.md) on an individual study. The series journal and leaderboard export are separate formats.
