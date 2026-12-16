"""Official recall sources: registry, live adapters (real endpoints) and offline fixture adapters.

LIVE ADAPTERS ARE NOT TESTED FROM THE BUILD MACHINE. Outbound requests to saferproducts.gov, api.nhtsa.gov
and api.fda.gov were refused by the build machine's proxy (HTTP 403), so the live code paths below have never
returned a real response here. They stay off unless DK_LIVE_RECALLS=1 and no test turns them on.

Offline (default): each adapter reads a fixture whose JSON has the same layout as the real API response but holds
FICTIONAL notices, and applies the same filters the live query would. Every result says which mode ran and the
snapshot time; an offline run never claims to be a live check.

Plan p.7 and p.13: consumer products go to CPSC first; vehicles to NHTSA by make, model and year (model level only;
a specific vehicle's open recalls go to NHTSA's official VIN lookup); child car seats by their own product
identifier; food and drugs to their own openFDA enforcement interfaces, which are background only and never
used for public or proactive alerts.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ..core.ids import digest, now, now_iso
from . import fixture_specs

SEAT_YEARS_BACK = 6   # model years searched for a child seat whose manufacture date is missing or unreadable

FIXTURES = Path(__file__).resolve().parent / "fixtures"
LIVE_TESTED = False   # not tested from the build machine (proxy 403)
TIMEOUT_S = 15

# Registry. "publishable" means fit for proactive notifications (plan p.7): license, coverage, update and
# retraction processes all checked. For the fictional fixtures those checks are demo assertions; the real
# sources' terms were NOT reviewed from the build machine and must be reviewed before any live alert.
REGISTRY = {
    "cpsc_recalls": {
        "title": "CPSC Recalls REST service (consumer products)",
        "endpoint": "https://www.saferproducts.gov/RestWebServices/Recall",
        "official_portal": "https://www.cpsc.gov/Recalls",
        "coverage": "US consumer products under CPSC jurisdiction, including children's products; not vehicles, food, drugs, cosmetics, medical devices, boats or firearms",
        "permitted_use": "official_notice", "max_age_days": 30, "role": "primary",
        "checks": {"license": True, "coverage": True, "updates": True, "retractions": True},
        "publishable": True,
        "publish_note": "Fictional fixture: checks asserted for the demo. Real CPSC terms not reviewed from the build machine.",
    },
    "nhtsa_recalls": {
        "title": "NHTSA recalls by vehicle (make, model, model year), including child seats",
        "endpoint": "https://api.nhtsa.gov/recalls/recallsByVehicle",
        "official_portal": "https://www.nhtsa.gov/recalls",
        "coverage": "US vehicle and child-seat recall campaigns at make, model and model-year level; never a specific vehicle (VIN)",
        "permitted_use": "official_notice", "max_age_days": 30, "role": "primary",
        "checks": {"license": True, "coverage": True, "updates": True, "retractions": True},
        "publishable": True,
        "publish_note": "Fictional fixture: checks asserted for the demo. Model-level only; recent campaigns may not list every VIN.",
    },
    "openfda_food_enforcement": {
        "title": "openFDA food enforcement reports",
        "endpoint": "https://api.fda.gov/food/enforcement.json",
        "official_portal": "https://www.fda.gov/safety/recalls-market-withdrawals-safety-alerts",
        "coverage": "FDA-regulated food enforcement reports (not USDA-FSIS meat, poultry and egg products)",
        "permitted_use": "public_record", "max_age_days": 30, "role": "background",
        "checks": {"license": True, "coverage": True, "updates": False, "retractions": False},
        "publishable": False,
        "publish_note": "Background search only: enforcement reports are not for public alerts or recall lifecycle tracking.",
    },
    "openfda_drug_enforcement": {
        "title": "openFDA drug enforcement reports",
        "endpoint": "https://api.fda.gov/drug/enforcement.json",
        "official_portal": "https://www.fda.gov/drugs/drug-safety-and-availability/drug-recalls",
        "coverage": "FDA drug enforcement reports",
        "permitted_use": "public_record", "max_age_days": 30, "role": "background",
        "checks": {"license": True, "coverage": True, "updates": False, "retractions": False},
        "publishable": False,
        "publish_note": "Background search only: enforcement reports are not for public alerts.",
    },
}

REFERRALS = {
    "vin_lookup": {"title": "NHTSA official VIN lookup (a specific vehicle's open recalls)", "url": "https://www.nhtsa.gov/recalls"},
    "fda_recalls": {"title": "FDA recalls, market withdrawals and safety alerts (official public channel)",
                    "url": "https://www.fda.gov/safety/recalls-market-withdrawals-safety-alerts"},
    "fsis_recalls": {"title": "USDA FSIS recalls (meat, poultry and egg products)", "url": "https://www.fsis.usda.gov/recalls"},
    "nhtsa_car_seats": {"title": "NHTSA recalls search (car seats by brand, model and manufacture date)", "url": "https://www.nhtsa.gov/recalls"},
    "cpsc_recalls_page": {"title": "CPSC recalls (official notice pages)", "url": "https://www.cpsc.gov/Recalls"},
    "fda_drug_recalls": {"title": "FDA drug recalls", "url": "https://www.fda.gov/drugs/drug-safety-and-availability/drug-recalls"},
}

# Reviews of the REAL sources' terms (plan p.7: license, coverage, update and retraction processes). The fixture
# "checks" above are demo assertions about FICTIONAL data and never carry over to live mode. A live source counts
# as fit for publishing only once an operator records a review here, for example:
#   "cpsc_recalls": {"reviewed_by": "...", "reviewed_on": "YYYY-MM-DD", "license": True, "coverage": True,
#                    "updates": True, "retractions": True, "note": "..."}
# Nothing has been reviewed from the build machine (the official sites were unreachable), so every live source is
# "unreviewed": its results are labelled "unreviewed source" and no alert is sent from it.
LIVE_REVIEWS: dict = {}
REVIEW_CHECKS = ("license", "coverage", "updates", "retractions")
UNREVIEWED_LABEL = "unreviewed source"

FIXTURE_FILES = {
    "cpsc_recalls": "cpsc_recalls.json", "nhtsa_recalls": "nhtsa_recalls.json",
    "openfda_food_enforcement": "openfda_food_enforcement.json", "openfda_drug_enforcement": "openfda_drug_enforcement.json",
}


class SourceUnavailable(RuntimeError):
    """The source could not answer (network, HTTP error, bad JSON, injected failure, or a query it cannot run)."""


def live_enabled() -> bool:
    return os.environ.get("DK_LIVE_RECALLS", "") == "1"


def injected_failures() -> set:
    """DK_RECALL_FAIL=cpsc_recalls,nhtsa_recalls simulates a dead source (plan p.10: dead web page)."""
    return {s.strip() for s in os.environ.get("DK_RECALL_FAIL", "").split(",") if s.strip()}


def load_fixture(source: str) -> dict:
    return json.loads((FIXTURES / FIXTURE_FILES[source]).read_text(encoding="utf-8"))


def fixture_records(source: str) -> list:
    """The notice records of a fixture, in the order the real interface lists them."""
    body = load_fixture(source)["response"]
    return body if isinstance(body, list) else body.get("results", [])


def fixture_meta(source: str) -> dict:
    return load_fixture(source)["_fixture"]


# ---------------------------------------------------------------- URL builders (the real query parameters)

def cpsc_url(params: dict) -> str:
    """CPSC Recalls REST: format=json plus any of RecallNumber, RecallDateStart, RecallDateEnd, LastPublishDateStart,
    LastPublishDateEnd, RecallTitle, ProductName, ProductType, ProductModel, Manufacturer, UPC, Hazard, Remedy..."""
    q = {"format": "json"}
    q.update({k: v for k, v in params.items() if v})
    return REGISTRY["cpsc_recalls"]["endpoint"] + "?" + urllib.parse.urlencode(q)


def nhtsa_url(make: str, model: str, model_year: str) -> str:
    return REGISTRY["nhtsa_recalls"]["endpoint"] + "?" + urllib.parse.urlencode({"make": make, "model": model, "modelYear": model_year})


def openfda_url(source: str, terms: dict, limit: int = 100) -> str:
    """openFDA search syntax: search=field:"value"+AND+field:"value"&limit=N."""
    parts = [f'{k}:"{v}"' for k, v in terms.items() if v]
    query = "search=" + "+AND+".join(urllib.parse.quote(p, safe=':"') for p in parts) + f"&limit={limit}"
    return REGISTRY[source]["endpoint"] + "?" + query


def _http_json(url: str):
    """Live fetch. Only reached when DK_LIVE_RECALLS=1. Not tested from the build machine."""
    if not live_enabled():
        raise SourceUnavailable("live access is off (set DK_LIVE_RECALLS=1)")
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "decisionkit-recallcheck/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:   # openFDA answers 404 when nothing matches
            return None
        raise SourceUnavailable(f"HTTP {exc.code} from {urllib.parse.urlparse(url).netloc}") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        raise SourceUnavailable(f"{type(exc).__name__} reaching {urllib.parse.urlparse(url).netloc}") from None


# ---------------------------------------------------------------- queries per source

def _contains(hay: str, needle: str) -> bool:
    return needle.lower() in (hay or "").lower()


def query_cpsc(label: dict) -> dict:
    """ProductModel queries with the model, a one-character stem and a look-alike folded form; Manufacturer with the brand."""
    from .engine import fold_lookalike
    model, brand = label.get("model", ""), label.get("brand", "")
    queries = []
    if model:
        queries.append({"ProductModel": model})
        if len(model) > 4:
            queries.append({"ProductModel": model[:-1]})
        folded = fold_lookalike(model)
        if folded != model.upper():
            queries.append({"ProductModel": folded})
    if brand:
        queries.append({"Manufacturer": brand})
    if not queries:
        raise SourceUnavailable("CPSC query needs a model or a brand")
    urls = [cpsc_url(q) for q in queries]
    if live_enabled():
        seen, records = set(), []
        for u in urls:
            for r in _http_json(u) or []:
                if r.get("RecallID") not in seen:
                    seen.add(r.get("RecallID"))
                    records.append(r)
        return {"records": records, "queries": urls, "mode": "live"}
    data = load_fixture("cpsc_recalls")["response"]
    out = []
    for r in data:
        models = " ".join(p.get("Model", "") for p in r.get("Products", []))
        mfr = " ".join(m.get("Name", "") for m in r.get("Manufacturers", []))
        hit = any(("ProductModel" in q and _contains(models, q["ProductModel"])) or
                  ("Manufacturer" in q and _contains(mfr, q["Manufacturer"])) for q in queries)
        if hit:
            out.append(r)
    return {"records": out, "queries": urls, "mode": "offline_fixture"}


def query_nhtsa(make: str, model: str, years: list) -> dict:
    if not make or not model or not years:
        raise SourceUnavailable("NHTSA recallsByVehicle needs make, model and model year")
    urls = [nhtsa_url(make, model, y) for y in years]
    if live_enabled():
        records = []
        for u in urls:
            body = _http_json(u) or {}
            records += body.get("results", [])
        return {"records": records, "queries": urls, "mode": "live"}
    data = load_fixture("nhtsa_recalls")["response"]["results"]
    norm = lambda s: " ".join((s or "").upper().split())
    out = [r for r in data if norm(r["Make"]) == norm(make) and norm(r["Model"]) == norm(model) and r["ModelYear"] in years]
    return {"records": out, "queries": urls, "mode": "offline_fixture"}


def query_openfda(source: str, label: dict) -> dict:
    brand = label.get("brand", "")
    if not brand:
        raise SourceUnavailable("openFDA query needs a brand or firm name")
    terms = {"recalling_firm": brand}
    urls = [openfda_url(source, terms), openfda_url(source, {"product_description": brand})]
    if live_enabled():
        seen, records = set(), []
        for u in urls:
            for r in (_http_json(u) or {}).get("results", []):
                if r.get("recall_number") not in seen:
                    seen.add(r.get("recall_number"))
                    records.append(r)
        return {"records": records, "queries": urls, "mode": "live"}
    data = load_fixture(source)["response"]["results"]
    out = [r for r in data if _contains(r["recalling_firm"], brand) or _contains(r["product_description"], brand)]
    return {"records": out, "queries": urls, "mode": "offline_fixture"}


def fetch(source: str, label: dict, category: str) -> dict:
    """Run the source's query for this label. Raises SourceUnavailable on any failure."""
    if source in injected_failures():
        raise SourceUnavailable(f"{source} did not answer (simulated failure: DK_RECALL_FAIL)")
    if source == "cpsc_recalls":
        res = query_cpsc(label)
    elif source == "nhtsa_recalls":
        if category == "child_car_seat":
            from .engine import parse_date
            iv = parse_date(label.get("production_date", ""))
            # a seat's listed model year can trail or lead its manufacture date by a year
            if iv:
                years = sorted({str(y) for y in range(iv[0].year - 1, iv[1].year + 2)})
            else:   # no readable manufacture date: search recent model years so the result can say what is missing
                this_year = now().year
                years = [str(y) for y in range(this_year - SEAT_YEARS_BACK, this_year + 2)]
            res = query_nhtsa(label.get("brand", ""), label.get("product_name", ""), years)
        else:
            res = query_nhtsa(label.get("make", ""), label.get("model", ""), [label.get("model_year", "")] if label.get("model_year") else [])
    elif source in ("openfda_food_enforcement", "openfda_drug_enforcement"):
        res = query_openfda(source, label)
    else:
        raise SourceUnavailable(f"unknown source {source}")
    res["fetched_at"] = now_iso()
    res["notices"] = [normalize(source, r, category) for r in res["records"]]
    return res


