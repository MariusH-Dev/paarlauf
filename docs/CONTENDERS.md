# Configuring variants in a benchmark series

Open **Neue Serie**, select one or more [library tasks](LIBRARY.md), then choose **Varianten wählen**. Use **+ Variante hinzufügen** for up to eight variants. A is the reference. Each letter retains its configuration across all selected tasks and rounds. Within each study the seed determines execution order. Each task and round has a separate study, including separate attempt and source files.

To isolate effort, choose Codex for A and B, enter the same model ID twice, keep both workflows on **Direkt**, and set different efforts such as `low` and `high`. To compare two local models, select the same local server twice and enter two installed model IDs. You can also mix local servers, cloud CLIs, workflows and models. The preview lists the recipients before you confirm. Only use tasks and source you can disclose to those recipients. Check the optional source reviewer as well.

## Selection rules

Each series configuration has a `contenders` array of 2–8 objects. Each object has four required strings. Example with placeholder model IDs.

```json
[
  {"cli":"codex","model":"example","effort":"low","workflow":"direct"},
  {"cli":"codex","model":"example","effort":"high","workflow":"direct"},
  {"cli":"ollama","model":"local:7b","effort":"server-default","workflow":"self-check"}
]
```

| Adapter | Model selection | Requested effort |
| --- | --- | --- |
| `claude-code` | CLI model ID or alias | `low`, `medium`, `high`, `xhigh`, `max` |
| `codex` | CLI model ID | `low`, `medium`, `high`, `xhigh` |
| `pi` | `provider/model` | `server-default` |
| `ollama`, `lmstudio` | Installed model ID on the selected server | `server-default` |

Exact duplicates are rejected, including model IDs differing only in case. Use **Wiederholungen** for repeated measurements. Local model availability is checked for every selected local variant before the first contestant runs in each study. A server may forward data elsewhere, so only configure trusted endpoints. A model or CLI can reject unsupported efforts. Model aliases can change and the recorded request cannot establish which effort the provider actually used.

`direct` asks for a solution. `self-check` adds a verification instruction to the same call. For JavaScript functions, `test-review` uses the same variant in a separate call to suggest a regression test. A reproduced mismatch triggers a repair call. A series containing a RAM task supports only the first two workflows. Optional source grades are a separate evaluation.

## How to read the result

- A workflow change alone uses report factor `workflow`. Model alone or effort alone uses `model`, with requested effort stored in `config`. Changing adapters or multiple dimensions uses `bundle`. Only attribute differences to a single factor when all other conditions are held fixed.
- The plan records installed CLI version strings where available. New attempts retain the selected adapter in `observations.provider`. A conflicting reported Claude model stops evaluation of that submission. Inspect individual evidence before drawing conclusions from the [leaderboard](LEADERBOARD.md).
- Wall time, token limits and Claude work allowances apply per variant per study, including calls for test review and repair. A token limit is checked after each answer and one call may overshoot. Claude USD amounts are provider estimates. For the other adapters USD usage remains unknown, even when a plan without Claude uses a zero placeholder and `tokens-only-unpriced-v1`. Source assessment costs are recorded separately.
- A total USD reservation requires a finite per-run allowance and exclusively Claude Code for work and optional reviews. The series must fit up front. Missing or excessive reported costs block further paid calls under this reservation. A reservation cannot prevent an individual response from exceeding its allowance.

The existing `experiment` CLI retains its two-variant flags. The additional provider observation requires no migration of prior studies. To return to paired experiments, use the existing pair form or CLI and keep series files separate from any older application version.

Run `python3 -m unittest discover -s tests -p test_contenders.py -v` for offline tests with simulated responses.
