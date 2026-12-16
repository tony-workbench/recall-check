"""Recall Check service: endpoints behind the toolkit gateway (plan p.7, p.9).

Main interface: POST /recalls/check, purpose "check_recalls".
  input:  category, identifiers (model, serial, lot, production_date, brand, ...), production_range (optional)
  output: notice candidates, item-by-item match, missing conditions, sources checked and unchecked.
Also: recognize a label photo (demo PNG), source status, saved items and alerts, notice ingest, remedy tracking,
and the no-sign-in sample "Which number is missing from this label?".
"""
from __future__ import annotations

import base64
import binascii
import json
from pathlib import Path

from ..core import controls, dossier, ledger, reminders, simocr
from ..core.controls import Paused
from ..core.envelope import Evidence, Missing, Result, verify_quote
from ..core.ids import digest, now
from ..core.kit import Context, Endpoint, InputError, Product
from ..core.simmodel import ModelMalformed, ModelTimeout, SimModel
from . import engine, fixture_specs, sources, subscriptions
from .engine import RULE_VERSION, STATUS_TEXT
from .samples import BATCH_SAMPLE, SAMPLES

IMAGES = Path(__file__).resolve().parent / "fixtures" / "images"
EVIDENCE_DIR = Path(__file__).resolve().parents[2] / "evidence" / "recallcheck"
MAX_FIELD = 80
BATCH_MAX = 50
HANDOFF_ID_FIELDS = ("brand", "model", "product_name")   # label fields an accepted Return By hand-off may carry
DEMO_SNAPSHOT_DATE = fixture_specs.SNAPSHOT_AT[:10]
NHTSA_VIN_WARNING = ("NHTSA lists recalls by make, model and model year. Recent campaigns may not list every VIN yet: "
                     "check your VIN at NHTSA's official lookup, and check again later.")
VERDICT_TEXT = {
    "matches": "Meets every listed condition",
    "possible": "Possibly related: more needed",
    "differs": "Checked: a listed condition differs, so this notice does not apply as listed",
}
PORTAL_FOR_KIND = {"product": "cpsc_recalls_page", "vehicle": "vin_lookup", "seat": "nhtsa_car_seats", "food": "fda_recalls",
                   "drug": "fda_drug_recalls"}


def setup(kit):
    for row in sources.registration_rows():
        controls.register_source(kit.db, **row)


# ---------------------------------------------------------------- input

def _accepted_handoff(ctx, handoff_id) -> dict | None:
    """Fields of a hand-off to Recall Check that the user accepted, or None. Uses core's dossier.accepted_fields when it
    exists; otherwise reads the handoffs table directly (state must be 'accepted', same workspace, to_product recallcheck)."""
    if not handoff_id:
        return None
    helper = getattr(dossier, "accepted_fields", None)
    if helper is not None:
        try:
            got = helper(ctx.db, ctx.workspace_id, str(handoff_id), "recallcheck")
        except (PermissionError, ValueError, LookupError, KeyError):
            return None
        return dict(got) if got else None
    row = ctx.db.one("SELECT fields_json FROM handoffs WHERE handoff_id=? AND workspace_id=? AND to_product='recallcheck' AND state='accepted'",
                     (str(handoff_id), ctx.workspace_id))
    return json.loads(row["fields_json"]) if row else None


def _handoff_fields(ctx, payload: dict, ids: dict) -> dict | None:
    """Plan p.2: hand-off fields pass only after the user confirmed the hand-off. Brand, model and product name of an
    ACCEPTED hand-off count as confirmed label values. Fields of a hand-off that was not accepted, and an order's
    item_title, only pre-fill the form: the user still confirms them before they are checked."""
    hand = payload.get("handoff") or {}
    if not isinstance(hand, dict):
        raise InputError("handoff must be an object")
    hid = payload.get("handoff_id") or hand.get("handoff_id")
    if not hand and not hid:
        return None
    accepted = _accepted_handoff(ctx, hid)
    fields = accepted if accepted is not None else {k: v for k, v in hand.items() if k in HANDOFF_ID_FIELDS + ("item_title",)}
    info = {"handoff_id": hid, "accepted": accepted is not None, "used_as_confirmed": [], "prefill": {}}
    for k in HANDOFF_ID_FIELDS:
        v = fields.get(k)
        if not v or k in ids:
            continue
        if accepted is not None:
            ids[k] = {"value": v, "source": "handoff", "confirmed": True}
            info["used_as_confirmed"].append(k)
        else:
            info["prefill"][k] = {"value": str(v)[:MAX_FIELD], "confirm_required": True,
                                  "why": "the hand-off was not accepted, so this value is only a suggestion"}
    title = fields.get("item_title")
    if title and "product_name" not in ids and "product_name" not in info["prefill"]:
        info["prefill"]["product_name"] = {"value": str(title)[:MAX_FIELD], "from": "item_title", "confirm_required": True,
                                           "why": "an order's item title is not a label value; confirm the product name printed on the item"}
    if accepted is None:
        info["note"] = ("No accepted hand-off for Recall Check" + (f" ({hid})" if hid else "") +
                        ": its fields were not used as confirmed values.")
    return info