# ---------------------------------------------------------------- normalization to one notice shape

def normalize(source: str, r: dict, category: str = "") -> dict:
    """One notice shape for the engine. Field texts are kept verbatim so quotes can be checked by character range."""
    if source == "cpsc_recalls":
        fields = {"Description": r.get("Description", ""), "Remedies[0].Name": (r.get("Remedies") or [{}])[0].get("Name", ""),
                  "Manufacturers[0].Name": (r.get("Manufacturers") or [{}])[0].get("Name", ""), "Title": r.get("Title", "")}
        model_fields = []
        for i, p in enumerate(r.get("Products", [])):
            fields[f"Products[{i}].Model"] = p.get("Model", "")
            fields[f"Products[{i}].Name"] = p.get("Name", "")
            model_fields.append(f"Products[{i}].Model")
        return {"source": source, "notice_number": r.get("RecallNumber", ""), "title": r.get("Title", ""),
                "version": r.get("LastPublishDate", ""), "published": r.get("RecallDate", ""), "notice_url": r.get("URL", ""),
                "kind": "product", "fields": fields, "model_fields": model_fields, "condition_fields": ["Description"],
                "brand_fields": ["Manufacturers[0].Name", "Title"], "product_fields": [], "remedy_field": "Remedies[0].Name",
                "digest": digest(r)}
    if source == "nhtsa_recalls":
        seat = (r.get("Component", "").upper() == "CHILD SEAT")
        fields = {k: str(r.get(k, "")) for k in ("Make", "Model", "ModelYear", "Summary", "Remedy", "Consequence", "Component", "Manufacturer")}
        return {"source": source, "notice_number": r.get("NHTSACampaignNumber", ""),
                "title": f"{r.get('ModelYear', '')} {r.get('Make', '')} {r.get('Model', '')}: {r.get('Component', '')}",
                "version": r.get("ReportReceivedDate", "") + "/" + digest(r)[7:19], "published": r.get("ReportReceivedDate", ""),
                "notice_url": "", "kind": "seat" if seat else "vehicle", "fields": fields,
                "model_fields": [], "condition_fields": ["Summary"] if seat else [], "brand_fields": ["Make", "Manufacturer"],
                "product_fields": ["Model"] if seat else [], "remedy_field": "Remedy", "digest": digest(r)}
    fields = {"product_description": r.get("product_description", ""), "code_info": r.get("code_info", ""),
              "recalling_firm": r.get("recalling_firm", ""), "reason_for_recall": r.get("reason_for_recall", "")}
    return {"source": source, "notice_number": r.get("recall_number", ""),
            "title": f"{r.get('recalling_firm', '')}: {r.get('reason_for_recall', '')}",
            "version": r.get("report_date", "") + "/" + digest(r)[7:19], "published": r.get("recall_initiation_date", ""),
            "notice_url": "", "kind": "food" if "food" in source else "drug", "fields": fields, "model_fields": [],
            "condition_fields": ["code_info"], "brand_fields": ["recalling_firm", "product_description"],
            "product_fields": ["product_description"], "upc_field": "product_description", "remedy_field": "", "digest": digest(r)}


