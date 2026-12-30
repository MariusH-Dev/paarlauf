# Community benchmarks

Open **Bibliothek → Community** in the German dashboard. **Sammlung erstellen** packs [portable task files](LIBRARY.md#portable-task-format) exported from the library. **Sammlung prüfen** displays tasks from a local collection or a pinned public GitHub file. Inspect the prompts, starter code, tests, authorship and license before choosing **Als eigene Vorlagen speichern**. Imported tasks appear under **Eigene Vorlagen**. They have local defaults and no run approval. Neither importing nor exporting calls a provider.

## Exchange a versioned collection

Try the synthetic [example directory](../examples/community/). The [packed fixture](../examples/practice.collection.json) is byte-for-byte reproducible from this directory. Use fresh output filenames.

```sh
python3 -m paarlauf collection pack examples/community -o runs/practice.json
python3 -m paarlauf collection verify runs/practice.json
python3 -m paarlauf collection import runs/practice.json --workspace runs/community
python3 -m paarlauf ui --workspace runs/community
```

For your own directory provide `manifest.json` with a lowercase slug `id`, a stable numeric `version` such as `1.0.0`, a short `title`, a `license` identifier and optionally an `author` handle. The bundled practice collection uses MIT. Confirm permission to share all included material. Every other top-level JSON file is a portable template. The CLI orders them by filename. Allow 1–100 distinct names, 256 KiB per template and 4 MiB total. Files contain plaintext. Remove private data and any checks that should remain hidden.

The `paarlauf-collection-v1` object contains these manifest fields, `format`, `tasks` and `sha256`. Each task entry contains `template` and its own `sha256`. Hash the template object, then the whole collection without the outer checksum. Use SHA-256 over Python JSON with sorted object keys, compact separators, ASCII escapes and no non-finite numbers. Array order matters. Reusing an ID and version with different content fails. Bump the version to change a collection. Digests catch changes relative to a trusted copy. They cannot authenticate the author or establish that a task is safe.

To exchange files via GitHub, manually add a reviewed collection to a public repository and copy its file permalink at a full lowercase commit SHA. Only the explicit download below or **Von GitHub laden** contacts GitHub. Replace the placeholders with a real public path.

```sh
python3 -m paarlauf collection fetch \
  'https://github.com/OWNER/REPOSITORY/blob/COMMIT_SHA/collections/practice.json' \
  -o runs/download.json
```

The downloader accepts the matching raw URL too. It only requests HTTPS from `raw.githubusercontent.com` with a ten-second socket timeout, rejects redirects, credentials, query strings, unpinned revisions and oversized responses, then verifies the collection. Inspect the downloaded file locally before importing it. No repository is checked out. Treat every input as untrusted. A prompt or starter can still influence an agent if you later approve a live run.

Imports write private files under `templates/community-<task digest>.json` and an import receipt with provenance under `collections/`. Existing identical templates are reused. The receipt is written last. Repeat the import after interruption to complete missing writes. To undo, stop writers, inspect the receipt, remove only templates no other collection uses and remove that receipt. Back up the workspace first. No studies, database schemas or existing personal templates are changed.

## Share minimized results

**Berichte teilen** lets you select one or more dashboard studies. Check the preview and download the HTML report and optional leaderboard JSON. Complete studies with a matching workspace journal are recomputed. Other sources supply aggregates only. The CLI supports the same local export.

```sh
python3 -m paarlauf share-report docs/report.example.json -o runs/practice.html
python3 -m paarlauf publish-leaderboard --reports docs/report.example.json -o runs/summary-site
```

Use `--store PATH` for the latest revision per stored study, or `--reports FILE ...` for explicit reports. Accept up to 100 studies with one revision each. These sources do not contain the original attempts. The output marks them as unverified. For a reproducible **calculation**, give `--studies DIR ...` with private v1 plan, attempt and report files. This synthetic rehearsal uses only checked-in fixtures.

```sh
mkdir -p runs/fixture
cp examples/plan.v1.json runs/fixture/plan.json
cp examples/attempts.v1.json runs/fixture/attempts.json
cp docs/report.example.json runs/fixture/report.json
python3 -m paarlauf publish-leaderboard --studies runs/fixture -o runs/site
python3 -m paarlauf verify-leaderboard runs/site/leaderboard.json --studies runs/fixture
```

The `paarlauf-leaderboard-v1` JSON lists studies in report digest order. Each section ranks variants within one study by accepted slots out of the same planned count. Equal counts tie. A 95% Wilson interval describes each acceptance rate. Open studies have no ranks or intervals. Time and spending include retries. Missing prices stay unknown. The board keeps report digests, known suite IDs and version information. Complete studies earn `reproducible: true` only after recomputation matches the report. Plan and attempt digests use the [exchange ordering](CONTRACT.md#consumer-requirements). Verification rebuilds the JSON from the same authorized inputs, including the digests. This checks arithmetic and content consistency. The underlying observations remain unauthenticated. Model outputs need not repeat.

The static HTML has no script, external assets or tracking. Neither file includes prompts, patches, filenames, original task labels, model IDs or raw observations. Task identifiers are hash prefixes. Variant letters follow sorted original IDs and apply only within a study. Known provider and workflow categories may appear. Do not treat digests as anonymization. A party with related source data could link measurements to a study.

**Publication is manual.** Inspect both files. For an authorized public example, copy only `index.html` and `leaderboard.json` to an existing GitHub Pages publishing directory. Keep private journals, source files and raw outputs out of the site. Others can reproduce the example with the same synthetic fixtures and command above. Paarlauf performs no upload, Git write or deployment. Delete the generated directory to discard a local export.
