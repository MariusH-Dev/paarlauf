# Reading the local leaderboard

Open **Leaderboard** in the [local dashboard](GUIDE.md#open-the-local-dashboard). **Serien** lists benchmark series newest first. **Einzelstudien** covers the remaining local studies and aggregate reports from the configured store. **Beispiele** keeps synthetic examples and simulations separate. Use **Aktualisieren** for a fresh snapshot.

1. Choose a series in **Historie**. With several tasks, **Alle Aufgaben** shows counts, total agent time and reported costs per [variant](CONTENDERS.md) in A–H order. A checked rejection, an execution problem and an outstanding slot are separate outcomes. The overview keeps the tasks visible and assigns no overall winner.
2. Select a task by name or via **Aufgabe**. **Bestanden** uses all planned slots as the denominator. **Geprüft** counts slots with a completed technical check, including rejected solutions. **Störungen** counts attempts with an error, timeout or cancellation. Open an **Einzelbericht** to inspect the attempts and available artifacts.
3. Review the evidence before changing any workflow. **Erneut einrichten** reopens the configuration for editing. **Fortsetzen** is offered for eligible unfinished series with pending studies. Both require the regular preview and confirmation before dispatch.

## Interpreting the numbers

A task is ranked by technical acceptance rate only when all rounds have complete compatible evidence and every slot reached a technical verdict without a recorded disruption. Ties stay in configuration order. With just one round, repeat the task before deciding. A disagreement in model evidence, changed conditions or inconsistent study assignment suppresses the series task comparison. A pending or missing study keeps the original planned count visible. Aggregate-only reports lack the evidence for a recommendation. Synthetic data never generates a recommendation about real models.

- The time column shows the median and range of total work seconds per slot, including retries. The evaluator's time is separate. Native measurements, when present, use the median across slots. Compare native timings on the same hardware under similar load.
- **USD / Erfolg** divides all recorded work cost by accepted slots. Review cost is separate. Unknown prices and zero acceptances produce no cost per success. **–** means unavailable or inapplicable. Token totals depend on the tokenizer and provider accounting.
- Defects are summed only with complete defect counts. **Code / 100** is the arithmetic mean of complete optional source grades. Different reviewer identities or guidelines suppress that score. Neither source grades nor [blind votes](ARENA.md) affect acceptance or rank.

## Comparing a repeat run

For a single selected task the previous reference is the most recent earlier completed series with the same configuration signature. The dashboard compares the actual conditions again, including task inputs, evaluator hashes, budgets, environment, CLI versions and reported model identifiers where available. It checks each round against its scheduled order and seed. Both task groups need complete, distinct evidence.

**Δ Erfolg** is the current minus previous acceptance rate in percentage points. For example, 3 of 4 after 4 of 4 is **−25 PP**. A negative change is flagged. The detail also shows changes in defect totals and median work seconds where measured. A difference is an observation. It cannot establish statistical significance, provider identity, identical hardware load or the cause of a regression.

## Export and privacy

**JSON** downloads a local `kind: leaderboard` summary (version 1) of the selected view. It includes task and model names, study IDs, coverage and available metrics. The overview includes series totals. A single task includes comparable deltas when available. Missing values are `null`. The file omits prompts, raw submissions, reviewer comments and recordings. Check names and IDs before sharing. This export is separate from the [versioned study report](CONTRACT.md).

The dashboard computes the view in memory. Viewing, filtering and exporting require no model calls or storage migration. Delete the downloaded file to discard an export. Original studies and series remain available. Run `node --test tests/test_leaderboard.cjs` to verify the calculations offline.

## Paired decisions

Select one task and open **Entscheidungshilfe**. Each pair of variants has its own sample. Series use the scheduled round, individual studies the slot repetition. Both slots must have a terminal outcome. A disruption counts against reliability. All attempts contribute to work, including retries. Quality uses the last evaluated attempt. The denominator for efficiency is successes in these matched rounds, with a missing total or no successes shown as unavailable.

- Success proportions use 95% Wilson intervals. Other columns show the sample mean, sample standard deviation and approximate two-sided 95% Student intervals, including for within-round differences (right minus left). Larger degrees of freedom round down to a tabulated value. Each metric excludes pairs missing either reading and shows its own count. Intervals require at least two pairs. A constant sample has zero estimated spread.
- At five or more readings the dashboard flags values beyond 1.5 interquartile ranges from the linearly interpolated quartiles. It keeps these values in all calculations.
- A directional hint requires at least five complete comparable local pairs without disruptions, all readings for the metric, and either disjoint Wilson intervals or a paired difference interval excluding zero. Grade hints require matching reviewers. This is exploratory evidence per goal. Repeated trials may be dependent, the t approximation can be poor with skewed small samples, and there is no multiple-comparison correction. Check trade-offs and repeat on a held-out task before acting.

The local leaderboard download includes these summaries and flagged round numbers under each board's `pairs`. There is no change to stored v1 reports.

**Störungsfrei** shows the share of matched rounds for each variant in which every attempt completed, with a 95% Wilson interval. A completed rejection counts as reliable execution. A successful retry after a timeout still leaves that round disrupted. The acceptance breakdown counts rounds where both, only the left, only the right or neither variant passed. Equal totals can hide failures on different rounds.
