"""Saved items, alert choices, notice updates and remedy tracking (plan p.7, p.8). Signed-in only.

- The user picks which items to save and which alerts to get; an empty alert list unsubscribes.
- Notice updates are de-duplicated by notice number and version: ingesting the same version twice never makes a
  second alert.
- Proactive alerts come only from a source marked publishable (license, coverage, update and retraction processes
  checked). openFDA enforcement reports are background only and never produce an alert.
- A retraction reaches only items that were alerted for that notice before.
- Corrections, unsubscribe and item deletion (with its image, alerts and to-dos) are allowed.
- Recall to-dos use their own keys (recallcheck:...), so finishing a recall remedy never closes a Return By to-do.
- openFDA enforcement records are never tracked as a recall lifecycle: /recalls/remedy refuses them.
- Saved items, alerts and to-dos live in the workspace's shared records and to-do tables (core), so whoever shares the
  workspace sees them.
"""
from __future__ import annotations

import json

from ..core import accounts, reminders
from ..core.ids import new_id, now_iso
from ..core.kit import InputError
from . import engine, sources

ALERT_TYPES = ("new_notice", "notice_update", "retraction")
ACTION_ALERT = {"new": "new_notice", "update": "notice_update", "retraction": "retraction"}
REMEDY_STATES = ("following", "done")


def _alerts(value) -> list:
    if value is None:
        raise InputError("pick the alerts you want: any of new_notice, notice_update, retraction (an empty list means none)")
    if not isinstance(value, list) or any(a not in ALERT_TYPES for a in value):
        raise InputError("alerts must be a list of: " + ", ".join(ALERT_TYPES))
    return sorted(set(value))


def _item(ctx, item_id: str) -> dict:
    row = ctx.db.one("SELECT * FROM records WHERE record_id=? AND workspace_id=? AND product='recallcheck' AND kind='item' AND state='current'",
                     (item_id, ctx.workspace_id))
    if row is None:
        raise PermissionError("no such saved item in this workspace")
    return {**dict(row), "body": json.loads(row["body_json"])}


def _write_body(conn, record_id: str, body: dict):
    conn.execute("UPDATE records SET body_json=?, version=version+1, updated_at=? WHERE record_id=?",
                 (json.dumps(body, sort_keys=True, default=str), now_iso(), record_id))


def save_item(ctx, payload: dict) -> dict:
    ctx.require_signed_in("save items")
    category = str(payload.get("category", ""))
    if category not in engine.CATEGORIES:
        raise InputError("category must be one of " + ", ".join(engine.CATEGORIES))
    values, meta = engine.normalize_label(payload.get("identifiers") or {})
    if not values:
        raise InputError("an item needs at least one identifier")
    body = {"category": category, "identifiers": values, "meta": meta, "nickname": str(payload.get("nickname") or values.get("model", "item"))[:80],
            "alerts": _alerts(payload.get("alerts")), "image_refs": [m["image_ref"] for m in meta.values() if m.get("image_ref")],
            "from_result": payload.get("result_id"), "history": []}
    with ctx.db.tx() as conn:
        rid, _ = ctx.save_record(conn, "item", body)
    return {"item_id": rid, "saved": True, "alerts": body["alerts"], "nickname": body["nickname"]}


def list_items(ctx, payload: dict) -> dict:
    """Your saved items, then items whose check result someone shared with you through a household (read-only).
    Sharing goes through core: a shared result (core/household.py) makes the item saved from it visible to members."""
    items = []
    for r in ctx.records("item"):
        alerts = [a["body"] for a in ctx.records("alert") if a["body"].get("item_id") == r["record_id"]]
        items.append({"item_id": r["record_id"], "version": r["version"], **r["body"], "alert_history": alerts, "access": "own"})
    shared = []
    for sh in accounts.shared_results(ctx.db, ctx.account_id, ctx.workspace_id, "recallcheck"):
        for row in ctx.db.query("SELECT * FROM records WHERE workspace_id=? AND product='recallcheck' AND kind='item' AND state='current'",
                                (sh["workspace_id"],)):
            body = json.loads(row["body_json"])
            if body.get("from_result") != sh["result_id"]:
                continue
            ctx.kit._guard_egress({"workspace_id": ctx.workspace_id, "account_id": ctx.account_id}, row["workspace_id"],
                                  "recallcheck", sh["result_id"], what="saved recall item")
            shared.append({"item_id": row["record_id"], "version": row["version"], "category": body["category"],
                           "nickname": body.get("nickname"), "identifiers": engine.redact(body.get("identifiers", {})),
                           "alerts": body.get("alerts", []), "from_result": sh["result_id"],
                           "access": {"shared": True, "household_role": sh["role"], "household_id": sh["household_id"]}})
    return {"items": items, "shared_with_me": shared}


