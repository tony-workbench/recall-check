"""Linked-case steps the integrator can call (plan p.8).

case_a_step05: Case A, step 05 (fictional coffee machine). Recall Check finds a notice for the same model while the
lot is unreadable; after a retake the matching official information is listed; the user follows the official
remedy and tracks the merchant return separately. Every step lets the user pause, add evidence or leave.
"""
from __future__ import annotations


def _confirmed(rec: dict) -> dict:
    """What the user confirms on the recognition screen: every readable value, unchanged."""
    return {k: {"value": f["value"], "source": "recognized", "confirmed": True, "image_ref": rec["data"]["image_ref"]}
            for k, f in rec["data"]["fields"].items() if f["value"]}


def case_a_step05(kit, token: str, handoff: dict | None = None, follow_remedy: bool = True, handoff_id: str | None = None) -> dict:
    """Run step 05. `handoff` holds the fields a Return By -> Recall Check hand-off carried (core/dossier.py allows
    item_title, brand, model, product_name). Brand, model and product name count as confirmed label values only when
    `handoff_id` names a hand-off the user accepted; otherwise they, and the item title, only pre-fill the form.
    Returns the steps, fields passed and decisions."""
    handoff = {k: v for k, v in (handoff or {}).items() if k in ("item_title", "brand", "model", "product_name")}
    steps = []
    rec1 = kit.call(token, "POST", "/recalls/recognize", {"sample": "coffee-machine"}, purpose="recognize_label")
    steps.append({"step": "recognize", "result_id": rec1["result_id"], "status": rec1["status"],
                  "unreadable": [m["field"] for m in rec1["missing"]], "user_options": ["confirm values", "retake", "pause", "leave"]})
    check = {"category": "consumer_product", "identifiers": _confirmed(rec1), "handoff": handoff}
    if handoff_id:
        check["handoff_id"] = handoff_id
    first = kit.call(token, "POST", "/recalls/check", check, purpose="check_recalls")
    steps.append({"step": "check", "result_id": first["result_id"], "status": first["status"], "status_text": first["data"]["status_text"],
                  "notice_candidates": [c["notice_number"] for c in first["data"]["candidates"]],
                  "missing": [m["field"] for m in first["missing"] if m["blocking"]],
                  "user_options": ["retake the lot code", "add evidence", "pause", "leave"]})
    rec2 = kit.call(token, "POST", "/recalls/recognize", {"sample": "coffee-machine-retake"}, purpose="recognize_label")
    lot = rec2["data"]["fields"]["lot"]
    steps.append({"step": "retake", "result_id": rec2["result_id"], "lot": lot["value"],
                  "low_confidence_chars": lot["low_confidence_chars"], "user_confirmed": True})
    corrected = kit.correct(token, first["result_id"], {"identifiers.lot": {"value": lot["value"], "source": "recognized", "confirmed": True,
                                                                           "image_ref": rec2["data"]["image_ref"]}}, reason="retake of the lot code")
    final = corrected["result"]
    match = next((c for c in final["data"]["candidates"] if c["verdict"] == "matches"), None)
    official = None
    if match:
        official = {"notice_number": match["notice_number"], "title": match["title"], "official_link": match["official_link"],
                    "notice_url": match["notice_url"], "remedy_quote": match["remedy_quote"], "fictional_notice": match["fictional_notice"],
                    "conditions": [{k: r[k] for k in ("field_name", "notice_condition", "label_value", "state")} for r in match["conditions"]]}
    steps.append({"step": "recheck", "result_id": final["result_id"], "replaced": corrected["replaced"], "status": final["status"],
                  "status_text": final["data"]["status_text"], "changes": corrected["changes"][:10], "official_information": official})
    remedy = None
    session = kit.session(token)
    if follow_remedy and match and session["signed_in"]:
        remedy = kit.call(token, "POST", "/recalls/remedy", {"notice_number": match["notice_number"], "item_key": final["data"]["item_key"],
                                                             "state": "following"}, purpose="track_recall_remedy")
    return {
        "case": "A", "step": "05", "product": "recallcheck", "fields_passed": handoff,
        "handoff": first["data"].get("handoff"),
        "steps": steps, "final_status": final["status"], "official_information": official, "remedy_todo": remedy,
        "user_decision": "Follow the official remedy; track the merchant return separately in Return By",
        "independent_of_return": True, "can_pause": True, "can_add_evidence": True, "can_leave": True,
        "snapshot_notice": final["data"]["snapshot_notice"],
    }
