---
name: recall-check
description: Match a product label (model, serial, lot, production date) against official recall notices and say, condition by condition, whether it matches, possibly matches, does not match this time, or could not be completed. Use when someone asks whether an item, a vehicle, a child car seat, a food or a medicine is under a recall. Offline it uses FICTIONAL fixture notices with a stated snapshot time; it never says an item is safe or never recalled.
---

# Recall Check

Recall Check compares the identifiers on a label with the conditions of official recall
notices (CPSC for consumer and child products, NHTSA for vehicles and child car seats,
openFDA enforcement reports for food and drugs as background only). Every answer is one of
four states:

| status | text | what it means |
|---|---|---|
| `matches` | Matches the notice | every condition of a notice is met by a confirmed label value |
| `possible` | Possibly related, more needed | a near model, a missing lot or date, a model-level vehicle notice, or a lot rule that needs manual review |
| `no_match` | No match this time | the sources listed were checked and no notice condition set was met; this is not a statement about the item's history |
| `incomplete` | Could not complete | at least one needed source was stale, switched off or failed; it is never shown as "no match" |

## Rules you must keep when you relay a result

- Never write that an item is "safe", "never recalled", "not recalled" or that "no recall exists".
  The service blocks such text from its own rules and pauses itself (`false_safety_claim`); a model-proposed
  summary that says so is discarded and replaced by the template summary.
- For a vehicle, a model-level notice does not prove that a specific vehicle is involved.
  Send the person to NHTSA's official VIN lookup (https://www.nhtsa.gov/recalls). This skill does not check VINs.
  Relay `data.source_warnings`: recent campaigns may not list every VIN yet.
- For food and drugs, openFDA enforcement records are background only and have no remedy field: tell the person
  to confirm the recall and what to do on FDA's official recall page (`candidates[].background_note`). Do not
  offer remedy tracking for them; the service refuses it.
- Quote the remedy from the notice (`candidates[].remedy_quote`); do not paraphrase it.
- Say which sources were checked and their snapshot time (`data.sources_checked`), and list
  `data.sources_unchecked` when the status is `incomplete`.
- Recognized values must be confirmed by the person before a check (look-alike characters
  O/0, I/1, S/5, B/8 are flagged as low confidence).
- Offline, every notice is FICTIONAL (numbers start with `FICT-`); say so. Demo checks say "demo snapshot
  dated 2026-12-12".
- In live mode, a source labelled "unreviewed source" (`sources_checked[].review`) has not had its terms
  reviewed; say so, and do not promise alerts from it.
- Hand-off values (brand, model, product name) count as confirmed only from a hand-off the person accepted;
  `data.handoff.prefill` values are suggestions the person must confirm against the label.

## Scripts

All scripts run the toolkit in-process (`decisionkit.sdk.Client()`) and print a JSON envelope
(`status`, `data`, `evidence`, `missing`, `rule_version`).

```bash
python3 skills/recallcheck/scripts/check_label.py --category child_product --brand Pebblecart --model PB-310 --lot 2309
python3 skills/recallcheck/scripts/check_label.py --category vehicle --make FICTORA --model VELA --model-year 2024
python3 skills/recallcheck/scripts/recognize.py --sample look-alike      # recognition boxes + low-confidence characters
python3 skills/recallcheck/scripts/sample.py                             # "Which number is missing from this label?"
python3 skills/recallcheck/scripts/sources_status.py                     # sources, snapshot times, freshness
python3 skills/recallcheck/scripts/check_batch.py --sample               # many items at once, nothing saved
python3 skills/recallcheck/scripts/check_batch.py --file items.json      # [{"ref": .., "category": .., "identifiers": {..}}, ...]
```

`check_label.py --json '{"category": ..., "identifiers": {...}}'` accepts the full request body.
Exit code 0 means the call ran; read `status` for the outcome.
