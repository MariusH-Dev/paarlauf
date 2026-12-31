# Benchmark library

Open **Bibliothek** in the [local dashboard](GUIDE.md#open-the-local-dashboard). Search by name, ID, criterion or prerequisite. Use **Fähigkeit** and **Verfügbarkeit** to narrow the results. **Weitere Filter und Messwerte** combines environment, language, difficulty, estimated duration, origin and measurements. A task must support every selected measurement. Select a chip to remove one filter or choose **Alle Filter löschen**.

Choose **Details** to inspect prerequisites, acceptance criteria, a sample, the task, starter and checks. **Anpassen** opens the editor. To keep a personal copy use **Weiter → Kopie speichern**. **Community** opens collection exchange. Saved copies appear under **Eigene Vorlagen**. Choose **Neu laden** after making changes in another tab.

Saved [programs](GUIDE.md#compare-standalone-programs-without-git) open through **Anpassen** for an individual pair. Their reference implementation and weighted cases remain private. Series, night scheduling and portable template export exclude them. Their revision hashes cover the saved configuration including the reference and provider choices. Each preview needs a fresh reference check.

Check tasks to prepare a [series](SERIES.md). The selection survives filter and page changes within this session. **Alle sichtbaren auswählen** adds compatible results in display order up to the 64-task limit. A copy with only a different name or provider defaults counts once. Review the selection and remove individual tasks before choosing **Serie vorbereiten**. The server validates the final conditions again. Reloading the browser clears the selection. Previewing a task, importing a file and drafting a series do not call a model. Live execution requires explicit approval and a server started with `--library` or `--repo`.

**Ausführbar** indicates runner support. Open **Einrichtung öffnen** to check local dependencies. **Simulation** labels the bundled agent logic exercises. Those functions run with the JavaScript evaluator. Editable copies have no verified category, so inspect their prompt and checks. **Nur Verweis** and **Archiviert** are separate [research profiles](BENCHMARK_RADAR.md). Select **Quelle prüfen** to see the review stage, limitations, licensing notes and original link. Opening a link leaves the local dashboard. Profiles never enter task counts, selections, imports or result rankings. The historical profile is retained for reading earlier claims.

In **Klassische Ansicht**, use **Benchmark-Bibliothek** and expand **Schwierigkeit** on a card. Choose **Übernehmen** to edit the task. Changing the view requires no migration of stored studies or templates.

**Lichtspur · Mac-GPU** opens three [Apple Silicon tasks](SUITES.md#lichtspur-on-apple-silicon) for one model or two variants. These run separately from the series, scheduling and template export tools.

The 108 editable built-in tasks include three [native recording tasks](SUITES.md#local-ram-demos) and 105 JavaScript functions. Nine functions and the three recording prompts adapt publicly described tasks. Those cards link to the original inspiration. Paarlauf supplies 96 additional tasks.

- **Debugging** provides a faulty implementation. Try the date validator to compare how variants handle leap years, invalid dates and empty inputs.
- **Refactoring** provides working code. The evaluator checks whether behavior is preserved. To assess structure or readability, enable **Quellcodebewertung** and specify your own rules. Inspect complexity-sensitive changes in the code explorer. Output checks alone cannot prove running time or algorithmic complexity.
- **Spiele**, **Demoszene**, **Benutzeroberfläche**, **Bildverarbeitung** and **Audio** cover game logic, procedural graphics, layouts, image filters and signal processing. They use small deterministic arrays. For actual recordings choose **Bild & Musik**.
- **Speicher & Performance** asks for bounded memory or efficient algorithms. Inspect the implementation separately. Program CPU and peak memory readings are available for the native demos and standalone programs.
- **Kontext** includes three longer prompts with competing requirements and two lookup tasks with synthetic records. **Agenten** simulates tool events, approval and scheduling in functions. These tasks do not call tools. **Token-Effizienz** asks for concise code. Compare acceptance and reported work tokens under the same workflow. Providers can count tokens differently or omit usage.
- **Funktionstests** compare exact JSON output on a finite set of examples. Independent Python calculations check all 734 expected results in the [original](../tests/test_library.py), [engineering](../tests/test_library_part_a.py) and [interactive](../tests/test_library_part_b.py) cases. The tests never run submitted JavaScript on the host. The case lists are public. Use private examples or unseen tasks before drawing broader conclusions.

## Catalog metadata

The server reads `paarlauf/web/library.json`, then all UTF-8 arrays under `paarlauf/web/library/*.json` in filename order. It prepends the three native demos. Each entry has a unique lowercase kebab-case `id`, a unique name, a `difficulty` from 1 to 5, a nonempty list of `criteria`, a list of prerequisites in `requires` and a positive integer `runtime_s`. Difficulty and time are editorial estimates for planning. The runtime estimate covers agent work per variant, excluding preflight and evaluation. Actual duration depends on the provider, workflow and hardware. The separate `wall_s` setting limits agent time.

Catalog metadata stays outside experiment settings. Personal copies and portable exports omit it because edits can change the difficulty and requirements. Clear the difficulty filter to include personal copies. The **Vorlagenrevision** hashes the UTF-8 compact JSON produced by the browser's portable template serializer with SHA-256. It covers the template name, prompt, source and checks. Run conditions, budgets, grading and approval are separate. Use the actual study plan to compare recorded results.

## Share a task

1. Select **Details** or the download icon in the classic view. Inspect the complete task, starter and tests. **JSON herunterladen** creates a local plaintext file. Check it for secrets, private data and any answers that should stay hidden before sharing.
2. On another dashboard choose **Vorlage importieren** and select that file. The browser displays the contents as text. Close the preview to discard it. **Im Editor öffnen** starts an editable draft with the default provider pair. Inspect the prompt and choose the intended providers, workflow and limits before approving a run.
3. Save a copy if you want to retain it. Choosing a file, inspecting the preview and saving a copy do not start a run. Reimporting and saving creates a separate copy. To undo, remove the new template JSON from the workspace's `templates/` folder. There is no migration of previous files.

### Portable task format

Export one UTF-8 JSON object per file, up to 256 KiB. This example can be saved as `identity.json` and imported.

```json
{
  "format": "paarlauf-template-v1",
  "name": "Identity",
  "function": "solve",
  "task": "Return the input unchanged.",
  "source": "function solve(input) {}",
  "checks": "[{\"input\":false,\"expected\":false}]"
}
```

The six fields above are required. The `checks` string retains the JSON test text. Use 1–16 pairs of `input` and `expected` values. Keep the task within 4 KiB and each of the starter and check list within 16 KiB. The server validates the draft again when saving or previewing a run.

A recording task uses `function` equal to `render` and adds `ram_kib` of 4, 16 or 64. Native tasks require `renderer` equal to `ram-native-v1` and the three checks `object-size`, `frame-change` and `audio-variation` in order. Legacy JavaScript recordings omit `renderer` and use `source-size` as the first check. Export an existing recording card to obtain the exact format.

The portable file excludes repository paths, provider settings, workflows, budgets, grading rules, results and run authorization. Unknown top-level fields are rejected. A private saved configuration in `templates/` is a different file format. Use the dashboard download to share a task.
