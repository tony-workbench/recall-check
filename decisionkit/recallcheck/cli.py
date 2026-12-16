"""python3 -m decisionkit.recallcheck <command>

  demo                       run the no-key example (sample label, retake, child seat, vehicle, food) and print results
  check --category C [--brand B --model M --lot L --serial S --date D --product P --make K --year Y --best-by D --upc U]
  recognize (--sample NAME | --image FILE.png)
  sample [--name missing-number]
  batch (--file ITEMS.json | --sample) [--save --handle NAME --alerts new_notice,notice_update,retraction]
                             check many items at once; nothing is saved unless --save (signs in as NAME)
  evaluation                 the evaluation numerators and denominators the first screen shows
  sources                    list sources, coverage, snapshot, freshness, publishable flag, live or offline
  ingest --update KEY        operator job: apply a fictional update or retraction to every workspace's subscriptions
  case-a                     run Case A step 05 (fictional coffee machine) signed in as a demo user
  build-fixtures             regenerate the fictional fixtures and demo images

Data: DK_HOME (default: a fresh temporary folder for demo, case-a and sample; ./.dk-data otherwise).
The offline demo pins the clock to the fixture's demo time and says so. DK_LIVE_RECALLS=1 turns on the live
adapters, which were not tested from the build machine.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import tempfile

from ..core.ids import pin_clock
from ..core.kit import Toolkit
from . import fixture_specs, sources


def _kit(fresh: bool = False) -> Toolkit:
    from .service import PRODUCT
    home = os.environ.get("DK_HOME") or (tempfile.mkdtemp(prefix="dk-recall-") if fresh else None)
    return Toolkit(home).register(PRODUCT)


def _pin():
    if not sources.live_enabled() and not os.environ.get("DK_NOW"):
        pin_clock(fixture_specs.DEMO_CLOCK)
        return f"Clock pinned to {fixture_specs.DEMO_CLOCK} for the offline demo; the fictional snapshot is from {fixture_specs.SNAPSHOT_AT}."
    return "Clock not pinned."


def _short(r: dict) -> dict:
    d = r.get("data", {})
    return {"result_id": r.get("result_id"), "status": r.get("status"), "status_text": d.get("status_text"), "summary": d.get("summary"),
            "candidates": [{"notice": c["notice_number"], "verdict": c["verdict"],
                            "conditions": [f"{x['field_name']}: {x['notice_condition']} | label {x['label_value'] or '-'} | {x['state']}" for x in c["conditions"]],
                            "official_link": c["official_link"], "remedy": c["remedy_quote"]} for c in d.get("candidates", [])],
            "missing": [m["ask"] or m["reason"] for m in r.get("missing", []) if m.get("blocking")],
            "sources_checked": [f"{s['source']} ({s['mode']}, snapshot {s['snapshot_at']})" for s in d.get("sources_checked", [])],
            "sources_unchecked": d.get("sources_unchecked", []), "snapshot_notice": d.get("snapshot_notice"), "rule_version": r.get("rule_version")}


def demo() -> dict:
    note = _pin()
    kit = _kit(fresh=True)
    t = kit.anonymous()["token"]
    out = {"note": note, "steps": []}
    s = kit.call(t, "POST", "/recalls/sample", {"name": "missing-number"}, purpose="run_recall_sample")
    out["steps"].append({"what": "No-sign-in sample: which number is missing from this label?", "answer": s["data"]["sample"]["answer"], **_short(s)})
    c = kit.correct(t, s["result_id"], {"identifiers.lot": {"value": "2309", "source": "recognized", "confirmed": True}}, reason="retake")
    out["steps"].append({"what": "After retaking the lot code area (lot 2309)", "changes": c["changes"][:6], **_short(c["result"])})
    rec = kit.call(t, "POST", "/recalls/recognize", {"sample": "look-alike"}, purpose="recognize_label")
    m = rec["data"]["fields"]["model"]
    out["steps"].append({"what": "Recognition boxes for a look-alike label", "model_read_as": m["value"], "low_confidence_positions": m["low_confidence_chars"],
                         "suggestion": m["suggestion"], "status_text": rec["data"]["status_text"]})
    for title, cat, ids in (
            ("Child car seat by its own identifier", "child_car_seat", {"brand": "Tandem Nest", "product_name": "Orbit 3", "model": "TS-0420", "production_date": "2026-03-14"}),
            ("Vehicle at model level (VIN lookup stays official)", "vehicle", {"make": "Fictora", "model": "Vela", "model_year": "2024", "vin": "FICTDEMO000000001"}),
            ("Food (openFDA enforcement record, background only)", "food", {"brand": "Hollow Creek", "product_name": "Oat Bites", "lot": "26021", "best_by": "06/30/2027"}),
            ("Similar model KX-2000 against a KX-200 notice", "child_product", {"brand": "Kitewing", "model": "KX-2000", "serial": "104233"}),
            ("A query with no match this time", "child_product", {"brand": "Pebblecart", "model": "PB-310", "lot": "2401"})):
        r = kit.call(t, "POST", "/recalls/check", {"category": cat, "identifiers": ids}, purpose="check_recalls")
        out["steps"].append({"what": title, **_short(r)})
    os.environ["DK_RECALL_FAIL"] = "cpsc_recalls"
    try:
        r = kit.call(t, "POST", "/recalls/check", {"category": "child_product", "identifiers": {"brand": "Pebblecart", "model": "PB-310", "lot": "2309"}},
                     purpose="check_recalls")
    finally:
        os.environ.pop("DK_RECALL_FAIL", None)
    out["steps"].append({"what": "CPSC did not answer (simulated): could not complete, never 'no match'", **_short(r)})
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python3 -m decisionkit.recallcheck", description="Recall Check: match a product label against official recall notices")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="run the no-key example")
    c = sub.add_parser("check", help="check identifiers against the sources for a category")
    c.add_argument("--category", required=True, help="consumer_product, child_product, vehicle, child_car_seat, food, drug")
    for flag, key in (("--brand", "brand"), ("--model", "model"), ("--lot", "lot"), ("--serial", "serial"), ("--date", "production_date"),
                      ("--product", "product_name"), ("--make", "make"), ("--year", "model_year"), ("--best-by", "best_by"),
                      ("--upc", "upc"), ("--vin", "vin")):
        c.add_argument(flag, dest=key, default=None)
    r = sub.add_parser("recognize", help="read a demo label image")
    r.add_argument("--sample", default=None)
    r.add_argument("--image", default=None)
    sp = sub.add_parser("sample", help="the no-sign-in sample")
    sp.add_argument("--name", default="missing-number")
    sub.add_parser("sources", help="list sources and their status")
    b = sub.add_parser("batch", help="check many items at once (nothing saved unless --save)")
    b.add_argument("--file", default=None, help="JSON file: a list of {ref, category, identifiers} or {\"items\": [...]}")
    b.add_argument("--sample", action="store_true", help="the fictional sample batch")
    b.add_argument("--save", action="store_true", help="save every item (signs in a demo user)")
    b.add_argument("--handle", default="batch-demo", help="sign-in handle used with --save")
    b.add_argument("--alerts", default="", help="comma-separated alerts for saved items")
    sub.add_parser("evaluation", help="evaluation numerators and denominators")
    ing = sub.add_parser("ingest", help="operator: apply a fictional notice update to all subscriptions")
    ing.add_argument("--update", required=True, choices=[u["key"] for u in fixture_specs.INGEST_UPDATES])
    sub.add_parser("case-a", help="Case A step 05")
    sub.add_parser("build-fixtures", help="regenerate fixtures and demo images")
    a = p.parse_args(argv)

    if a.cmd == "build-fixtures":
        from .build_fixtures import build
        out = build()
    elif a.cmd == "demo":
        out = demo()
    elif a.cmd == "sources":
        _pin()
        kit = _kit()
        out = kit.call(kit.anonymous()["token"], "GET", "/recalls/sources", {}, purpose="recall_sources_status")
    elif a.cmd == "batch":
        if bool(a.file) == bool(a.sample):
            p.error("batch needs exactly one of --file or --sample")
        note = _pin()
        kit = _kit(fresh=not os.environ.get("DK_HOME"))
        t = kit.anonymous()["token"]
        if a.save:
            t = kit.sign_in(t, a.handle)["token"]
        payload = {"sample": True} if a.sample else {}
        if a.file:
            with open(a.file, encoding="utf-8") as fh:
                data = json.load(fh)
            payload["items"] = data.get("items") if isinstance(data, dict) else data
        if a.save:
            payload.update(save=True, alerts=[x for x in a.alerts.split(",") if x])
        out = {"clock": note, **kit.call(t, "POST", "/recalls/batch", payload, purpose="check_recalls_batch")}
    elif a.cmd == "evaluation":
        kit = _kit(fresh=not os.environ.get("DK_HOME"))
        out = kit.call(kit.anonymous()["token"], "GET", "/recalls/evaluation", {}, purpose="recall_evaluation_summary")
    elif a.cmd == "ingest":
        _pin()
        from .build_fixtures import update_record
        from .subscriptions import fan_out
        u = next(x for x in fixture_specs.INGEST_UPDATES if x["key"] == a.update)
        src, rec = update_record(u)
        out = fan_out(_kit().db, None, src, rec, u["action"])
    elif a.cmd == "case-a":
        out = {"note": _pin()}
        kit = _kit(fresh=True)
        t = kit.sign_in(kit.anonymous()["token"], "case-a-demo")["token"]
        from .cases import case_a_step05
        out.update(case_a_step05(kit, t, handoff={"item_title": "Duo espresso machine (fictional)", "brand": "Brewlane", "model": "CM-4410"}))
    else:
        note = _pin()
        kit = _kit(fresh=a.cmd == "sample")
        t = kit.anonymous()["token"]
        if a.cmd == "check":
            ids = {k: getattr(a, k) for k in ("brand", "model", "lot", "serial", "production_date", "product_name", "make", "model_year",
                                               "best_by", "upc", "vin") if getattr(a, k)}
            out = {"note": note, **_short(kit.call(t, "POST", "/recalls/check", {"category": a.category, "identifiers": ids}, purpose="check_recalls"))}
        elif a.cmd == "recognize":
            payload = {"sample": a.sample} if a.sample else {"image_base64": base64.b64encode(open(a.image, "rb").read()).decode(), "filename": a.image}
            res = kit.call(t, "POST", "/recalls/recognize", payload, purpose="recognize_label")
            out = {"status": res["status"], "label": res["data"]["recognition_label"],
                   "fields": {k: {"value": f["value"], "low_confidence_chars": f["low_confidence_chars"], "suggestion": f["suggestion"]}
                              for k, f in res["data"]["fields"].items()},
                   "missing": [m["ask"] for m in res["missing"]]}
        else:
            res = kit.call(t, "POST", "/recalls/sample", {"name": a.name}, purpose="run_recall_sample")
            out = {"note": note, "question": res["data"]["sample"]["question"], "answer": res["data"]["sample"]["answer"], **_short(res),
                   "invite": res["data"]["sample"]["invite"]}
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