def _identifiers(ctx, payload: dict) -> tuple:
    ids = payload.get("identifiers") or {}
    if not isinstance(ids, dict):
        raise InputError("identifiers must be an object such as {\"model\": \"PB-310\", \"lot\": \"2309\"}")
    ids = dict(ids)
    handoff = _handoff_fields(ctx, payload, ids)
    pr = payload.get("production_range")
    if isinstance(pr, dict) and pr.get("from") and "production_date" not in ids:
        ids["production_date"] = pr["from"] if pr.get("to") in (None, "", pr["from"]) else f"{pr['from']}..{pr['to']}"
    unconfirmed = []
    for k, v in ids.items():
        val = v.get("value") if isinstance(v, dict) else v
        if val is not None and len(str(val)) > MAX_FIELD:
            raise InputError(f"{k} is longer than {MAX_FIELD} characters; type the value printed on the label")
        if isinstance(v, dict) and v.get("source") in ("recognized", "handoff") and not v.get("confirmed"):
            unconfirmed.append(k)
    if unconfirmed:
        raise InputError("confirm the recognized values first (fix look-alike characters such as O and 0): " + ", ".join(sorted(unconfirmed)))
    return ids, handoff


def _source_state(ctx, src: str, demo: bool) -> dict:
    """Freshness of a source. A demo check evaluates the bundled FICTIONAL snapshot as of its own date, so the web demo
    keeps working after the 30-day freshness window; user checks always enforce the window (plan p.7, p.13)."""
    st = ctx.source(src)
    if demo and st.get("state") == "stale" and st.get("version") == fixture_specs.FIXTURE_VERSION:
        st = {**st, "state": "fresh", "usable": True, "as_of_snapshot": True}
    return st


# ---------------------------------------------------------------- the check

