# Recall Check: data dictionary

## Check request (`POST /recalls/check`)

| field | type | meaning |
|---|---|---|
| `category` | string | `consumer_product`, `child_product`, `vehicle`, `child_car_seat`, `food`, `drug`; anything else is "not covered" |
| `identifiers` | object | label values; each is a string, or `{value, source, confirmed, image_ref, low_confidence_chars}` |
| `identifiers.*.source` | string | `typed`, `recognized` or `handoff`; a `recognized` value needs `confirmed: true` |
| `production_range` | object | optional `{from, to}`; becomes `production_date` `from..to` |
| `handoff` | object | optional values from a confirmed Return By hand-off: `brand`, `model`, `product_name` only |
| `label_text` | string | optional raw label text (at most 500 characters); used only as model input, never trusted |

Identifier names: `brand`, `product_name`, `model`, `serial`, `lot`, `production_date`, `best_by`, `upc`, `make`,
`model_year`, `vin`. Values longer than 80 characters are refused.

## Check result `data`

| field | meaning |
|---|---|
| `status_text` | the status in words: "Matches the notice", "Possibly related, more needed", "No match this time", "Could not complete" |
| `summary` | one paragraph in plain words; never contains "safe", "never recalled" or "no recall exists" |
| `candidates[]` | notice candidates, best first (at most 6) |
| `candidates[].notice_number`, `.title`, `.version`, `.published`, `.notice_url` | the notice as the source lists it (fictional offline) |
| `candidates[].verdict` | `matches`, `possible` or `differs`; `verdict_text` in words |
| `candidates[].conditions[]` | one row per notice condition: `field_name`, `notice_condition`, `quote` (exact notice text), `source_field`, `text_range`, `label_value`, `state` (`met`, `missing`, `differs`, `near`, `manual_review`, `not_given`), `note`, `required` |
| `candidates[].remedy_quote` | the remedy, quoted from the original notice |
| `candidates[].official_link` | the official portal for this kind of notice |
| `candidates[].model_level_only`, `.vin_lookup` | vehicle notices: model level only; link to NHTSA's VIN lookup |
| `candidates[].background_only`, `.lifecycle_tracking`, `.background_note` | food and drug: enforcement record (background only, no remedy field, not tracked as a recall lifecycle); confirm on FDA's official page |
| `candidates[].manual_review` | a condition could not be compared reliably |
| `sources_checked[]` | `source`, `title`, `mode` (`offline_fixture` or `live`), `snapshot_at`, `last_update`, `coverage`, `query` (the exact request URLs), `records_returned`, `role`, `publishable`, `fetched_at`, `review` (`fixture demo assertions`, `reviewed` or `unreviewed source`), `unreviewed`, `as_of_snapshot` (a demo check of a snapshot past its freshness window) |
| `source_warnings[]` | `{source, text, link?}`: NHTSA's "recent campaigns may not list every VIN" warning on vehicle results; the "unreviewed source" warning in live mode |
| `demo_snapshot` | demo checks only: `{dated: "2026-12-12", label: "demo snapshot dated 2026-12-12", freshness_rule}` |
| `handoff` | when a hand-off was named or carried: `{handoff_id, accepted, used_as_confirmed[], prefill{field: {value, confirm_required, why, from?}}, note?}` |
| `unreviewed_sources[]` | live mode: sources whose review is not recorded |
| `sources_unchecked[]` | `source`, `reason`, `snapshot_at`: sources that were stale, off or failed |
| `referrals[]` | official channels for the category |
| `snapshot_notice` | the offline snapshot statement, the demo-snapshot statement, or the live-check statement (when no live source answered it says so and never says "queried") |
| `live_check_shown_as_successful` | always `false` offline |
| `retry` | `{allowed, how}`; allowed when the status is "Could not complete" |
| `label` | each value with `raw`, `source`, `confirmed`, `image_ref`, `low_confidence_chars` |
| `item_key` | a stable key for to-dos about this item (brand and model digest) |
| `model_check` | whether the simulated model's wording was accepted; `discarded`, `phrases` and `copied_label_text` when its summary was thrown away; the injected errors it carried |

`missing[]` holds `{field, reason, ask, blocking}`: what is needed and how to get it (for example "Retake the photo
of the lot code area, or type the lot code"), unchecked sources (`source:<name>`), the VIN referral (`vin_status`)
and the non-blocking invitation to sign in and save (`save`).

## Recognition result `data` (`POST /recalls/recognize`)

| field | meaning |
|---|---|
| `image_ref` | the stored original image (private blob) |
| `fields.<name>` | `value`, `label`, `status` (`read`, `unreadable`), `chars[]` (`c`, `conf`, `low`, `alternative`), `low_confidence_chars` (0-based positions below 0.80), `suggestion` (look-alike fix such as `KX-200` for `KX-2OO`), `box` (`x`, `y`, `w`, `h` on a 320 x 170 image) |
| `recognized_text` | the recognized lines "Label: value"; evidence ranges point into it |
| `model_proposal`, `model_check` | the simulated model's field proposal and any disagreement with the recognizer |
| `confirm_required` | always `true`: the user confirms or fixes values before the check |

## Saved item record (`records`, kind `item`)

`category`, `identifiers`, `meta`, `nickname`, `alerts` (any of `new_notice`, `notice_update`, `retraction`),
`image_refs`, `from_result`, `history[]` (`at`, `before`, `after`, `reason`).

## Alert record (`records`, kind `alert`)

`item_id`, `notice_number`, `version`, `action` (`new`, `update`, `retraction`), `verdict`, `source`, `title`, `at`,
`fictional`. Dedup key: `<item_id>|<notice_number>|<version>|<action>`.

## To-do keys

| key | when | column |
|---|---|---|
| `recallcheck:verified:<notice>:<item_key>` | a match: "Recall: model verified", action "View notice" | handled |
| `recallcheck:remedy:<notice>:<item_key>` | a match, or remedy tracking: "Recall: follow the official remedy" | today; handled when done |
| `recallcheck:more:<notice>:<item_key>` | possibly related: "Recall: more needed" | today; handled once a later check matches |
| `recallcheck:alert:<notice>:<item_id>` | an alert from a notice update or retraction | today |

## Fixtures

`decisionkit/recallcheck/fixtures/*.json`: `{"_fixture": {fictional, live: false, source, shape_of, snapshot_at,
version, records, label}, "response": <the body the real interface returns>}`. Generated by
`python3 -m decisionkit.recallcheck.build_fixtures` from `fixture_specs.py`. Demo images: `fixtures/images/*.png`,
copied to `site/recallcheck/samples/`.

## Batch result (`POST /recalls/batch`)

| field | meaning |
|---|---|
| `items[]` | per item: `ref`, `category`, `status` (one of the four states, or `input_error` with `error`), `status_text`, `summary`, `matched_notice_numbers`, compact `candidates` with `conditions`, blocking `missing`, `sources_unchecked`, `source_warnings`, `snapshot_notice`, `saved`, `result_id`, `item_id` |
| `count`, `counts` | items and the count per status |
| `saved`, `alerts` | whether the items were saved (signed in, `save: true`) and the alerts chosen for them |
| `demo` | the sample batch or a demo request: checked against the demo snapshot |

## Evaluation summary (`GET /recalls/evaluation`)

`batches.{eval-200, two-way, injections}`: `state` (`measured` or `Pending evaluation`), `denominator`, `lines[]`
of `{label, numerator, denominator}`, `targets_met`, `rule_version`, `dataset_version`, `sample_source`, `file`.
Every number is read from `evidence/recallcheck/*.json`; `simulated: true`.
