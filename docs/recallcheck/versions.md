# Recall Check: versions

| item | version | where |
|---|---|---|
| Rules | `recallcheck-rules-2026.12.1` | `decisionkit/recallcheck/engine.py` `RULE_VERSION` |
| Fixture notices | `fixture-2026-12-12.2`, snapshot `2026-12-12T00:00:00Z` (demo checks: "demo snapshot dated 2026-12-12") | `decisionkit/recallcheck/fixture_specs.py` |
| Demo clock | `2026-12-13T12:00:00Z` | `fixture_specs.DEMO_CLOCK` (demo, tests, evaluation) |
| Evaluation set | `recallcheck-eval-2026.12.1`, seed 2612 | `eval/recallcheck/gen.py` |
| Simulated model | `SimModel` from `decisionkit/core/simmodel.py` | modes ok, noisy, adversarial, timeout, malformed |
| Simulated recognition | `decisionkit/core/simocr.py` | text embedded in demo PNGs |

Each result records the rule version, and each checked source records its version and snapshot time
(`result_sources`). A correction re-runs the current rules and marks the earlier result out of date.

## Changes

| date | version | change |
|---|---|---|
| 2026-12-13 | rules 2026.12.1 | First version: four states, CPSC, NHTSA (vehicles and seats), openFDA food and drug as background, recognition boxes, subscriptions, `false_safety_claim` stop |
| 2026-12-13 | rules 2026.12.1 | Fix during build: the list parser no longer reads words such as "manufactured" as identifiers (regression R01) |
| 2026-12-13 | rules 2026.12.1 | Fix during build: child seats search the model years around the manufacture date (R02) |
| 2026-12-13 | rules 2026.12.1 | Fix during build: correcting the no-sign-in sample applies the corrected value (R03) |
| 2026-12-13 | rules 2026.12.1 | Fix after evaluation: a child seat without a readable manufacture date searches recent model years and says the date is missing instead of "Could not complete" (R11, R12) |
| 2026-12-13 | rules 2026.12.1 | Audit fixes: batch endpoint; FDA food and drug records give one "confirm on FDA's page" to-do and refuse remedy tracking; NHTSA VIN warning on vehicle results; a model summary slip is discarded and logged instead of pausing (R09, R10); live sources unreviewed until a recorded review; demo checks keep working past the freshness window (R13); food to-do (R14); accepted hand-offs only; fictional smoked-fish brand renamed to Glimmerfin and every fixture product marked "(fictional product)" (fixtures rebuilt as `fixture-2026-12-12.2`); evidence without wall-clock timings |

To change rules: bump `RULE_VERSION`, add a regression case, run `sh eval/recallcheck/check.sh`, and note it here.
To refresh fixtures: edit `fixture_specs.py`, bump `FIXTURE_VERSION` and `SNAPSHOT_AT`, run
`python3 -m decisionkit.recallcheck.build_fixtures`, then the tests and the evaluation.