def registration_rows() -> list:
    """What service.setup registers with core.controls.register_source."""
    rows = []
    for name, reg in REGISTRY.items():
        if live_enabled():
            version, snap = "live", now_iso()
        else:
            meta = fixture_meta(name)
            version, snap = meta["version"], meta["snapshot_at"]
        rows.append({"source": name, "version": version, "snapshot_at": snap, "max_age_days": reg["max_age_days"],
                     "coverage": reg["coverage"], "permitted_use": reg["permitted_use"]})
    return rows


def live_review(source: str) -> dict:
    """The recorded review of a real source's terms, or an all-False 'not reviewed' record."""
    rec = LIVE_REVIEWS.get(source) or {}
    checks = {k: bool(rec.get(k)) for k in REVIEW_CHECKS}
    return {"reviewed": bool(rec) and all(checks.values()), "checks": checks, "reviewed_by": rec.get("reviewed_by"),
            "reviewed_on": rec.get("reviewed_on"), "note": rec.get("note", "not reviewed: the real terms were not checked")}


def describe(source: str) -> dict:
    """Source status. Offline, the checks are the fixture's demo assertions. Live, they come only from LIVE_REVIEWS,
    so an unreviewed live source is never publishable (no alerts) and its results are labelled "unreviewed source"."""
    reg = REGISTRY[source]
    live = live_enabled()
    if live:
        rev = live_review(source)
        checks, reviewed = rev["checks"], rev["reviewed"]
        note = reg["publish_note"] if reg["role"] == "background" else (
            "Live source reviewed: " + str(rev["note"]) if reviewed else
            "Unreviewed source: license, coverage, update and retraction checks of the real interface have not been reviewed; "
            "results are labelled 'unreviewed source' and no alerts are sent.")
    else:
        checks, reviewed, note = reg["checks"], True, reg["publish_note"]
    publishable = reg["publishable"] and reviewed and all(checks.values())
    return {"source": source, "title": reg["title"], "endpoint": reg["endpoint"], "official_portal": reg["official_portal"],
            "role": reg["role"], "coverage": reg["coverage"], "publishable": publishable,
            "checks": checks, "publish_note": note, "mode": "live" if live else "offline_fixture",
            "review": ("fixture demo assertions" if not live else ("reviewed" if reviewed else UNREVIEWED_LABEL)),
            "unreviewed": live and not reviewed,
            "live_tested_from_build_machine": LIVE_TESTED, "fictional": not live,
            "fixture_version": None if live else fixture_specs.FIXTURE_VERSION}
