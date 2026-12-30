# Blind Arena

Open **Blind Arena** in the local dashboard. Pick a finished experiment and a pair of variants. The menu starts with the current comparison when it is eligible. A series repetition is its own study. Each completed variant with a saved final solution can participate in a source comparison. Workspace studies with two recordings can also enter the audiovisual comparison, including older runs with no saved source. A pair needs two matching artifacts. Imported summaries, unfinished studies, model conflicts and failed or timed-out attempts are excluded. A completed submission that fails technical checks may still be inspected.

Select **Blind vergleichen**. Each round assigns the two sides at random. The dashboard hides model names, costs and technical scores. Source files are displayed as text, with no execution. Source comparisons work for workspace experiments and registered CLI studies. For **Bild und Musik**, the existing player checks the stored recordings before loading them. Switch the audio track to hear either side. Playback starts muted. Watch out for flashing images and loud sound.

Give each side 1 (weak) to 5 (excellent) points on all four criteria.

| Mode | Criteria |
| --- | --- |
| Änderungen im Repository | Clarity, scope, maintainability, handling of edge cases |
| Quellcode | Readability, structure, maintainability, handling of edge cases |
| Bild und Musik | Movement, musical structure, synchronization, overall impression |

Repository comparisons use two completed patches from the same planned repetition. The reader verifies both against the local journal and shows filenames and before/after text. Large files may be summarized. The vote key and export include the repetition number for these comparisons.

Choose a preferred result or **Gleichstand** independently of the scores. **Werten und auflösen** records this human judgment and reveals both configurations. The submission, technical acceptance, automated reviewer scores and leaderboard remain unchanged. The displayed model is the requested configuration. A human vote does not verify the model that served a request.

**Verlauf** lists previous judgments for that study, report revision, mode and pair. **Urteile herunterladen** exports the current history as a separate JSON document. An optional note and the corresponding side order are included only in an immediate download after the vote. Check the note for sensitive information before sharing. Returning to the selection or closing the result discards the note.

### Persistence and limits

Each comparison retains up to 50 votes in browser local storage under `paarlauf.arena.v1`, keyed by study ID, report ID, mode and sorted variant IDs. Each vote contains a timestamp in milliseconds, a variant ID or `tie`, and the four scores per variant in the order shown above. The browser does not persist prompts, submissions or model names in the voting history. Storage is specific to the browser profile and local server origin including the port. Anyone with access to that profile and origin may read or change votes. If storage is unavailable, download the result before closing.

Use **Verlauf löschen** to remove a single history or clear the site's storage to remove all local votes. These actions leave study files and previously downloaded JSON untouched. No server migration or model calls are involved.

This mode hides labels during the vote. A submission can reveal its author through code, comments or style. Previous exposure, browser inspection and repeated votes by the same person can affect the outcome. Keep source files unchanged, as the viewer reads the current saved text and the report ID covers the plan and attempt records. Use independent raters and a predefined protocol for a formal study.

Run `node --test tests/test_arena.cjs` to check pairing, history validation, preference mapping and ties.