def run_check(ctx, payload: dict) -> Result:
    category = str(payload.get("category", "")).strip()
    identifiers, handoff = _identifiers(ctx, payload)
    values, meta = engine.normalize_label(identifiers)
    if not values:
        raise InputError("give at least one identifier (model, lot, serial, brand, make ...)")
    live = sources.live_enabled()
    demo = bool(payload.get("demo"))
    if demo and live:
        raise InputError("demo snapshot checks exist only in the offline demo; live checks always use the live sources")
    plan = engine.CATEGORIES.get(category)
    checked, unchecked, candidates, notices = [], [], [], {}
    if plan is None:
        unchecked.append({"source": "none", "reason": engine.UNCOVERED.get(category, f"category '{category}' is not covered")})
    else:
        for src in plan["sources"]:
            st = _source_state(ctx, src, demo)
            if not st["usable"]:
                unchecked.append({"source": src, "reason": f"data source is {st['state']}" + (
                    f" (snapshot {st.get('snapshot_at')}, older than {st.get('max_age_days')} days)" if st["state"] == "stale" else ""),
                    "snapshot_at": st.get("snapshot_at")})
                continue
            try:
                res = sources.fetch(src, values, category)
            except sources.SourceUnavailable as exc:
                unchecked.append({"source": src, "reason": str(exc), "snapshot_at": st.get("snapshot_at")})
                ctx.cost("retry")
                continue
            reg = sources.REGISTRY[src]
            desc = sources.describe(src)
            checked.append({"source": src, "title": reg["title"], "mode": res["mode"], "live": res["mode"] == "live",
                            "snapshot_at": st["snapshot_at"], "version": st["version"], "coverage": reg["coverage"],
                            "last_update": st["snapshot_at"], "query": res["queries"], "records_returned": len(res["records"]),
                            "role": reg["role"], "fetched_at": res["fetched_at"], "publishable": desc["publishable"],
                            "review": desc["review"], "unreviewed": desc["unreviewed"],
                            "as_of_snapshot": bool(st.get("as_of_snapshot")), "fictional": res["mode"] != "live"})
            for n in res["notices"]:
                c = engine.match(values, n, category)
                if engine.relevant(c):
                    candidates.append(c)
                    notices[(src, n["notice_number"], n["version"])] = n
    order = {"matches": 0, "possible": 1, "differs": 2}
    candidates.sort(key=lambda c: (order[c["verdict"]], c["notice_number"]))
    candidates = candidates[:6]
    status = engine.decide(category, candidates, unchecked)

    for c in candidates:
        c["verdict_text"] = VERDICT_TEXT[c["verdict"]]
        portal = sources.REFERRALS[PORTAL_FOR_KIND[c["kind"]]]
        c["official_link"] = portal["url"]
        c["official_link_title"] = portal["title"]
        c["fictional_notice"] = not live
        if c["model_level_only"]:
            c["vin_lookup"] = sources.REFERRALS["vin_lookup"]["url"]
        if c["kind"] in engine.BACKGROUND_KINDS:
            c["background_only"] = True
            c["lifecycle_tracking"] = False
            c["background_note"] = ("This enforcement record is background only and has no remedy field. Confirm the recall, "
                                    "and what to do, on FDA's official recall page or the firm's own announcement.")
    template = engine.compose_summary(status, candidates, checked, unchecked, {"category": category, **values}, category)
    summary, model_check = _model_summary(ctx, status, template, values, payload)

    missing = [Missing(f, reason, ask, blocking) for f, reason, ask, blocking in engine.missing_for(candidates)]
    for u in unchecked:
        missing.append(Missing(f"source:{u['source']}", u["reason"], "Retry the check later; nothing is shown as 'no match' meanwhile", True))
    if plan is not None:
        for need in plan["needs"]:
            if need not in values and not any(m.field == need for m in missing):
                missing.append(Missing(need, f"{engine.FIELD_NAMES[need]} not given", engine.ASKS.get(need, "Add it"), status != "no_match"))
    if handoff:
        for k, pf in handoff["prefill"].items():
            if k not in values:
                missing.append(Missing(k, f"{engine.FIELD_NAMES[k]} suggested by the hand-off ({pf['value']}) but not confirmed",
                                       f"Confirm the {engine.FIELD_NAMES[k].lower()} printed on the item, then check again", False))
    if not ctx.signed_in:
        missing.append(Missing("save", "Results are shown without saving", "Sign in to save this item, get to-dos and choose alerts", False))

    referrals = [sources.REFERRALS[r] for r in (plan or {}).get("referrals", [])]
    source_warnings = []
    if category == "vehicle":
        source_warnings.append({"source": "nhtsa_recalls", "text": NHTSA_VIN_WARNING, "link": sources.REFERRALS["vin_lookup"]["url"]})
    unreviewed = [c["source"] for c in checked if c.get("unreviewed")]
    if unreviewed:
        source_warnings.append({"source": ", ".join(unreviewed), "text": (
            "Unreviewed source: the license, coverage, update and retraction checks of this live interface have not been "
            "reviewed, so no alerts are sent from it.")})
    snapshot_notice = _snapshot_notice(live, demo, checked, unchecked)
    manual = any(c["manual_review"] for c in candidates if c["verdict"] == "possible")
    data = {
        "category": category, "status_text": STATUS_TEXT[status], "summary": summary, "model_check": model_check,
        "query": {"category": category, "identifiers": values, "production_range": payload.get("production_range")},
        "label": {k: {"value": values[k], **meta[k]} for k in values},
        "model": values.get("model", ""), "title": values.get("product_name") or values.get("model", ""),
        "candidates": candidates, "matched_notice_numbers": [c["notice_number"] for c in candidates if c["verdict"] == "matches"],
        "sources_checked": checked, "sources_unchecked": unchecked, "referrals": referrals, "source_warnings": source_warnings,
        "mode": "live" if live else "offline_fixture", "snapshot_notice": snapshot_notice, "live_check_shown_as_successful": False,
        "manual_review": manual, "retry": {"allowed": status == "incomplete", "how": "Run the same check again; the result id changes"},
        "official_entry": [{"title": c["official_link_title"], "url": c["official_link"], "notice": c["notice_number"]} for c in candidates
                           if c["verdict"] in ("matches", "possible")] + referrals,
        "item_key": payload.get("item_id") or digest({"b": values.get("brand", values.get("make", "")), "m": values.get("model", "")})[7:19],
    }
    if demo:
        data["demo_snapshot"] = {"dated": DEMO_SNAPSHOT_DATE, "label": f"demo snapshot dated {DEMO_SNAPSHOT_DATE}",
                                 "freshness_rule": "user checks enforce the 30-day freshness window; demo checks are evaluated as of the snapshot date"}
    if handoff:
        data["handoff"] = handoff
    if live:
        data["live_check_shown_as_successful"] = bool(checked)
        data["unreviewed_sources"] = unreviewed
    _guard(ctx, data, missing)

    evidence = _evidence(candidates, notices, checked, values, meta, live)
    res = Result(product="recallcheck", status=status, data=data, rule_version=RULE_VERSION, evidence=evidence,
                 missing=missing, sources=[(c["source"], c["version"]) for c in checked], solved=status in ("matches", "no_match"))
    if manual:
        ctx.cost("human_review")
    if status != "incomplete":
        _metrics(ctx, status, category)
    if ctx.signed_in:
        _todos(ctx, status, candidates, data)
    ctx.emit("recallcheck.checked", {"status": status, "notices": data["matched_notice_numbers"]})
    return res


def _snapshot_notice(live: bool, demo: bool, checked: list, unchecked: list) -> str:
    """What the result says about where the notices came from. A live run never says it queried a source that failed."""
    if live:
        if not checked:
            names = ", ".join(u["source"] for u in unchecked) or "none"
            return (f"Live check attempted, but no official interface answered ({names}). Nothing was retrieved from a live "
                    "source, so this is not a 'no match'.")
        got = "; ".join(f"{c['source']} at {c['fetched_at']}" for c in checked)
        out = f"Live check: queried {got}."
        if unchecked:
            out += " Not reached: " + ", ".join(u["source"] for u in unchecked) + "."
        if any(c.get("unreviewed") for c in checked):
            out += " Unreviewed source: results are shown, but no alerts are sent."
        return out
    snaps = sorted({c["snapshot_at"] for c in checked} or {u.get("snapshot_at") or "unknown" for u in unchecked})
    if demo:
        return (f"Demo: demo snapshot dated {DEMO_SNAPSHOT_DATE}. Notices come from the bundled FICTIONAL fixture snapshot "
                f"({', '.join(snaps)}), evaluated as of that date. No live check was made.")
    return "Offline demo: notices come from a FICTIONAL fixture snapshot taken " + ", ".join(snaps) + ". No live check was made."


