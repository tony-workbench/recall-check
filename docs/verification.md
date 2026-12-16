# Plan verification

One row per plan item in `docs/checklist.md` (51 items: page 7, Recall Check, and the shared pages 1, 2 and 8 to 13), each checked against the code in this repository.
Statuses:

- **Met**: built, and checked here by reading the code and running the tests or commands named in the row.
- **Simulated**: built and tested against a local stand-in, because the real service needs a key, an account, network
  access, real people or real stores.
- **Not doable here**: the part that is left needs something this environment cannot provide (the reason is given).
- **In another repository**: the item belongs to another of the five tools and is checked in that tool's repository;
  the row says which and how this repository handles its side.
- **Gap**: not met by the current code; the row says what is missing.

Date checked: 2026-12-14.

The plan's numbers are targets, not results. Every measured number below is copied from `evidence/recallcheck/claims.json` (and the evidence file it points to); where a measured result falls short of a plan target, the row says so.

How it was checked: `./verify.sh` on a fresh copy of this repository (six steps: 198 tests, `eval/recallcheck/check.sh` rerun with the result compared byte for byte against the committed evidence, `python3 -m decisionkit validate` (23 claims, 3 evidence files, 0 marked doc lines in `docs/recallcheck/*.md`, 3 markers in `README.md`), the demo, the drills that apply, and an English-only scan), on Python 3.15 and on Python 3.9. Pages in a browser: `scripts/screens.py` opens all 10 pages of this repository at a 1440 x 900 page with the rules listed in the README; the cloud dry run (`tests/mac_dry_run.py`, see `evidence/mac-dry-run.json`) runs `run_on_mac.sh` against a stand-in browser and puts back every kind of fault the earlier real-browser rounds found. Real Chrome on the Mac: round 5 (2026-12-14) passed and the repository was made public after it. Round 6 (2026-12-14) passed every page, but the evidence and batch tables never showed in a picture, so two pages that show them were added, checked at phone width as well. Round 7 (2026-12-16) showed them, and found that the phone check had run at 500 px, the narrowest window Chrome opens on a Mac, and that the official channels were printed as plain text after a comma. Both are fixed, and round 8 (2026-12-16) passed all 10 pages, with the phone check at 390 px and each picture looked at.

Page 7 rows are carried over from the five-tool repository, where they were checked on the same code; their tests are in this repository and run in step 1.

**Counts: Met 34, Simulated 15, Not doable here 1, In another repository 1, Gap 0.**

## Page 1 · Portfolio

| ID | Status | Where built | How checked |
|---|---|---|---|
| P1.1 | Met | `decisionkit/recallcheck/` (`service.py`, `cli.py`, `__main__.py`), page `site/recallcheck/`, `skills/recallcheck/SKILL.md`; the other four tools are their own repositories | `python3 -m decisionkit.recallcheck demo` exits 0 and `test_recallcheck_service` passes (step 1 of `./verify.sh`); the four other tools are checked in their repositories. |
| P1.2 | Met | `decisionkit/cases.py:case_a`; `core/dossier.py` hand-offs; `core/handoff_file.py`; committed files in `handoffs/`; `site/dossier/` download and open | The five-tool path runs across five repositories through hand-off files: `test_integration.LinkedCases.test_case_a_five_handoffs` checks the part this tool does, that its written files equal the committed ones and that the files it reads are taken; `test_handoff_file` checks export, import, digest and the second yes. |
| P1.3 | Met | Case A step 05 in `decisionkit/cases.py` | `python3 -m decisionkit.cases` prints step 05; the other steps run in their own repositories from the committed hand-off files. |
| P1.4 | Met | Recall Check: conditions, missing fields and the official link | `test_recallcheck_service` passes. |
| P1.5 | Met | `site/assets/app.js` (`PRODUCTS`, `header()`), called by every page | Every page script calls `header(...)`; the header names this tool and links the other four to their repositories. |
| P1.6 | Met | This repository holds only Recall Check plus the shared `core/` and `shared/` packages | `./verify.sh` passes on a fresh copy with no other tool present; `python3 -m decisionkit.recallcheck demo` exits 0. |
| P1.7 | Met | Footer and `site/status.html` list simulated parts; `decisionkit/validate.py` ties claims to evidence | `test_server` passes; every evidence file names its simulated model and sample source; `python3 -m decisionkit validate` passes. |

## Page 2 · User experience

