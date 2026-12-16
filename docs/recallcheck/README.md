# Recall Check

Recall Check compares what is printed on a product label (model, serial number, lot code, production or
best-by date) with the conditions of official recall notices, condition by condition, and says which of four
things is true:

| status | text shown | when |
|---|---|---|
| `matches` | Matches the notice | every condition of a notice is met by a confirmed label value |
| `possible` | Possibly related, more needed | a near model (one character, suffix, separator or leading zero away), a missing lot, serial or date, a vehicle notice that is model-level only, or a lot rule that needs manual review |
| `no_match` | No match this time | the listed sources were checked and no notice's conditions were all met; the page lists the sources, their coverage, last update and the query |
| `incomplete` | Could not complete | a needed source failed, is switched off or is older than its freshness limit, or the category is not covered; the unchecked sources are listed and the check can be retried; it is never shown as "no match" |

Recall Check never says that an item is "safe", "never recalled" or that "no recall exists". If the program's
own wording would say so, the output is blocked and the capability pauses itself (stop condition
`false_safety_claim`, see `runbook.md`). If only the simulated model's proposed summary says so (or copies the
label's text), that summary is discarded, the program's template summary is shown instead, and the discard is
logged (`recallcheck.model_summary_discarded`); a model slip never pauses the product.

**Offline demo.** This build cannot reach the official interfaces (the build machine's proxy refuses
saferproducts.gov, api.nhtsa.gov and api.fda.gov). Every notice it shows comes from a FICTIONAL fixture shaped
like the real responses, with a stated snapshot time (`2026-12-12T00:00:00Z`). Notice numbers start with `FICT-`
and links in notices use `.example` domains. The page and every result say so, and no live check is ever shown
as successful. The live adapters exist but are **not tested from the build machine**.

Live sources are **unreviewed** until an operator records a review of the real source's license, coverage,
update and retraction processes in `sources.LIVE_REVIEWS`; until then every live result is labelled "unreviewed
source", the source is not publishable and no alert is sent from it. When every live source fails, the result
says that no official interface answered; it never says a source was "queried just now".

## Run it

```bash
python3 -m decisionkit.recallcheck --help
python3 -m decisionkit.recallcheck demo            # no key, no network: sample, retake, correction, sources
python3 -m decisionkit.recallcheck check --category child_product --brand Pebblecart --model PB-310 --lot 2309
python3 -m decisionkit.recallcheck case-a          # linked case A, step 05 (fictional coffee machine)
python3 -m decisionkit.recallcheck batch --sample  # many items at once; nothing saved unless --save
python3 -m decisionkit.recallcheck evaluation      # the numbers the first screen shows
python3 -m decisionkit.recallcheck recognize --sample coffee-machine  # read a demo label image (or --image FILE)
python3 -m decisionkit.recallcheck sample --name missing-number        # the no-sign-in sample
python3 -m decisionkit.recallcheck sources         # each source and its status
python3 -m decisionkit.recallcheck ingest --update U1  # operator: apply fictional notice update U1, U2 or U3 to all subscriptions
python3 -m decisionkit.recallcheck build-fixtures  # regenerate the recorded fixtures and demo images (writes into the repository)
python3 -m decisionkit serve                       # then open http://127.0.0.1:8765/recallcheck/
python3 -m unittest discover -s tests -p 'test_recallcheck_*.py'
sh eval/recallcheck/check.sh                       # evaluation + claim validation; non-zero on an unmet target
```

The offline demo, the tests and the evaluation pin the clock to `2026-12-13T12:00:00Z`. User checks keep the
30-day freshness rule: 30 days after the snapshot (from 2027-01-11) every user check of the fixtures says "Could
not complete", as it should. Demo checks (the no-sign-in sample, the page's sample labels, the sample batch, or a
check sent with `"demo": true` offline) keep working after that date: they are evaluated against the bundled
snapshot as of its own date and labelled "demo snapshot dated 2026-12-12". `demo` is refused in live mode.

## Interface

All endpoints go through the toolkit gateway (identity, purpose, input check, kill switches, idempotency). Results
carry `status`, `evidence` (exact quotes with character ranges, verified), `missing` and `rule_version`.