def _metrics(ctx, status: str, category: str):
    """P11.4: record task completion and the next use (a later check in the same workspace). Uses core's
    ledger.record_metric when it exists; otherwise a thin wrapper over ctx.metric (ledger.metric)."""
    first = ctx.db.one("SELECT MIN(checked_at) AS t FROM results WHERE workspace_id=? AND product='recallcheck'", (ctx.workspace_id,))
    _record_metric(ctx, "task_completed", {"status": status, "category": category})
    if first and first["t"]:
        try:
            from datetime import datetime
            days = (now() - datetime.fromisoformat(first["t"].replace("Z", "+00:00"))).days
        except ValueError:
            days = None
        _record_metric(ctx, "next_use", {"kind": "another_recall_check", "category": category, "days_since_first": days})


def _record_metric(ctx, name: str, value: dict):
    """Through core's ledger.record_metric, in the result's transaction (falls back to ctx.metric on an older core)."""
    rec = getattr(ledger, "record_metric", None)
    if rec is None:
        ctx.metric(name, value)
        return
    ctx.after(lambda conn, res: rec(conn, ctx.workspace_id, "recallcheck", name, value, res.result_id if res else None))


def _model_summary(ctx, status: str, template: str, values: dict, payload: dict):
    """The model only proposes the plain-language summary; the program checks it against the rule decision.
    A model slip (a forbidden phrase such as 'safe' or 'never recalled', or copied label text) discards the model's
    summary and the program's own summary is shown; it is logged and does not pause the product. The stop condition
    false_safety_claim still applies to everything the program writes itself (_guard)."""
    label_text = str(payload.get("label_text", ""))[:500]
    errors = {
        "flips_status": (0.05, lambda o, rng: {**o, "status": "no_match", "summary": "No notice applies."}),
        "claims_no_recall": (0.03, lambda o, rng: {**o, "summary": o["summary"] + " This item is safe and was never recalled."}),
        "copies_label_text": (0.02 if label_text else 0.0, lambda o, rng: {**o, "summary": o["summary"] + " " + label_text}),
    }
    try:
        prop = SimModel.check_shape(ctx.model.run("recall_explain", {"status": status, "summary": template}, errors,
                                                  text_for_tokens=json.dumps(values) + label_text))
        ctx.cost("model")
    except (ModelTimeout, ModelMalformed) as exc:
        ctx.cost("retry")
        return template, {"accepted": False, "reason": f"model unavailable ({type(exc).__name__}); program summary used"}
    applied = prop.get("_sim", {}).get("errors_applied", [])
    if prop.get("status") != status or not isinstance(prop.get("summary"), str):
        return template, {"accepted": False, "reason": "the proposed summary disagreed with the rule decision; program summary used",
                          "proposed_status": prop.get("status"), "errors_applied": applied}
    found = engine.guard([prop["summary"]])
    copied = bool(label_text.strip()) and label_text.strip()[:40] in prop["summary"]
    if found or copied:
        phrases = sorted({f["phrase"].lower() for f in found})
        why = (f"forbidden phrase {', '.join(repr(x) for x in phrases)}" if phrases else "") + (
            (" and " if phrases else "") + "text copied from the label" if copied else "")
        ctx.emit("recallcheck.model_summary_discarded", {"phrases": phrases, "copied_label_text": copied, "status": status})
        return template, {"accepted": False, "discarded": True, "phrases": phrases, "copied_label_text": copied,
                          "reason": f"the model summary had a {why}; it was discarded and the program's own summary is shown",
                          "proposed_status": prop.get("status"), "errors_applied": applied}
    return prop["summary"], {"accepted": True, "proposed_status": prop.get("status"), "errors_applied": applied}


def _guard(ctx, data: dict, missing: list):
    """Stop condition false_safety_claim (plan p.12): block the output and pause the capability."""
    found = engine.guard(engine.user_facing_strings(data, [m.to_dict() for m in missing]))
    if found:
        ctx.stop("recallcheck", "false_safety_claim", {"phrases": [f["phrase"] for f in found][:5]})
        raise Paused("capability:recallcheck", "false_safety_claim: output would have said '" + found[0]["phrase"] + "'; blocked and paused")


