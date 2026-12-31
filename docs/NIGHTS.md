# Benchmark nights

Queue a [series](SERIES.md) for a single UTC window. Each entry has its own approval and budget. Keep the computer awake, connect power and configure the [runner and providers](RUNNER.md) first. Use one private workspace per operator and only one live server per workspace.

## Dashboard

Open **Läufe → Benchmark-Nächte**. In the classic interface use **Werkzeuge → Benchmark-Nächte**. Save named profiles and select 2–8 variants. Pick up to 64 built-in or saved tasks. The first selected profile in list order is A. Profiles and tasks are copied into the draft. Changing a profile later leaves existing plans unchanged. To change a plan, cancel it and create another.

Set a start and end in UTC, including dates. The UI also shows both instants in the browser's local time zone, including changes of date. Allowed weekdays apply to **every** UTC day of execution. Select both days for an overnight run. Choose **Entwurf speichern und prüfen**. Inspect the recipients, tasks, start code, maximum calls, order and allowances. The draft sends nothing. To enable approvals, start the UI with `--library` or `--repo PATH`. Tick the consent box and choose **Nacht freigeben** only if you intend to incur the potential charges.

A live-enabled server checks the queue every 15 seconds, including previously approved entries after restart. Closing the tab leaves the server running. The scheduler defers to the server's active live job and runs scheduled series sequentially. An offline server never starts work. The queue lock also serializes concurrent scheduler processes. Avoid other foreground work during measurements. A separate CLI process cannot coordinate with unrelated manual jobs on the machine.

**Läufe** shows open windows, drafts, paused entries and interruptions. **Zurückgestellt** indicates that another job is active during an approved window. Window labels use the browser clock. The server checks its own clock and the allowed weekdays before starting. **Zur Nacht** focuses the corresponding entry. **Prüfen** opens its preview with consent cleared. Leaving the page clears unsent consent. Approvals already stored by the server remain valid.

Use **Nach der aktuellen Aufgabe pausieren** to stop at the next study boundary. Reapprove pending work under **Benchmark-Nächte**. The preview shows the full reservation and lists remaining slots separately. Use **Abbrechen** to revoke a queued entry or stop active work. A deadline or cancellation interrupts the next control check, so a call can incur costs and local cleanup can continue. See **Leaderboard** for results. Each finished entry also writes an aggregate summary. Optional macOS notifications contain a fixed message.

## CLI

Each subcommand accepts `--workspace PATH` after the action, defaulting to `runs/ui`. Use a separate directory for rehearsal.

```sh
python3 -m paarlauf night profile quick --provider claude-code --model sonnet --effort low
python3 -m paarlauf night profile careful --provider claude-code --model sonnet --effort medium
python3 -m paarlauf night list
```

Save this example as `runs/night.json`. Set the dates before approval. Use ISO weekdays 1 (Monday) through 7 (Sunday). The end is exclusive. Find task IDs with `night list`.

```json
{
  "name": "Evening comparison",
  "tasks": ["shopping-list"],
  "profiles": ["quick", "careful"],
  "start": "2030-01-02T21:00:00Z",
  "end": "2030-01-03T03:00:00Z",
  "weekdays": [3, 4],
  "repeats": 2,
  "seed": 42,
  "wall_s": 120,
  "tokens": 100000,
  "usd": 1,
  "total_tokens": 400000,
  "total_usd": 4,
  "max_unpriced": 0,
  "max_retries": 1,
  "notify": false
}
```

Run `python3 -m paarlauf night plan runs/night.json` to store the draft. The result includes its ID and SHA-256 fingerprint. Use `night preview ID` to inspect it again. The fingerprint covers the complete series, scheduled window, limits and any paused journal. A changed snapshot invalidates approval.

**Live authorization** enables later provider calls. Use `python3 -m paarlauf night approve ID --fingerprint HASH` with the reviewed values. Either leave the live server running or invoke `python3 -m paarlauf night run-due` during the window. The command performs a single pass and waits for started work. It installs no system task. Revoke with `python3 -m paarlauf night cancel ID`.

## Limits and recovery

- Set `wall_s` to 1–300 seconds per variant and study. Scheduled work always requires a finite time limit.
- Reserve all work tokens across providers and all Claude USD allowances up front. The full matrix must fit. Each workflow shares one token allowance across its calls. Source grading uses separate calls without a comparable token cap, so graded copies are excluded. Test-review workflows still work on function tasks.
- Claude reports estimates. Every other provider needs an explicit allowance in `max_unpriced` counting runs. Its USD cost stays unknown. The USD ceiling covers only priced work. Tokenizers differ. A single response can exceed an allowance. Missing or excessive metered usage stops further dispatch within the entry. Use provider billing controls for hard limits.
- A night permits 0–3 additional infrastructure checks with delays of 2, 4 and 8 seconds. These apply only to transient preflight failures such as an unavailable Docker daemon or model catalog, an HTTP 5xx or timeout before a study starts. The retry count persists across pauses. No provider request, started study, acceptance rejection or failed isolation check is retried automatically.
- A crashed scheduler checks the existing series journal and final reports. Unambiguous finished work stays finished. Pending work after a clean boundary requires fresh approval. Unresolved starts block continuation. Inspect their journals before planning any further work. A closed night is never reopened automatically.

The private workspace stores `nights/profiles.json`, version 1 records under `nights/entries/`, cancellation markers, and `nights/summaries/`. Standard series journals under `series/` add a `night` marker. v1 studies and reports are unchanged. Keep plaintext tasks and tests private. To roll back, cancel pending entries, stop all schedulers and back up the entire workspace. Use a separate workspace with earlier versions, which may ignore marked series. Restoring a backup with approvals can authorize future calls.