def correct_item(ctx, payload: dict) -> dict:
    it = _item(ctx, payload["item_id"])
    values, meta = engine.normalize_label(payload.get("identifiers") or {})
    body = it["body"]
    before = dict(body["identifiers"])
    body["identifiers"].update(values)
    body["meta"].update(meta)
    body["history"].append({"at": now_iso(), "before": before, "after": dict(body["identifiers"]), "reason": payload.get("reason", "user correction")})
    with ctx.db.tx() as conn:
        _write_body(conn, it["record_id"], body)
    return {"item_id": it["record_id"], "identifiers": body["identifiers"], "changes": [
        {"field": k, "before": before.get(k), "after": v} for k, v in values.items() if before.get(k) != v]}


def set_alerts(ctx, payload: dict) -> dict:
    it = _item(ctx, payload["item_id"])
    body = it["body"]
    body["alerts"] = _alerts(payload.get("alerts"))
    with ctx.db.tx() as conn:
        _write_body(conn, it["record_id"], body)
    return {"item_id": it["record_id"], "alerts": body["alerts"], "subscribed": bool(body["alerts"])}


def delete_item(ctx, payload: dict) -> dict:
    it = _item(ctx, payload["item_id"])
    alert_ids = [a["record_id"] for a in ctx.records("alert") if a["body"].get("item_id") == it["record_id"]]
    gone = ctx.kit.lifecycle.purge_items(ctx.workspace_id, blob_ids=it["body"].get("image_refs", []),
                                         record_ids=[it["record_id"]] + alert_ids)
    with ctx.db.tx() as conn:
        n = conn.execute("DELETE FROM todos WHERE workspace_id=? AND product='recallcheck' AND (dedup_key LIKE ? OR (result_id IS NOT NULL AND result_id=?))",
                         (ctx.workspace_id, f"recallcheck:%:{it['record_id']}", it["body"].get("from_result") or "")).rowcount
    return {"item_id": it["record_id"], "deleted": True, "records": gone["records"], "images": gone["blobs"], "todos": n}


def background_notice(ctx, notice_number: str, source: str | None = None) -> bool:
    """True when the notice is an openFDA enforcement record (background only): named by its source, found among this
    workspace's checked candidates, or listed in a background source's offline fixture."""
    if source:
        if source not in sources.REGISTRY:
            raise InputError("unknown source")
        return sources.REGISTRY[source]["role"] == "background"
    for row in ctx.db.query("SELECT body_json FROM results WHERE workspace_id=? AND product='recallcheck'", (ctx.workspace_id,)):
        for c in json.loads(row["body_json"]).get("data", {}).get("candidates", []):
            if c.get("notice_number") == notice_number:
                return c.get("kind") in engine.BACKGROUND_KINDS
    if not sources.live_enabled():
        for name, reg in sources.REGISTRY.items():
            if reg["role"] == "background" and any(r.get("recall_number") == notice_number for r in sources.fixture_records(name)):
                return True
    return False


def _result_for(ctx, notice_number: str, item_key: str):
    """The newest current result of this workspace that matched the notice for this item (so the to-do carries a
    result id, which is what household sharing and the result link use)."""
    for row in ctx.db.query("SELECT result_id, body_json FROM results WHERE workspace_id=? AND product='recallcheck' AND stale=0 "
                            "ORDER BY checked_at DESC, result_id DESC", (ctx.workspace_id,)):
        data = json.loads(row["body_json"]).get("data", {})
        if data.get("item_key") == item_key and notice_number in data.get("matched_notice_numbers", []):
            return row["result_id"]
    return None


def track_remedy(ctx, payload: dict) -> dict:
    state = payload.get("state")
    if state not in REMEDY_STATES:
        raise InputError("state must be following or done")
    if background_notice(ctx, str(payload["notice_number"]), payload.get("source")):
        raise InputError("FDA enforcement records are background only and are not tracked as a recall lifecycle; "
                         "confirm the recall and what to do on FDA's official recall page")
    key = f"recallcheck:remedy:{payload['notice_number']}:{payload['item_key']}"
    rid = _result_for(ctx, str(payload["notice_number"]), str(payload["item_key"]))
    with ctx.db.tx() as conn:
        reminders.upsert_todo(conn, ctx.workspace_id, "recallcheck", key, "Recall: follow the official remedy",
                              "Remedy done (as you reported)" if state == "done" else "Following the official remedy",
                              "View notice", payload.get("link") or (f"/recallcheck/?result={rid}" if rid else "/recallcheck/"),
                              "handled" if state == "done" else "today", rid)
    return {"todo": key, "state": "handled" if state == "done" else "today",
            "note": "Only this recall to-do changed; merchant returns and other products' to-dos are separate."}