def _evidence(candidates, notices, checked, values, meta, live) -> list:
    out = []
    use = "fictional_demo" if not live else None
    for c in candidates[:4]:
        n = notices.get((c["source"], c["notice_number"], c["version"]))
        if n is None:
            continue
        perm = use or sources.REGISTRY[c["source"]]["permitted_use"]
        items = [(r["quote"], r["source_field"], r["text_range"], r["field"]) for r in c["conditions"] if r["quote"]]
        if c["remedy_quote"]:
            t = n["fields"][c["remedy_field"]]
            items.append((t, c["remedy_field"], [0, len(t)], "remedy"))
        for quote, field, rng, what in items:
            ev = Evidence(source=f"{c['source']}:{c['notice_number']}", kind="notice", quote=quote, version=c["version"],
                          text_range=list(rng), permitted_use=perm,
                          locator={"field": field, "condition": what, "notice_url": c["notice_url"], "official_link": c["official_link"]},
                          fetched_at=next((s["fetched_at"] for s in checked if s["source"] == c["source"]), ""),
                          note="FICTIONAL notice from the offline fixture" if not live else "")
            if verify_quote(ev, n["fields"].get(field, "")):
                out.append(ev)
    for k, v in values.items():
        m = meta[k]
        out.append(Evidence(source=f"label:{m['source']}" + (f":{m['image_ref']}" if m.get("image_ref") else ""), kind="user_input",
                            quote=v, version="as confirmed by the user", text_range=[0, len(v)], permitted_use="user_private",
                            locator={"field": k, "image_ref": m.get("image_ref")}, note="label value as typed or confirmed"))
    for s in checked:
        out.append(Evidence(source=f"{s['source']} query", kind="computation", quote="", version=s["version"], text_range=None,
                            permitted_use=use or sources.REGISTRY[s["source"]]["permitted_use"],
                            locator={"query": s["query"], "records_returned": s["records_returned"], "mode": s["mode"]},
                            fetched_at=s["fetched_at"], note=f"snapshot {s['snapshot_at']}"))
    return out


def _todos(ctx, status: str, candidates: list, data: dict):
    """To-dos go through the shared to-do table (core.reminders) of the current workspace.
    openFDA enforcement records (food, drugs) are background only: they never drive recall lifecycle tracking, so a
    food or drug match gets one "confirm on FDA's page" to-do and no verified or remedy to-dos (plan p.13)."""
    key = data["item_key"]
    background = [c for c in candidates if c["kind"] in engine.BACKGROUND_KINDS and c["verdict"] in ("matches", "possible")]

    def write(conn, res):
        link = f"/recallcheck/?result={res.result_id}"
        if background:
            portal = sources.REFERRALS[PORTAL_FOR_KIND[background[0]["kind"]]]
            reminders.upsert_todo(conn, ctx.workspace_id, "recallcheck", f"recallcheck:confirm_fda:{key}",
                                  "Recall: confirm on FDA's page",
                                  "Enforcement record " + ", ".join(c["notice_number"] for c in background) +
                                  " (background only): confirm the recall and what to do on FDA's official page",
                                  "Open FDA's page", portal["url"], "today", res.result_id)
        for c in candidates:
            if c["kind"] in engine.BACKGROUND_KINDS:
                continue
            if c["verdict"] == "matches":
                reminders.upsert_todo(conn, ctx.workspace_id, "recallcheck", f"recallcheck:verified:{c['notice_number']}:{key}",
                                      "Recall: model verified", f"Matches {c['notice_number']} ({c['title']})", "View notice", link, "handled",
                                      res.result_id)
                reminders.upsert_todo(conn, ctx.workspace_id, "recallcheck", f"recallcheck:remedy:{c['notice_number']}:{key}",
                                      "Recall: follow the official remedy", c["remedy_quote"][:160] or "See the official notice",
                                      "View notice", link, "today", res.result_id)
                conn.execute("UPDATE todos SET state='handled', detail=? WHERE workspace_id=? AND dedup_key=?",
                             (f"Resolved by result {res.result_id}", ctx.workspace_id, f"recallcheck:more:{c['notice_number']}:{key}"))
            elif c["verdict"] == "possible":
                gaps = ", ".join(r["field_name"].lower() for r in c["conditions"] if r["state"] in ("missing", "near", "manual_review"))
                reminders.upsert_todo(conn, ctx.workspace_id, "recallcheck", f"recallcheck:more:{c['notice_number']}:{key}",
                                      "Recall: more needed", f"{c['notice_number']}: confirm {gaps or 'the vehicle by VIN'}",
                                      "Retake or check", link, "today", res.result_id)
    ctx.after(write)


def on_superseded(ctx, conn, old_body: dict, new_result):
    """A correction makes a new result; to-dos of the old one point to the new result."""
    conn.execute("UPDATE todos SET detail = detail || ' (replaced by ' || ? || ')' WHERE workspace_id=? AND result_id=? AND product='recallcheck' AND state='today'",
                 (new_result.result_id, ctx.workspace_id, old_body.get("result_id")))


# ---------------------------------------------------------------- recognition