| ID | Status | Where built | How checked |
|---|---|---|---|
| P2.1 | Met | `site/index.html` ("What do you have?", Take a photo, Choose a file, Paste text), `server.py`, `router.py` | `test_core.Routing` passes; recognition is the simulated `simocr`; input for another tool is routed to that tool's repository (`installed: false`). |
| P2.2 | Met | `core/accounts.py`, `POST /session/open`, `/session/trial` | `test_platform_accounts.DeviceSyncHttp` and `test_core.Workspaces` pass; an anonymous call returns the full result and asks for sign-in only to save. |
| P2.3 | Met | `router.py` and the page hand-off through `sessionStorage` | `test_core.Routing` passes; a route to a tool that is not installed returns its repository address. |
| P2.4 | Met | `site/index.html` ("To handle today", "Already handled"), `core/reminders.py` | `test_core.Jobs` and `test_recallcheck_service` pass. |
| P2.5 | Met | `core/dossier.py`, `site/dossier/` (attach a saved result, download and open hand-off files) | `test_core.Handoffs` and `test_handoff_file.RoundTrip` pass. |
| P2.6 | Met | `core/dossier.py` (`HANDOFF_FIELDS`, propose, accept), `core/handoff_file.py` (import asks again) | `test_core.Handoffs` and `test_handoff_file.Import` pass: only listed fields, only after yes, declined files pass nothing, changed files refused. |
| P2.7 | Met | `site/assets/app.css` (mobile first, wider grids from 900 px), exports of the tool's results | `scripts/screens.py` rules and `tests/test_screens_layout.py`; the cloud dry run checks every page at 1440 x 900 with a stand-in browser. |
| P2.8 | Met | Badges carry text (`app.js` `badge()`), `:focus-visible`, skip link, `.sr-file` inputs | `tests/test_site_style.py` passes. |
| P2.9 | Met | `site/assets/app.js` `drafts`, bound on home and the tool's page | `tests/test_site_style.py` passes; the error text says the draft is kept. |
| P2.10 | Met | `core/kit.py:Toolkit.correct`; change list on the tool's page | `test_recallcheck_service` correction tests pass. |

## Page 7 · Recall Check

| ID | Status | Where built | How checked |
|---|---|---|---|
| P7.1 | Simulated | `recallcheck/service.run_recognize`, `engine.analyze_boxes`, `site/recallcheck/` (boxes, low-confidence characters, confirm gate) | `test_recallcheck_service.Recognition.test_recognize_then_confirm_before_check`, `test_recallcheck_engine.Recognition` OK. Recognition is simulated (text embedded in demo PNGs). Box labels were 11 px in Mac round 1; now 12 px, and `tests/test_site_style.py` fails any size under 12 px. In round 2 the labels sat over the box above; they now sit in a list beside the photo, level with their box, and the self-check fails a label drawn over another box. Round 3's pictures showed it right, and round 4's automated page check in real Chrome passed it. |
| P7.2 | Met | `engine.match`/`decide`/`compose_summary`/`missing_for`, `service.run_check` (sources checked, coverage, last update, query; unchecked sources; retry) | `test_recallcheck_service.FourStates` and `Sources` OK; `test_recallcheck_audit_fixes.LiveSources.test_all_sources_failed_never_says_queried` OK. Notices are fictional fixtures. |
| P7.3 | Met | `engine.CATEGORIES`, `sources.query_cpsc`/`query_nhtsa`, VIN lookup referral | `test_recallcheck_service.Categories` (vehicle points to the official VIN lookup, seat by model and date), `test_recallcheck_engine.test_vehicle_never_matches_from_a_model_level_notice` OK. |
| P7.4 | Met | Food and drug as separate openFDA sources marked background, not publishable; FDA/FSIS referrals | `test_recallcheck_service.test_food_is_background_only`, `test_recallcheck_subscriptions.test_background_source_never_alerts` OK. |
| P7.5 | Simulated | `sources.REGISTRY` checks (license, coverage, updates, retractions) and `describe().publishable`; `subscriptions.fan_out` gate | `test_recallcheck_audit_fixes.LiveSources` (unreviewed live source labelled, not publishable, sends no alerts) OK. The real terms cannot be reviewed from here, so only the fixture sources count as reviewed. |
| P7.6 | Met | `engine.clean`/`relation`, `reliable_range`/`parse_codes` (unparsed ranges to manual review), original image kept as a blob | `test_recallcheck_engine.Identifiers`, `Codes`, `test_recallcheck_service.test_lot_range_needing_manual_review` OK. |
| P7.7 | Met | `recallcheck/subscriptions.py` (save with chosen alerts, unsubscribe, correct, delete, dedup by number and version, retractions) | `test_recallcheck_subscriptions` (11 tests) OK. |
| P7.8 | Simulated | Free lookups and official links; batch check (`/recalls/batch`, CLI, `skills/recallcheck/scripts/check_batch.py`); household sharing of saved items; snapshot statement and `live_check_shown_as_successful` | `test_recallcheck_audit_fixes.Batch`, `HouseholdSharing`, `DemoAfterExpiry` OK. Payment for the paid tiers is not taken. |