| method and path | purpose | what |
|---|---|---|
| `POST /recalls/check` | `check_recalls` | input: `category`, `identifiers`, optional `production_range` -> notice candidates, item-by-item match, missing conditions, sources checked and unchecked |
| `POST /recalls/recognize` | `recognize_label` | a demo PNG (`image_base64`) or a `sample` -> recognition boxes, values, per-character confidence, look-alike suggestions; the original image is kept |
| `POST /recalls/sample` | `run_recall_sample` | the no-sign-in sample "Which number is missing from this label?" |
| `POST /recalls/batch` | `check_recalls_batch` | `items` (at most 50 `{ref, category, identifiers}`) or `sample: true` -> one compact result per item (status, notices, conditions, what is missing, warnings); invalid items come back as `input_error`. Nothing is saved unless `save: true` (signed in): then each item becomes a normal `/recalls/check` result plus a saved item and its to-dos in the workspace's shared tables |
| `GET /recalls/evaluation` | `recall_evaluation_summary` | numerators and denominators read from `evidence/recallcheck/*.json`, or "Pending evaluation" when a batch has not run |
| `GET /recalls/sources` | `recall_sources_status` | sources, coverage, snapshot time, freshness, publishable flag, live or offline |
| `POST /recalls/items`, `GET /recalls/items` | `save_recall_item`, `list_recall_items` | signed in: save an item, choose its alerts, list items and their alert history |
| `POST /recalls/items/correct`, `POST /recalls/items/delete` | `correct_recall_item`, `delete_recall_item` | correct a saved item; delete it with its image, alerts and to-dos |
| `POST /recalls/alerts` | `set_recall_alerts` | choose alerts; an empty list unsubscribes |
| `POST /recalls/notices/ingest` | `ingest_recall_notice` | apply a notice (new, update, retraction) to this workspace's items; the operator job (`ingest` CLI) does all workspaces |
| `POST /recalls/remedy` | `track_recall_remedy` | track following the official remedy; never touches another product's to-do; refused for FDA enforcement records (background only) |
| `POST /api/results/<id>/correct` | (shared) | correct a value; a new result replaces the old one, which is marked out of date; the answer lists what changed |

Recognized values must arrive with `"confirmed": true`; otherwise the check refuses to start and asks the user to
fix look-alike characters first.

Skill: `skills/recallcheck/SKILL.md` with scripts that call `decisionkit.sdk.Client()` in-process.

Each completed check records `task_completed` (and `next_use`, with the days since the workspace's first check,
when it is not the first) through core's `ledger.record_metric`, tied to the result id.

## Sources (plan p.13)

| source | role | used for | interface (live mode) | publishable for alerts |
|---|---|---|---|---|
| CPSC Recalls REST service | primary | consumer and children's products | `https://www.saferproducts.gov/RestWebServices/Recall?format=json&ProductModel=...` / `&Manufacturer=...` | yes (checks asserted for the fictional fixture) |
| NHTSA recalls by vehicle | primary | vehicles and child car seats, by make, model and model year | `https://api.nhtsa.gov/recalls/recallsByVehicle?make=..&model=..&modelYear=..` | yes (model level only) |
| openFDA food enforcement | background | food | `https://api.fda.gov/food/enforcement.json?search=...` | no: background search only, never alerts |
| openFDA drug enforcement | background | drugs | `https://api.fda.gov/drug/enforcement.json?search=...` | no |

- A specific vehicle's open recalls are only in NHTSA's official VIN lookup (`https://www.nhtsa.gov/recalls`).
  Recall Check links to it and never claims to have checked a VIN; a model-level notice never makes a vehicle
  "match", and recent campaigns may not list every VIN yet.
- Vehicle results carry a warning that recent campaigns may not list every VIN yet, with the link to NHTSA's lookup.
- Food and drug results tell the user to confirm the recall and what to do on FDA's official recall page (and USDA
  FSIS for meat, poultry and eggs). Enforcement records have no remedy field, so the wording promises none. They
  are not used for public alerts or recall lifecycle tracking: a match gives one to-do, "Recall: confirm on FDA's
  page", and `/recalls/remedy` refuses them.
- Each source is registered with version, snapshot time, freshness limit (30 days), coverage and permitted use.
  A stale, switched-off or failing source makes the result "Could not complete", never "No match".