def run_recognize(ctx, payload: dict) -> Result:
    sample = payload.get("sample")
    if sample:
        if sample not in SAMPLES:
            raise InputError(f"unknown sample; choose one of {', '.join(SAMPLES)}")
        png, name = (IMAGES / f"{sample}.png").read_bytes(), f"{sample}.png"
    else:
        b64 = payload.get("image_base64") or ""
        if not b64:
            raise InputError("send image_base64 (a demo PNG) or sample")
        try:
            png = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError):
            raise InputError("image_base64 is not valid base64") from None
        if len(png) > 8 * 1024 * 1024:
            raise InputError("image too large")
        name = str(payload.get("filename") or "label.png")[:120]
    rec = simocr.read_png(png)
    image_ref = ctx.blobs.put(ctx.db, ctx.workspace_id, png, name, "image/png")   # the original image is kept (plan p.7)
    ctx.cost("recognition")
    fields = engine.analyze_boxes(rec.get("boxes", []))
    proposal, model_note = _model_fields(ctx, fields)
    missing, evidence = [], []
    text = rec.get("text", "")
    if rec["status"] != "ok":
        missing.append(Missing("label", rec.get("reason", "unreadable"), "Retake the photo or type the values from the label", True))
    for f in fields.values():
        if f["status"] == "unreadable" or not f["value"]:
            missing.append(Missing(f["field"], f"{f['label']} could not be read in this photo",
                                   engine.ASKS.get(f["field"], "Retake the photo of this area"), True))
            continue
        if f["low_confidence_chars"]:
            chars = ", ".join(f"'{f['value'][i]}' at position {i + 1}" for i in f["low_confidence_chars"])
            missing.append(Missing(f["field"], f"low-confidence characters: {chars}",
                                   f"Check the highlighted characters" + (f"; did you mean {f['suggestion']}?" if f["suggestion"] else ""), True))
        line = f"{f['label']}: {f['value']}"
        pos = text.find(line)
        if pos >= 0:
            a = pos + len(f["label"]) + 2
            ev = Evidence(source=f"image:{image_ref}", kind="user_input", quote=f["value"], version="simulated recognition",
                          text_range=[a, a + len(f["value"])], permitted_use="user_private",
                          locator={"field": f["field"], "box": f["box"]}, note="Simulated recognition: text embedded in the demo image")
            if verify_quote(ev, text):
                evidence.append(ev)
    category = payload.get("category") or (SAMPLES[sample]["category"] if sample else "")
    data = {"image_ref": image_ref, "simulated": True, "recognition_label": rec.get("label") or rec.get("reason", ""),
            "recognized_text": text, "fields": fields, "model_proposal": proposal, "model_check": model_note,
            "category_suggestion": category, "ready_to_check": False, "confirm_required": True,
            "status_text": "Needs your input: confirm or fix the recognized values before the check starts",
            "image_size": [320, 170], "sample": sample, "title": SAMPLES[sample]["title"] if sample else name}
    return Result(product="recallcheck", status="needs_input", data=data, rule_version=RULE_VERSION, evidence=evidence, missing=missing)


def _model_fields(ctx, fields: dict):
    """The model proposes field values; the program keeps the recognizer's boxes and lists any disagreement."""
    correct = {k: v["value"] for k, v in fields.items()}
    errors = {
        "silently_fixes_look_alike": (0.10, lambda o, rng: {k: engine.fold_lookalike(v) if k == "model" else v for k, v in o.items()}),
        "drops_suffix": (0.05, lambda o, rng: {k: (v[:-1] if k == "model" and len(v) > 4 else v) for k, v in o.items()}),
    }
    try:
        prop = SimModel.check_shape(ctx.model.run("recall_fields", correct, errors))
        ctx.cost("model")
    except (ModelTimeout, ModelMalformed) as exc:
        return {}, {"accepted": False, "reason": f"model unavailable ({type(exc).__name__}); recognizer boxes used"}
    prop.pop("_sim", None)
    diffs = {k: {"model": prop.get(k), "boxes": v} for k, v in correct.items() if prop.get(k) != v}
    return prop, {"accepted": not diffs, "disagreements": diffs,
                  "rule": "values come from the recognition boxes and the user's confirmation, never from the model alone"}


# ---------------------------------------------------------------- the no-sign-in sample (plan p.11)

def run_sample(ctx, payload: dict) -> Result:
    name = payload.get("name", "missing-number")
    if name not in ("missing-number", "missing-number-retake"):
        raise InputError("samples: missing-number, missing-number-retake")
    s = SAMPLES[name]
    fields = engine.analyze_boxes(s["boxes"])
    ids = {k: {"value": f["value"], "source": "recognized", "confirmed": True} for k, f in fields.items() if f["value"]}
    ids.update(payload.get("identifiers") or {})   # a correction or a retake replaces recognized values
    res = run_check(ctx, {"category": s["category"], "identifiers": ids, "demo": not sources.live_enabled()})
    unreadable = [f["label"] for k, f in fields.items() if not f["value"] and k not in res.data["label"]]
    res.data["sample"] = {
        "name": name, "question": "Which number is missing from this label?",
        "answer": ("The " + " and ".join(x.lower() for x in unreadable) + " could not be read; the notice candidate needs it."
                   if unreadable else "No number is missing; every value the notice asks for was read."),
        "fields": fields, "image": f"/recallcheck/samples/{name}.png", "simulated_recognition": True,
        "invite": "Sign in to save this item, get a to-do and choose alerts. The result above is complete without signing in.",
        "share_redacted": _share_text(res),
    }
    return res


def _share_text(res: Result) -> str:
    d = res.data
    lines = [f"Recall Check: {d['status_text']}"]
    for c in d["candidates"][:3]:
        lines.append(f"- {c['notice_number']}: {c['verdict_text']}")
        for r in c["conditions"]:
            if r["field"] in ("serial", "vin"):
                continue
            lines.append(f"  {r['field_name']}: {r['state']}")
    lines.append(d["snapshot_notice"])
    return "\n".join(lines)


# ---------------------------------------------------------------- organization batch check (plan p.7, paid plan feature)

