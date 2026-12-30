# Designing a paired study

**Decision.** Is a separate test-writing review worth its extra cost on a team's own changes?

1. Before starting, select a task and pin its starting revision, environment, human answers, budget, rubric and hidden acceptance tests. Reserve at least one fresh task for checking whether the result transfers.
2. Run the existing workflow and a variant with a fresh reviewer. Give that reviewer the task, agreed scope and code. Withhold the implementation history. Keep total budget caps equal. Randomize run order and create a fresh checkout for each independent run.
3. Validate a claimed bug with a reproducible test in isolation. Record disputed scope separately. Assess both final changes with the same withheld evaluation. Using only tests written by one variant as the outcome would favor that variant.
4. Save the outcome of every attempt, including failures, timeouts, retries and costs. Preserve the hash of each check and external fixture. Keep per-task outcomes separate. Report the cost of judging separately from the cost of doing the work.
5. Compare remaining defects and acceptance results first. Report cost and elapsed time alongside quality. Measure recall only when handoff is an explicit part of the task. Avoid inferring a general winner from a single issue.
