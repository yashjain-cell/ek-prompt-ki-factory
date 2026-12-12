# FactoryX specification

The single source of truth for what FactoryX must do, what's done, and what's next. It's kept in sync with the code after every module.

| File | What it's for |
|---|---|
| [requirements.md](requirements.md) | Every requirement from `chatgpt-prompts.text` (Prompts 1–7) and the operator's later requirements, each with an id, status and the tasks that deliver it. Also records which prompts were actually given to the implementer. |
| [plan.md](plan.md) | The roadmap: modules in implementation order, a summary card per module, when model credentials are needed, and the working agreement. |
| [progress.md](progress.md) | Calculated progress (overall and per module), blocked items, known issues, history. |
| [architecture.md](architecture.md) | The current architecture, data model, state machines, planned components and the decision log (D1–D11). |
| [modules/](modules/) | One design spec per module: purpose, functionality, technical notes, dependencies, verification, completion criteria. |
| [buildathon-compliance.md](buildathon-compliance.md) | Staging list (`BX-nn`) of gaps against the buildathon guidelines, with a merge decision per task. Not counted in progress until merged into a module. |
| [tasks/](tasks/) | One task list per module, with statuses. See [tasks/README.md](tasks/README.md) for the legend and update rules. |

## Status legend
`[x]` verified · `[?]` partial or unverified · `[~]` in progress · `[ ]` pending · `[!]` blocked on outside input.

## Updating progress
```sh
python scripts/spec_progress.py      # prints the tables used in progress.md
```

## Current headline (2026-12-11)
41% of tasks verified (60/148). The TESTING phase runs real checks on the integrated code (M04-T10/T11/T15, M05-T01/T02); projects now stop at REVIEWING. **Next on the end-to-end path: self-healing (M05-T06/T07), then REVIEWING (M05-T04/T09)**. Model credentials: can be configured now for a first real-model run (M02-T18); see progress.md.