# ---------------------------------------------------------------- notice ingest and fan-out

def fan_out(db, workspace_ids, source: str, record: dict, action: str) -> dict:
    """Apply one notice (new, update or retraction) to the saved items of the given workspaces.
    workspace_ids=None means every workspace (operator job)."""
    if source not in sources.REGISTRY:
        raise InputError("unknown source")
    if action not in ACTION_ALERT:
        raise InputError("action must be new, update or retraction")
    desc = sources.describe(source)
    stats = {"source": source, "action": action, "publishable": desc["publishable"], "alerts": 0, "duplicates": 0, "items_checked": 0,
             "notice_number": "", "version": ""}
    notice = sources.normalize(source, record)
    stats["notice_number"], stats["version"] = notice["notice_number"], notice["version"]
    if not desc["publishable"]:
        stats["reason"] = desc["publish_note"]
        return stats
    alert_type = ACTION_ALERT[action]
    q = "SELECT * FROM records WHERE product='recallcheck' AND kind='item' AND state='current'"
    args: tuple = ()
    if workspace_ids is not None:
        q += " AND workspace_id IN (%s)" % ",".join("?" * len(workspace_ids))
        args = tuple(workspace_ids)
    with db.tx() as conn:
        for row in conn.execute(q, args).fetchall():
            body = json.loads(row["body_json"])
            if alert_type not in body.get("alerts", []):
                continue
            if source not in engine.CATEGORIES[body["category"]]["sources"]:
                continue
            stats["items_checked"] += 1
            ws, item_id = row["workspace_id"], row["record_id"]
            prior = [json.loads(a["body_json"]) for a in conn.execute(
                "SELECT body_json FROM records WHERE workspace_id=? AND product='recallcheck' AND kind='alert'", (ws,)).fetchall()]
            prior = [p for p in prior if p.get("item_id") == item_id and p.get("notice_number") == notice["notice_number"]]
            if action == "retraction":
                if not prior:
                    continue
                verdict = "retracted"
            else:
                cand = engine.match(body["identifiers"], notice, body["category"])
                if cand["verdict"] not in ("matches", "possible"):
                    continue
                verdict = cand["verdict"]
            dedup = f"{item_id}|{notice['notice_number']}|{notice['version']}|{action}"
            if conn.execute("SELECT 1 FROM records WHERE workspace_id=? AND product='recallcheck' AND kind='alert' AND dedup_key=?",
                            (ws, dedup)).fetchone():
                stats["duplicates"] += 1
                continue
            alert = {"item_id": item_id, "notice_number": notice["notice_number"], "version": notice["version"], "action": action,
                     "verdict": verdict, "source": source, "title": notice["title"], "at": now_iso(), "fictional": desc["fictional"]}
            conn.execute("INSERT INTO records VALUES (?,?,?,?,?,1,'current',?,?,?)",
                         (new_id("rec"), ws, "recallcheck", "alert", json.dumps(alert, sort_keys=True), now_iso(), now_iso(), dedup))
            detail = (f"{notice['notice_number']} was withdrawn by the source; check the official page before acting"
                      if action == "retraction" else
                      f"{notice['notice_number']} ({'new' if action == 'new' else 'updated'}, version {notice['version']}): "
                      f"{'meets every listed condition' if verdict == 'matches' else 'possibly related, more needed'}")
            src_result = body.get("from_result")
            reminders.upsert_todo(conn, ws, "recallcheck", f"recallcheck:alert:{notice['notice_number']}:{item_id}",
                                  f"Recall alert: {body.get('nickname', 'item')}", detail, "View notice",
                                  f"/recallcheck/?result={src_result}" if src_result else "/recallcheck/", "today", src_result)
            stats["alerts"] += 1
    return stats


def ingest(ctx, payload: dict) -> dict:
    record = payload.get("record")
    if not isinstance(record, dict):
        raise InputError("record must be one notice object in the source's own JSON layout")
    return fan_out(ctx.db, [ctx.workspace_id], payload["source"], record, payload["action"])
