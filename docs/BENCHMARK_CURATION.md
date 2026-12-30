# Curating external benchmarks

Use [the external radar](BENCHMARK_RADAR.md) to decide what merits review. A discovery record is a link to a source. The runnable [library](LIBRARY.md) is a separate inventory. A new suite earns its place by testing a capability that changes a real decision.

## Optional metadata check

Run `python3 tools/benchmark_radar.py` from the repository root to produce a Markdown list of public leads. This optional command uses the GitHub API and a trusted Python CA store. If present, `GITHUB_TOKEN` goes only to api.github.com. The command inspects 16 watched repositories and rotates through two of twelve search terms each week. Partial results return status 1. It never installs dependencies, calls a model or runs a benchmark.

Use the links to inspect actual changes. Check for new evaluators, changed rules or revised datasets. Search rank and a recent push say little about the quality of a benchmark.

## Selection and review

The curator updates the source profile in a docs-only change. Record the date, owner, canonical URL, upstream ID, dataset split and revision, harness commit, evaluator revision, license for each component, access restrictions, required runtime and reset policy. Keep historical versions distinct. Deduplicate by canonical project, task ID, split and evaluator version. A fork needs a material difference described against its parent.

| Dimension | Examples and questions |
| --- | --- |
| Capability | Repository change, debugging, terminal, tool choice, executed MCP action, multi-turn service, browser, desktop, research, retrieval, visual control, generation or optimization |
| Observable outcome | A passing regression suite, correct final state with unrelated data preserved, exact answer, judge rubric, blind preference or resource measurement |
| Environment | Single function, isolated project, persistent shell, local tool server, browser, VM, interactive simulator, dataset or GPU |
| Conditions | Language, modality, provider access, hidden assets, allowed tools, retries, budget, evaluator cost, hardware and time |
| Evidence | Public practice, held-out, synthetic, external aggregate or independently reproduced. Record contamination and missing evidence explicitly. |

Ask which variant decision could change. Prioritize a missing capability with a verifiable outcome, a resettable environment and modest requirements. Keep expensive or inaccessible suites under **Defer** with a concrete unblock condition. Keep superseded or compromised suites under **Historical**. Do not rank by task count, repository popularity or a single combined score.

**Review gate.** A second reviewer reads the primary task and actual evaluator independently. They must be able to describe one plausible false pass and one false rejection, explain what the score cannot mean, and identify all network, account, fixture and redistribution requirements. Unknown rights block bundling. Missing isolation, leaked solutions or mutable live state block a local run. A reviewed link can remain useful even if execution is blocked. Record the review decision with its reason and next check in the change history.

## Before any future execution

1. **Verify provenance.** Pin the source, dependencies, image digests, split, public prompt, hidden checks and budget. Keep solutions, assessor state, future commits and test expectations outside the agent workspace. Use only material authorized for this purpose.
2. **Check the evaluator in isolation.** In a disposable, offline, scoped worker, test a known acceptable result, a known incorrect result and an unchanged starting state using authorized upstream fixtures. For tool use inspect an actual invocation and verify the resulting state. Check that unrelated state survives. A text prediction of a tool name is a different task.
3. **Reset and repeat.** Run each control twice from clean snapshots, reverse order and compare verdicts. Check cancellation, timeout, empty output, partial writes and a missing dependency. Separate infrastructure problems from rejected answers. Halt if state leaks, a known-bad answer passes, a known-good answer fails, or the same deterministic control changes verdict.
4. **Approve a pilot separately.** Show recipients, data, expected calls, evaluator cost and hard limits before authorization. Keep simulator, judge, agent and program measurements separate. A single case verifies a path. Require repeated matched pairs and an unseen case before proposing a workflow change.
5. **Publish scope accurately.** An upstream-equivalent run requires the upstream protocol. Any change to environment, score, tool access, split, time limit or judge gets an adaptation ID, a delta note and separate results. Only a signed-off adapter with regression evidence may enter the runnable library. On upstream drift retain the last proven version, quarantine the revision and repeat the checks. Previous reports keep their original identities.

## First review decisions

| Candidate | Independent check | Decision |
| --- | --- | --- |
| MCPMark filesystem | A file in the correct size bucket can still have altered contents. A stricter local hash check would change the score. | First integration candidate after fixture rights and a resettable MCP service are verified. Preserve the upstream metric separately from any integrity check. |
| Terminal-Bench 2.0 | The selected verifier installs dependencies and its task allows internet. The current shell discards writes after each command. | Hold until the persistent runtime and dependency policy are resolved. |
| SWE-bench Multilingual | The selected Java case requests a feature, a full build and regression coverage. A successful scoped function cannot establish that outcome. | Hold for a project-capable worker and a review of the project license, image and test lists. |

These are desk-review decisions. No third-party benchmark was installed or run. The offline unit tests cover discovery, validation, rotation and failures. Future adapter checks need their own evidence.