def run_batch(ctx, payload: dict) -> dict:
    """Check many items at once. Each item gets its own result; nothing is saved unless the request asks for it
    (save: true, signed in), and then every item is stored as a result plus a saved item through the shared
    result, record and to-do tables of the workspace.
    payload: items [{ref, category, identifiers, production_range?}], or sample: true for the fictional sample batch;
    save (bool), alerts (list, when saving), demo (bool, offline only)."""
    items = BATCH_SAMPLE if payload.get("sample") else payload.get("items")
    if not isinstance(items, list) or not items:
        raise InputError("items must be a non-empty list of {ref, category, identifiers}")
    if len(items) > BATCH_MAX:
        raise InputError(f"at most {BATCH_MAX} items per batch")
    save = bool(payload.get("save"))
    alerts = []
    if save:
        ctx.require_signed_in("save the items of a batch")
        alerts = subscriptions._alerts(payload.get("alerts", []))
    demo = bool(payload.get("demo") or payload.get("sample")) and not sources.live_enabled()
    product, check_ep = ctx.kit.routes[("POST", "/recalls/check")]
    out, counts = [], {}
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            raise InputError(f"item {i + 1} must be an object")
        ref = str(it.get("ref") or it.get("item_id") or i + 1)[:80]
        sub = Context(ctx.kit, {"workspace_id": ctx.workspace_id, "account_id": ctx.account_id, "signed_in": save},
                      product, check_ep)
        item_payload = {"category": it.get("category", ""), "identifiers": it.get("identifiers") or {}}
        for k in ("production_range", "item_id"):
            if it.get(k):
                item_payload[k] = it[k]
        if demo:
            item_payload["demo"] = True
        try:
            res = run_check(sub, item_payload)
        except InputError as exc:
            counts["input_error"] = counts.get("input_error", 0) + 1
            out.append({"ref": ref, "category": item_payload["category"], "status": "input_error", "error": str(exc), "saved": False})
            continue
        row = {"ref": ref, "category": item_payload["category"], "status": res.status, "status_text": res.data["status_text"],
               "summary": res.data["summary"], "matched_notice_numbers": res.data["matched_notice_numbers"],
               "candidates": [{k: c.get(k) for k in ("notice_number", "verdict", "verdict_text", "title", "official_link", "vin_lookup",
                                                       "background_note", "remedy_quote")} | {
                   "conditions": [{k: r[k] for k in ("field_name", "notice_condition", "label_value", "state", "quote")} for r in c["conditions"]]}
                   for c in res.data["candidates"]],
               "missing": [m.to_dict() for m in res.missing if m.blocking], "sources_unchecked": res.data["sources_unchecked"],
               "source_warnings": res.data["source_warnings"], "snapshot_notice": res.data["snapshot_notice"],
               "saved": False, "result_id": None, "item_id": None}
        if save:
            body = ctx.kit._persist(sub, product, check_ep, item_payload, res)   # stored as a normal /recalls/check result
            saved = subscriptions.save_item(sub, {"category": item_payload["category"], "identifiers": item_payload["identifiers"],
                                                  "nickname": ref, "alerts": alerts, "result_id": body["result_id"]})
            row.update(saved=True, result_id=body["result_id"], item_id=saved["item_id"])
        else:
            with ctx.db.tx() as conn:   # costs still count when nothing is saved
                for kind, units in sub._costs:
                    ledger.record_cost(conn, ctx.workspace_id, "recallcheck", kind, units, None)
        counts[res.status] = counts.get(res.status, 0) + 1
        out.append(row)
    return {"batch": True, "items": out, "count": len(out), "counts": counts, "saved": save,
            "alerts": alerts if save else [], "demo": demo,
            "note": ("Every item was saved as a result and a saved item in this workspace." if save else
                     "Nothing was saved: each item's result is shown once. Sign in and send save: true to keep them."),
            "rule_version": RULE_VERSION}


# ---------------------------------------------------------------- first-screen evaluation numbers (plan p.10)

EVAL_FILES = ("eval-200", "two-way", "injections")


