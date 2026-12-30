# External benchmark radar

**Reviewed 16 December 2026.** Start with SWE-bench Multilingual for repository work, Terminal-Bench for shell work and MCPMark for tool use. All three expose what the evaluator checks and have examples that illustrate where a local replay could change the result.

These 17 profiles are reading material. None installs a dependency, supplies an executable Paarlauf task or establishes a local score. The review covered public documentation, dataset cards and evaluator source. No gated data was accessed and no benchmark was run.

## What the priorities mean

- **First review** identifies three concrete cases worth inspecting before any integration work.
- **Next** identifies a useful measurement for a specific follow-up question.
- **Defer** marks a dependency on services, infrastructure, access or judgment that would dominate the comparison today.
- **Historical** preserves context for older claims.

The [repository runner](AGENTS_REPLAY.md#temporary-full-repositories) supports selected files or temporary full Git snapshots with preinstalled dependencies. Only full snapshots retain shell writes across commands. SQLite and local stdio MCP run offline. Browser support requires a separately provisioned image. This does not establish parity with upstream suites or their services. The [community format](COMMUNITY.md) carries local templates only.

The links below identify upstream material. License labels report what the linked maintainers declare for code and data separately. **Unknown** means the reviewed sources did not establish the terms for that component. A repository license alone cannot establish terms for downloaded fixtures, third-party projects or images. A pinned example still needs its environment and dependencies identified. Use the [curation process](BENCHMARK_CURATION.md) before considering any source further.

## First review

### 1. SWE-bench Multilingual · repository changes

**Question.** Does independent review help an agent change a project in a language the team uses? The [suite design](https://www.swebench.com/multilingual.html) covers 300 issues across C, C++, Go, Java, JavaScript, PHP, Ruby, Rust and TypeScript. The unit of work is a patch against a base commit. The tests for the requested behavior must start passing and the specified regression tests must keep passing.

**Inspect** `apache__druid-13704` in the [public dataset](https://huggingface.co/datasets/SWE-bench/SWE-bench_Multilingual) at [revision 846e647](https://huggingface.co/datasets/SWE-bench/SWE-bench_Multilingual/commit/846e647b9f33c0b51b739d005d13d85493c9af09). This Java/Maven case adds a [post-aggregation operation](https://github.com/apache/druid/issues/13703). It measures feature work. A separate bug-fix case would be needed for a claim about repairs. The [Python/Docker harness](https://github.com/SWE-bench/SWE-bench) and dataset card both declare MIT. Review each project's terms separately.

**Exclusion and next check.** The full build and dependencies exceed the scoped worker's capabilities. The dataset includes hints, reference patches and tests in the same row. Inspect the base revision, image digest and both test lists. Reject cases with ambiguous requirements or no regression coverage for a regression study. Keep the public solution, later discussion and test patch outside the agent's view. The harness caches by run and instance ID, so reusing a run ID across patches can reuse a previous result.

### 2. Terminal-Bench 2.0 · sustained shell work

**Question.** Can the agent manage a multi-step investigation when its commands change the environment? [Terminal-Bench 2.0](https://github.com/harbor-framework/terminal-bench-2) supplies container tasks with public solutions and task-specific tests. [Harbor](https://github.com/harbor-framework/harbor) orchestrates the work and reads [verifier rewards](https://docs.harborframework.com/tasks/overview). Both repositories declare Apache-2.0. Terms for individual base images and downloaded assets are unknown here.

**Inspect** [`cancel-async-tasks`](https://github.com/harbor-framework/terminal-bench-2/blob/2fd12b88aafdd04a52c298e3940bcb189f9766d6/cancel-async-tasks/task.toml). The task covers Python concurrency and cleanup after cancellation. Its [shell verifier](https://raw.githubusercontent.com/harbor-framework/terminal-bench-2/2fd12b88aafdd04a52c298e3940bcb189f9766d6/cancel-async-tasks/tests/test.sh) invokes pytest under Python 3.13 and writes a binary reward.

**Exclusion and next check.** This manifest permits internet access and budgets 900 seconds for verification. The verifier installs software at test time. Inspect the complete dependency list, command state, image digest and access to the reward file. Exclude the case from offline replay as shipped. Removing downloads or changing limits creates an adaptation. Keep public solutions and verifier files away from the work session.

### 3. MCPMark Verified · actual MCP calls

**Question.** Can an agent use the Model Context Protocol to change a filesystem correctly? The [Verified standard suite](https://github.com/eval-sys/mcpmark) includes a filesystem service requiring no external service account. Model access is separate. The Python pipeline supports Docker. The repository declares Apache-2.0. Terms for the [automatically downloaded test folders](https://mcpmark.ai/docs/mcp/filesystem) are unknown.

**Inspect** `file_property/size_classification`. The [pinned verifier](https://github.com/eval-sys/mcpmark/blob/cd45b7f57923b9b3985467f5139927575f83141c/tasks/filesystem/standard/file_property/size_classification/verify.py) checks file placement, names, size ranges, root contents and counts. A passing result alone cannot establish byte-for-byte preservation. The verifier and example trajectories are public.

**Exclusion and next check.** Paarlauf's own file actions bypass MCP. Inspect the server version, fixture provenance, reset boundary and automatic retry behavior. Require evidence that the server sees only a disposable task root and that every attempt is accounted for. A separate content-integrity check would change the acceptance rule. Exclude live account services from this study.

## Repository work, performance and data

| Priority and source | Work and measurement | Runtime, access and terms | Exposure and integration limit |
|---|---|---|---|
| Next · [SWE-bench Pro V2](https://github.com/scaleapi/SWE-bench_Pro-os/blob/main/v2/README.md) | Long repository changes. Reapply the patch to a clean image and check both new and regression tests. | Public [V2 split](https://huggingface.co/datasets/ScaleAI/SWE-bench_Pro) with Go, Python, JS and TS. Harbor on Linux/amd64. Code MIT. Data under upstream project licenses. | Public patches and tests. The locked protocol isolates agent networking, but some verifiers fetch Go modules. Keep V1, V2, HARD-51 and private results separate. |
| Next · [SWE-Perf](https://github.com/SWE-Perf/SWE-Perf) | Optimize real Python projects. [Measure runtime change](https://github.com/SWE-Perf/SWE-Perf/blob/main/evaluation/README.md) and require separate evidence of preserved behavior. | Python/Conda, public [test split](https://huggingface.co/datasets/SWE-Perf/SWE-Perf). Code license unknown. Dataset card declares Apache-2.0. | Reference patches and target hints can reveal the optimization. Separate oracle and realistic settings. Needs controlled CPUs and repeated workload timings. Agent elapsed time measures something else. |
| Defer · [MLE-bench](https://github.com/openai/mle-bench) | Train models and submit predictions for Kaggle competitions. Compare each competition's metric and the fraction earning any medal. | Python, substantial compute, Kaggle credentials for downloads. [MIT covers code](https://github.com/openai/mle-bench/blob/main/LICENSE). External data terms vary by competition. | Public solutions and new splits drawn from public training data create exposure. Requires private test labels, isolated data staging and a compute budget beyond the runner. |
| Historical · [SWE-bench Verified](https://huggingface.co/datasets/SWE-bench/SWE-bench_Verified) | Resolve Python issues against fix and regression tests. Useful for tracing old results. | Public 500-case subset. [Python/Docker code](https://github.com/SWE-bench/SWE-bench) MIT. Separate dataset terms unknown. | [OpenAI's audit](https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/) reports contamination and tests excluding valid fixes. Full project images are required. Avoid using it as fresh evidence. |

## Tools and multi-turn service

| Priority and source | Work and measurement | Runtime, access and terms | Exposure and integration limit |
|---|---|---|---|
| Next · [AppWorld](https://github.com/StonyBrookNLP/appworld) | Complete tasks across simulated apps via APIs. Database tests detect missed goals and collateral changes. Keep task and scenario completion separate. | Python 3.11+, downloadable bundles. [Public code is Apache-2.0](https://github.com/StonyBrookNLP/appworld#lock_with_ink_pen-license). Protected code and task data add an encryption requirement for public redistribution, including derivatives. | Keep solutions and graders private. Requires an isolated persistent interpreter, app databases and reset between attempts. Plaintext collections cannot carry protected material under those terms. |
| Next · [τ-Bench 2.0, text-v1](https://github.com/sierra-research/tau2-bench) | Resolve airline, retail or telecom requests with a simulated caller in six languages. [Task rewards](https://github.com/sierra-research/tau2-bench/blob/main/src/tau2/evaluator/evaluator.py) can combine state, tool actions and model-judged communication. | Python 3.12–3.13. Public repository, model access for simulation and judging. Code MIT. Separate data terms unknown. | Public tasks and personas. Freeze language, caller, policy and judge. A one-way text request cannot reproduce a dialogue. Keep simulator and judge usage visible. |
| Defer · [MCP-Atlas](https://github.com/scaleapi/mcp-atlas) | Coordinate tools across 36 real MCP servers. The suite uses a model judge for pass rate and coverage. Tool traces support diagnosis. | Python 3.10+, Docker and jq. Some servers require keys and prepared data. Code MIT. [Task data](https://huggingface.co/datasets/ScaleAI/MCP-Atlas) CC BY 4.0. | Expected calls and answers are public. External state can change. Requires service isolation and judge access. Treat coverage as judged evidence. |

## Browsers and desktops

| Priority and source | Work and measurement | Runtime, access and terms | Exposure and integration limit |
|---|---|---|---|
| Next · [WebArena](https://github.com/web-arena-x/webarena) | Navigate sites and complete transactions. [Evaluators](https://github.com/web-arena-x/webarena/blob/main/evaluation_harness/evaluators.py) inspect URLs, page content and answers. Some fuzzy comparisons call a model. | Public Python/Playwright harness, self-hosted sites. Code Apache-2.0. Site data terms unknown. | Public test configurations expose answers. Requires resettable sites, browser sessions and isolated accounts. Demo sites are for inspection. |
| Defer · [VisualWebArena](https://github.com/web-arena-x/visualwebarena) | Use images to find or change listings. [Evaluators](https://github.com/web-arena-x/visualwebarena/blob/main/evaluation_harness/evaluators.py) include page checks, image matching and vision-model questions. | Python 3.10 or 3.11, browser, hosted replicas and images. Public code MIT. Image and site data terms unknown. | Public configurations and images can disclose targets. Requires visual input, site resets and a fixed captioner or vision judge where used. |
| Defer · [OSWorld 2.1](https://github.com/xlang-ai/OSWorld-V2) | Operate a desktop across applications and respond to changing state. Keep [binary completion and partial checkpoint scores](https://osworld-v2.xlang.ai/) separate. | Python, matching guest image and mock websites. Code and gated [task classes](https://huggingface.co/datasets/xlangai/osworld_v2_tasks) declare Apache-2.0. [Complete assets](https://huggingface.co/datasets/xlangai/osworld_v2_assets_gated) are gated, terms unknown. | Keep evaluator classes and reference assets out of the guest's view. Needs a disposable desktop, coordinated service resets and a release-matched environment. |

## Context and research

| Priority and source | Work and measurement | Runtime, access and terms | Exposure and integration limit |
|---|---|---|---|
| Next · [BrowseComp-Plus](https://github.com/texttron/BrowseComp-Plus) | Find evidence in a fixed corpus. Use relevance judgments for retrieval metrics such as nDCG@10. The upstream end-to-end answer score uses a model judge. | Python, local index. Public code, [queries](https://huggingface.co/datasets/Tevatron/browsecomp-plus) and [corpus](https://huggingface.co/datasets/Tevatron/browsecomp-plus-corpus) declare MIT. Review source document terms separately. | Obfuscated answers and relevance labels must stay outside the index. Needs a frozen retriever, corpus version and tool interface. |
| Next · [RULER, classic synthetic tasks](https://github.com/NVIDIA/RULER) | Track variables and retrieve facts as context grows. The [scorer](https://github.com/NVIDIA/RULER/blob/main/scripts/eval/synthetic/constants.py) measures reference substrings found, allowing partial credit. | Public Python generator and scoring code Apache-2.0. Separate terms for generated data and external source texts unknown. | Familiar templates or repeated seeds can inflate performance. Fix tokenizer, generation seed, length and truncation. This measures context handling in a model call. |
| Defer · [GAIA](https://huggingface.co/datasets/gaia-benchmark/GAIA) | Combine search, file reading and reasoning. The [Python scorer](https://huggingface.co/spaces/gaia-benchmark/leaderboard/blob/main/scorer.py) compares normalized numbers, strings and ordered lists. | Gated data with resharing restrictions. Test answers are private. Separate scorer and dataset licenses unknown. | Validation answers are exposed to authorized readers. Requires attachment handling and search. Private test grading cannot be independently reproduced here. |
| Defer · [BrowseComp](https://openai.com/index/browsecomp/) | Search the live web for hard-to-find facts. The [Python evaluator](https://github.com/openai/simple-evals/blob/main/browsecomp_eval.py) uses a model to judge agreement with a short answer. | Public [simple-evals release](https://github.com/openai/simple-evals) lists MIT for the code and benchmark. Web page rights vary. Search and judge access are separate. | Obfuscation cannot prevent answer leakage through search. Changing pages, search rankings and judge versions prevent a fixed offline replay. |

For a decision about a team workflow, reserve a fresh authorized task in the same class under the [experiment design](../DESIGN.md). Keep external claims separate from [local attempts](CONTRACT.md#inputs). A partial reward, model judgment or published success rate provides no independent count of remaining defects.
