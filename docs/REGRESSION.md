# Check saved results in CI

Use `check-regression` to decide whether a candidate stays within your thresholds on one task. It reads a [v1 plan and attempt journal](CONTRACT.md#file-layout) and prints JSON. It never dispatches work, executes submissions or modifies the evidence. A summary report alone lacks the plan and retry evidence required for this check.

## Try it offline

From the repository root, compare all candidates against the plan's baseline. The example exits 0 because A and B each have one accepted slot.

```sh
python3 -m paarlauf check-regression examples/plan.v1.json examples/attempts.v1.json
```

Save this policy as `regression.rules.json` to limit time and cost as well.

```json
{
  "schema_version": 1,
  "min_repetitions": 1,
  "max_accepted_drop": 0,
  "max_work_s_increase_pct": 25,
  "max_work_usd_increase_pct": 10
}
```

```sh
python3 -m paarlauf check-regression examples/plan.v1.json examples/attempts.v1.json \
  --candidate B --rules regression.rules.json
```

This command deliberately exits **1**. B takes 90 seconds including its timed-out attempt. A takes 60 seconds. The 50% increase exceeds 25%. Work cost rises from USD 2.00 to USD 2.20, exactly the allowed 10%. Raising the time limit to 50% makes this example pass. Adding `"max_defects_increase": 0` then produces **3** because the fixture has no defect counts.

## Reuse a policy

Only `schema_version` (integer 1) is required in a policy file. Use nonnegative values. Unknown keys and duplicate JSON fields are errors. A change equal to a limit passes.

| Rule | Default | Meaning |
| --- | --- | --- |
| `min_repetitions` | 1 | Positive integer minimum of evaluated slots per variant |
| `max_accepted_drop` | 0 | Maximum decline in accepted slots, in whole slots |
| `max_defects_increase` | off | Maximum increase in total defects, in whole defects |
| `max_work_s_increase_pct` | off | Maximum percentage increase in elapsed work seconds |
| `max_work_usd_increase_pct` | off | Maximum percentage increase in work cost |

Acceptance counts a slot at most once. Defects use the last completed evaluation per slot and require full coverage. Work totals include all retries and exclude judging. An active time or cost rule needs every reading. When the baseline total is zero, only zero passes a percentage rule. Unknown prices stay unknown.

## Compare two runs of a frozen plan

For CI, keep the previous journal and your policy in a trusted location. Supply the new run first. With `--against`, each variant is compared to the same ID in the earlier run, including the baseline. Omit `--candidate B` to check every variant. For example, after making the inputs available to a CI job, use this step.

```yaml
- name: Check candidate B against its earlier run
  run: |
    python3 -m paarlauf check-regression current/plan.json current/attempts.json \
      --against previous/plan.json previous/attempts.json \
      --rules regression.rules.json --candidate B
```

Each study needs a distinct ID. Every other plan field must match, including task, starting revision, prompt and fixture hashes, hidden checks, rubric, tooling, accounting, environment, seed, budget, variants, repetitions and dispatch positions. Array order is irrelevant. To evaluate an intentional workflow or model change, declare both variants in one plan and omit `--against`.

The command validates the entire snapshot even when filtering candidates. It checks recorded variant and condition identities, model consistency where calls report model IDs, and host identity and exclusivity for the recorded AV suites. It cannot verify the recorder's claims or detect unrecorded provider changes.

| Exit | Status | CI interpretation |
| --- | --- | --- |
| 0 | `pass` | All enabled checks passed. Both variants can still have zero acceptances. |
| 1 | `regression` | At least one threshold was exceeded, even if a different metric was unavailable. |
| 2 | `invalid` | Incompatible studies or conflicting evidence. Malformed files, bad rules and invalid selectors use the same exit with an error on stderr instead of a JSON result. |
| 3 | `unknown` | Insufficient coverage or unavailable evidence for an enabled check. |

An unstarted or unresolved slot, a slot with no completed evaluation, too few repetitions, unavailable AV host evidence or missing model observations on one side of a replay blocks the comparison. Inspect top-level `reasons` for these cases and incompatible studies. Otherwise inspect `comparisons[].checks` for the two values and status of each metric. Only exit 0 passes the CI step. Passing measures adherence to the policy on the recorded samples. It does not establish statistical significance, absolute correctness or budget compliance with missing usage. Remove the step to disable enforcement. No data migration is needed.