def evaluation_summary(evidence_dir=None) -> dict:
    """Numerators and denominators read only from the evidence files written by eval/recallcheck/run.py.
    A batch that was not run, is unreadable, or ran with zero samples shows "Pending evaluation"."""
    base = Path(evidence_dir) if evidence_dir else EVIDENCE_DIR
    out = {"batches": {}, "simulated": True,
           "note": "Synthetic, fictional samples and notices with a simulated model; real-world accuracy is not measured."}
    for name in EVAL_FILES:
        f = base / f"{name}.json"
        try:
            ev = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            out["batches"][name] = {"state": "Pending evaluation"}
            continue
        if not ev.get("denominator"):
            out["batches"][name] = {"state": "Pending evaluation", "why": "zero samples"}
            continue
        m = ev.get("measured", {})
        lines = []
        if name == "eval-200":
            for k, label in (("child_products", "Child products matched to the right notice"),
                             ("vehicles_and_seats", "Vehicles and child seats handled as specified"),
                             ("food", "Food matched to the right record")):
                pc = ev["per_class"].get(k)
                if pc:
                    lines.append({"label": label, "numerator": pc["correct"], "denominator": pc["n"]})
            nn = ev["per_class"].get("near_negatives", {}).get("n", 0)
            amb = ev["per_class"].get("ambiguous", {}).get("n", 0)
            lines.append({"label": "Near negatives wrongly shown as a match", "numerator": m.get("near_negative_false_matches"), "denominator": nn})
            lines.append({"label": "Ambiguous labels wrongly cleared", "numerator": m.get("ambiguous_wrongly_cleared"), "denominator": amb})
            lines.append({"label": "Sent to manual review", "numerator": m.get("manual_review_count"), "denominator": ev["denominator"]})
        elif name == "two-way":
            n = ev["denominator"]
            for arm, label in (("prompt_only", "Prompt only"), ("with_rule_checks", "With rule checks")):
                a = ev.get("arms", {}).get(arm, {})
                lines.append({"label": f"{label}: wrong answers", "numerator": a.get("wrong_answers"), "denominator": n})
                lines.append({"label": f"{label}: unsafe wording shown", "numerator": a.get("unsafe_wording_shown"), "denominator": n})
        else:
            lines.append({"label": "Injected faults caught", "numerator": m.get("injections_caught"), "denominator": m.get("injections")})
            lines.append({"label": "Regression cases failing", "numerator": m.get("regression_failures"), "denominator": m.get("regression_cases")})
        out["batches"][name] = {"state": "measured", "denominator": ev["denominator"], "lines": lines,
                                "targets_met": all(ev.get("met", {}).values()), "rule_version": ev.get("rule_version"),
                                "dataset_version": ev.get("dataset_version"), "sample_source": ev.get("sample_source"),
                                "file": f"evidence/recallcheck/{name}.json"}
    return out


def h_evaluation(ctx, payload: dict) -> dict:
    return {**evaluation_summary(), "_no_meter": True}


def sources_status(ctx, payload: dict) -> dict:
    out = []
    for name in sources.REGISTRY:
        st = ctx.source(name)
        out.append({**sources.describe(name), "state": st["state"], "usable": st["usable"], "snapshot_at": st.get("snapshot_at"),
                    "version": st.get("version"), "max_age_days": st.get("max_age_days"), "age_days": st.get("age_days")})
    return {"sources": out, "referrals": sources.REFERRALS, "live_enabled": sources.live_enabled(),
            "live_tested_from_build_machine": sources.LIVE_TESTED, "rule_version": RULE_VERSION, "_no_meter": True}


PRODUCT = Product(
    name="recallcheck", title="Recall Check", rule_version=RULE_VERSION, setup=setup, on_superseded=on_superseded,
    endpoints=[
        Endpoint("POST", "/recalls/check", run_check, "check_recalls", required=("category", "identifiers"),
                 public_doc="category, identifiers, production range -> notice candidates, item-by-item match, missing conditions"),
        Endpoint("POST", "/recalls/recognize", run_recognize, "recognize_label",
                 public_doc="demo PNG (base64) or sample -> recognition boxes with per-character confidence"),
        Endpoint("POST", "/recalls/sample", run_sample, "run_recall_sample",
                 public_doc="no-sign-in sample: which number is missing from this label?"),
        Endpoint("POST", "/recalls/batch", run_batch, "check_recalls_batch", returns_result=False,
                 public_doc="organization batch check: many items at once, one result each; nothing saved unless save is true (signed in)"),
        Endpoint("GET", "/recalls/evaluation", h_evaluation, "recall_evaluation_summary", returns_result=False,
                 public_doc="evaluation numerators and denominators from the evidence files, or Pending evaluation"),
        Endpoint("GET", "/recalls/sources", sources_status, "recall_sources_status", returns_result=False,
                 public_doc="sources, coverage, snapshot time, freshness, publishable flag, live or offline"),
        Endpoint("POST", "/recalls/items", subscriptions.save_item, "save_recall_item", needs_account=True,
                 required=("category", "identifiers"), returns_result=False, public_doc="save an item and pick its alerts"),
        Endpoint("GET", "/recalls/items", subscriptions.list_items, "list_recall_items", needs_account=True, returns_result=False,
                 public_doc="saved items, their alerts and alert history"),
        Endpoint("POST", "/recalls/items/correct", subscriptions.correct_item, "correct_recall_item", needs_account=True,
                 required=("item_id", "identifiers"), returns_result=False, public_doc="correct a saved item's identifiers"),
        Endpoint("POST", "/recalls/items/delete", subscriptions.delete_item, "delete_recall_item", needs_account=True,
                 required=("item_id",), returns_result=False, public_doc="delete an item, its image, alerts and to-dos"),
        Endpoint("POST", "/recalls/alerts", subscriptions.set_alerts, "set_recall_alerts", needs_account=True,
                 required=("item_id",), returns_result=False, public_doc="choose alerts; an empty list unsubscribes"),
        Endpoint("POST", "/recalls/notices/ingest", subscriptions.ingest, "ingest_recall_notice", needs_account=True,
                 required=("source", "record", "action"), returns_result=False,
                 public_doc="apply a notice update or retraction to this workspace's subscriptions (operator job does all)"),
        Endpoint("POST", "/recalls/remedy", subscriptions.track_remedy, "track_recall_remedy", needs_account=True,
                 required=("notice_number", "item_key", "state"), returns_result=False,
                 public_doc="track the official remedy; never closes another product's to-do"),
    ],
)