- Every notice keeps its page address and the query time (`fetched_at`).
- Live mode: set `DK_LIVE_RECALLS=1`. It is disabled by default, not tested from the build machine, and the tests
  that cover it mock every network call. Live sources stay "unreviewed source" until `sources.LIVE_REVIEWS` holds a
  review with license, coverage, updates and retractions all checked. `DK_RECALL_FAIL=cpsc_recalls,...` simulates a failing source.

## Field mapping per category

| category | source | identifiers used | notice fields read |
|---|---|---|---|
| `consumer_product`, `child_product` | CPSC | brand, model, lot, serial, production date | `Products[].Model`, `Manufacturers`, `Description` (lots, serials, dates), `Remedies[0].Name`, `URL`, `LastPublishDate` |
| `vehicle` | NHTSA | make, model, model year (VIN only for the referral) | `Make`, `Model`, `ModelYear`, `NHTSACampaignNumber`, `Summary`, `Remedy` |
| `child_car_seat` | NHTSA | brand, seat name, model number, manufacture date | `Make`, `Model`, `Summary` (model numbers, manufacture dates), `Component`, `Remedy` |
| `food` | openFDA food | brand, product, lot, best-by date, UPC | `recalling_firm`, `product_description`, `code_info`, `recall_number`, `report_date` |
| `drug` | openFDA drug | brand, product, lot | same as food |
| other (cosmetics, devices, tires, boats, pesticides, meat and poultry) | none | - | "Could not complete: not covered", with the official channel where one exists |

Identifiers keep leading zeros, suffixes and the original image. Separators are ignored only when the notice says
so ("with or without the hyphen"). A lot or date rule that cannot be compared reliably (mixed letters in a range,
a shortened range such as "2401-09", a two-digit year, a different number of digits, a month that straddles the
notice's boundary) goes to manual review and the result stays "Possibly related".

## Linked cases

- `decisionkit.recallcheck.cases.case_a_step05(kit, token, handoff, handoff_id=None)` runs case A step 05: a notice for the same
  coffee machine model is found while the lot is unreadable; after a retake the matching official information is
  listed; the user follows the official remedy (a recall to-do) and tracks the merchant return separately.
- Recall to-dos use their own keys (`recallcheck:...`). Finishing a recall remedy never closes a Return By to-do.
- A Return By hand-off may carry only `item_title`, `brand`, `model` and `product_name`. Brand, model and product
  name count as confirmed label values only when the check names the hand-off (`handoff_id`) and the user accepted
  it (core `dossier.accepted_fields`). Otherwise those values, and the order's `item_title`, only pre-fill the
  product form (`data.handoff.prefill`, `confirm_required: true`); the page's `?item_title=` does the same.
- "Recall: model verified" (with "View notice") appears in the handled column after a match.

## One category end to end (plan p.12)

Children's products run end to end: recognition of the demo label, confirmation of look-alike characters, the
check against CPSC fixtures, the four result states, correction and recheck, saving the item, alerts from a notice
update (de-duplicated by notice number and version), retraction, remedy tracking, and deletion with the image,
alerts and to-dos. Vehicles, child seats, food and drugs run through the same check.

## Pricing (design only, plan p.7)

Basic lookups and official remedy links are free in every plan. Nothing is charged in this build:

| tier | for |
|---|---|
| Free | single lookups, the four result states, official links and remedies, the no-sign-in sample |
| Free | batch checks of up to 50 items (`POST /recalls/batch`), nothing saved unless asked |
| Household | saved items and to-dos shared with household members through core's household sharing (payment simulated) |
| Organization (design) | larger batches with exports |

## Limits

- Real-world accuracy is not measured: no real notices or labels could be reached from the build machine.
- Recognition is simulated (text embedded in demo PNGs, per-character confidence included).
- The model is simulated; it only proposes wording, and the rules decide every status.
- Evaluation numbers are in `test-report.md`, generated from `evidence/recallcheck/`; the page's first screen reads
  the same files through `GET /recalls/evaluation`.
- Fixture brands, firms and products are invented (the smoked-fish record is "Glimmerfin Smokehouse (fictional)");
  every product name and description in the fixtures carries "(fictional product)".