## Page 8 · Linked cases

| ID | Status | Where built | How checked |
|---|---|---|---|
| P8.1 | Met | `decisionkit/cases.py:case_a`, `handoffs/` | `python3 -m decisionkit.cases`: step 05 lot unreadable, retake B2604, matches with official link and remedy; reads the Return By file; `test_integration.LinkedCases.test_case_a_five_handoffs` passes. The other steps run in their repositories from the same committed files. The model, text recognition and the recall feeds are stand-ins inside a fictional case. |
| P8.2 | In another repository | Fine Print (https://github.com/tony-workbench/fine-print) | Case B is a contract on its own; `python3 -m decisionkit.cases` reports it as not this tool's part, with that reason. |
| P8.3 | Met | `decisionkit/cases.py` interruption (remedy part) | `test_integration.LinkedCases.test_interruption` passes: the remedy to-do stays open until the user marks it done. Return By is its own repository, so finishing a return cannot close it. |

## Page 9 · Engineering

| ID | Status | Where built | How checked |
|---|---|---|---|
| P9.1 | Met | `core/kit.py` (Toolkit, Product, Endpoint), `decisionkit/recallcheck/`, shared `core/`, outbox worker in `server.py`, `core/db.py` | `docs/architecture.md` read against the code; `test_core` passes. |
| P9.2 | Met | `Toolkit.call` gateway, `server.py`, `chat.py`, `sdk.py`, `skills/recallcheck/scripts/_client.py` | `test_core.Workspaces` and `test_server` pass. |
| P9.3 | Met | `POST /recalls/check` in `decisionkit/recallcheck/service.py`; the other four interfaces are in their repositories | `test_server` and `test_recallcheck_service` pass. |
| P9.4 | Met | `core/envelope.py` | `test_core.Envelope` passes. |
| P9.5 | Met | `Toolkit.correct`, `reminders.revoke_for_result`, `on_superseded` handlers | `test_recallcheck_service` passes. |
| P9.6 | Simulated | `core/db.py` (SQLite for PostgreSQL), `core/blobs.py` (folder for object storage), `core/outbox.py` | `test_core.Jobs` and `test_core.ChatAndSdk` pass. PostgreSQL and a real object store are not used (standard library only). |
| P9.7 | Met | `core/ledger.py` (`record_cost`, `cost_report`); `GET /costs`, `/usage`, `ops costs` | `test_platform_ops.CostsAndMetrics` passes. Unit prices are placeholders for the simulated stand-ins. |

## Page 10 · Quality and evaluation

| ID | Status | Where built | How checked |
|---|---|---|---|
| P10.1 | Simulated | `eval/recallcheck/`, `evidence/recallcheck/` (each batch names sample source, dataset version and denominator) | `sh eval/recallcheck/check.sh` reruns byte for byte (step 2 of `./verify.sh`). Measured on synthetic data with the simulated model: child products 40 of 40, vehicles and seats 40 of 40, food 30 of 30, near-negative false matches 0. |
| P10.2 | Simulated | Two arms on the same inputs and seeded simulated model | `evidence/recallcheck/two-way.json`: prompt only 21 vs 1 wrong answers. The prompt-only arm is a simulated error rate, not a real model. |
| P10.3 | Simulated | Rule and dataset versions per batch; truth specs apart from the product code (`eval/recallcheck/`); pending-evaluation text on the tool's page | `test_recallcheck_eval` passes. Truth labels are written apart from the product but by the same builder (an independent labeller needs real people). |
| P10.4 | Simulated | Five-stage traces in the tool's comparison evidence; injected faults | `test_recallcheck_eval` passes. The model is simulated. |

## Page 11 · Business

| ID | Status | Where built | How checked |
|---|---|---|---|
| P11.1 | Simulated | `core/ledger.py` (`PRICE_PLANS`, `meter`, `quota`), `GET /usage`, `site/help.html` | `test_platform_ops.CostsAndMetrics` passes; failures and replays are not billed. No payment is taken. |
| P11.2 | Met | Sample on the home page (Recall Check's sample button) and anonymous calls | `test_server` passes; an anonymous call returns the full result with an invitation to save. |
| P11.3 | Simulated | No-key examples: `skills/recallcheck/`, `python3 -m decisionkit.recallcheck demo` | `test_recallcheck_service` passes. Real customer orders and review time need real customers and people. |
| P11.4 | Simulated | `ledger.record_metric`, `metrics_report` at `GET /metrics` and `ops metrics` | `test_recallcheck_audit_fixes.EvaluationAndMetrics` and `test_core.Money` pass. Payments are sandbox only. |
| P11.5 | Simulated | `ledger.contribution`, `contribution_report` at `GET /metrics` | `test_core.Money.test_contribution_formula` passes. Revenue is sandbox only. |

## Page 12 · Delivery route

| ID | Status | Where built | How checked |
|---|---|---|---|
| P12.1 | Not doable here | A: anonymous trial, workspaces, evidence, `/me/delete`, outbox retry, correct and recompute, `samples_only`; B: `decisionkit/recallcheck/` with its coverage limits; C: `decisionkit/cases.py`; E: `site/help.html`, `/support`, `site/status.html` | `test_platform_ops.SamplesOnlyAndJobs` and `test_server` pass. D (an outside pilot) and E's blind tests need outside people. |
| P12.2 | Met | `decisionkit/drills.py`, `core/lifecycle.py` | `python3 -m decisionkit.drills` runs the drills that apply here: stale source and user exit (concurrent approval is Haggle's); `test_integration.Drills` and `test_platform_ops.RestoreWithTombstones` pass. |
| P12.3 | Met | Delivery pack `docs/recallcheck/`, `skills/recallcheck/`, `decisionkit/validate.py`, `README.md` with claim markers | `python3 -m decisionkit validate` returns PASS (23 claims, 3 evidence files, 0 marked doc lines in `docs/recallcheck/*.md`, 3 markers in `README.md`); `test_integration.Validator` passes. |
| P12.4 | Met | `core/controls.py` (`STOP_CONDITIONS`, `stop`, `resume`), `Toolkit._guard_egress` | `test_core.Controls`, `test_platform_accounts.CrossAccountEgress` and `test_recallcheck_service` pass. |

## Page 13 · Sources and limits

| ID | Status | Where built | How checked |
|---|---|---|---|
| P13.1 | Simulated | `core/integrations.py` (off by default, consent per request) | `test_platform_ops.Integrations` passes. All are local stand-ins. |
| P13.2 | Simulated | `recallcheck/sources.py` (CPSC, NHTSA, openFDA; off by default) | `test_recallcheck_audit_fixes.FoodBackgroundAndVehicleWarning` and `test_recallcheck_service` pass. Live endpoints are unreachable here; fixtures stand in. |
| P13.3 | Simulated | US-only region and holidays; `site/help.html`; `chat.py`; `decisionkit/agentverse.py` (offline manifest, not registered) | `test_platform_ops.AgentAdapter` and `test_core.ChatAndSdk` pass. Registering on an agent network needs an account. |

## Extras beyond the plan

| Extra | Where |
|---|---|
| Households with owner, member and viewer roles, invite codes, per-result or per-product sharing, shared to-dos | `decisionkit/core/household.py`, `core/accounts.py` (`ROLE_CAN`), `site/household/`, `tests/test_platform_accounts.py` |
| Device trial workspaces kept apart and merged only on a yes | `core/accounts.py`, `POST /session/trial`, `tests/test_platform_accounts.py` |
| Cross-account egress guard as a second check before any row leaves | `core/kit.py:_guard_egress`, `tests/test_platform_accounts.py` (`CrossAccountEgress`) |
| Metrics, usage and cost endpoints | `decisionkit/server.py` (`GET /metrics`, `/usage`, `/costs`), `core/ledger.py` |
| Backup and restore with a tombstone log (restore refuses a home without the log) | `decisionkit/core/lifecycle.py`, `ops backup` / `ops restore`, `tests/test_platform_ops.py` (`RestoreWithTombstones`) |
| Operator commands: status, jobs, retry, costs, metrics, off, on, resume, samples-only mode | `decisionkit/__main__.py` (`_ops`), `docs/runbook.md` |
| Support requests kept per workspace | `decisionkit/server.py` (`/support`), `tests/test_server.py` |
| Offline agent manifest and chat-protocol adapter | `decisionkit/agentverse.py`, `GET /agent/manifest`, `POST /agent/chat` |
| Python SDK and structured chat messages on the same gateway | `decisionkit/sdk.py`, `decisionkit/chat.py` |
| Hand-off files between the five repositories, with digest check and a second yes | `decisionkit/core/handoff_file.py`, `GET /links/<id>/export`, `POST /handoffs/import`, `site/dossier/`, `handoffs/`, `tests/test_handoff_file.py` |
