"""Demo label images (fictional) for the simulated recognizer.

Each sample becomes a PNG built with core.simocr.make_png. The PNG carries the text a recognizer would return
and boxes with per-character confidence, so the page can draw the recognition boxes over the image and
highlight low-confidence characters. Nothing here reads pixels: the recognition is simulated and labeled so.
"""
from __future__ import annotations

FIELD_LABELS = {
    "brand": "Brand", "product_name": "Product", "model": "Model", "serial": "Serial number", "lot": "Lot",
    "production_date": "Production date", "best_by": "Best by", "upc": "UPC", "make": "Make", "model_year": "Model year",
    "vin": "VIN",
}

LOW_CONFIDENCE = 0.80


def _chars(text: str, low: dict | None = None, base: float = 0.97) -> list:
    low = low or {}
    return [{"c": c, "conf": low.get(i, base)} for i, c in enumerate(text)]


def _box(field: str, text: str, x: int, y: int, w: int = 150, h: int = 22, low: dict | None = None, unreadable: bool = False) -> dict:
    return {"field": field, "label": FIELD_LABELS[field], "text": "" if unreadable else text,
            "x": x, "y": y, "w": w, "h": h,
            "chars": [] if unreadable else _chars(text, low),
            "status": "unreadable" if unreadable else "read"}


SAMPLES = {
    "missing-number": dict(
        title="Stroller label with an unreadable lot code (fictional)", category="child_product",
        boxes=[_box("brand", "Pebblecart", 20, 20), _box("model", "PB-310", 20, 60), _box("lot", "", 20, 100, unreadable=True)]),
    "missing-number-retake": dict(
        title="Stroller label, lot code area retaken (fictional)", category="child_product",
        boxes=[_box("brand", "Pebblecart", 20, 20), _box("model", "PB-310", 20, 60), _box("lot", "2309", 20, 100, low={3: 0.88})]),
    "look-alike": dict(
        title="Crib mobile label where the model reads KX-2OO (fictional)", category="child_product",
        boxes=[_box("brand", "Kitewing", 20, 20), _box("model", "KX-2OO", 20, 60, low={4: 0.52, 5: 0.49}),
               _box("serial", "104233", 20, 100, low={0: 0.71})]),
    "child-seat": dict(
        title="Child car seat label (fictional)", category="child_car_seat",
        boxes=[_box("brand", "Tandem Nest", 20, 20), _box("product_name", "Orbit 3", 20, 55),
               _box("model", "TS-0420", 20, 90), _box("production_date", "2026-03-14", 20, 125)]),
    "coffee-machine": dict(
        title="Coffee machine nameplate with a smudged lot code (fictional)", category="consumer_product",
        boxes=[_box("brand", "Brewlane", 20, 20), _box("model", "CM-4410", 20, 60), _box("lot", "", 20, 100, unreadable=True)]),
    "coffee-machine-retake": dict(
        title="Coffee machine nameplate, lot code retaken (fictional)", category="consumer_product",
        boxes=[_box("brand", "Brewlane", 20, 20), _box("model", "CM-4410", 20, 60), _box("lot", "B2604", 20, 100, low={1: 0.84})]),
    "vehicle": dict(
        title="Vehicle door-jamb label (fictional)", category="vehicle",
        boxes=[_box("make", "FICTORA", 20, 20), _box("model", "VELA", 20, 55), _box("model_year", "2024", 20, 90),
               _box("vin", "FICTDEMO000000001", 20, 125, w=220)]),
    "food": dict(
        title="Snack bag code panel (fictional)", category="food",
        boxes=[_box("brand", "Hollow Creek", 20, 15), _box("product_name", "Oat Bites", 20, 45), _box("lot", "26021", 20, 75),
               _box("best_by", "06/30/2027", 20, 105), _box("upc", "0 12345 67890 5", 20, 135, w=190)]),
}


# Fictional sample for the organization batch check (POST /recalls/batch with sample: true). One item per state.
BATCH_SAMPLE = [
    {"ref": "shelf-A1 stroller", "category": "child_product", "identifiers": {"brand": "Pebblecart", "model": "PB-310", "lot": "2309"}},
    {"ref": "shelf-A2 stroller", "category": "child_product", "identifiers": {"brand": "Pebblecart", "model": "PB-310", "lot": "2401"}},
    {"ref": "shelf-B1 crib mobile", "category": "child_product", "identifiers": {"brand": "Kitewing", "model": "KX-2000", "serial": "104233"}},
    {"ref": "kitchen espresso machine", "category": "consumer_product", "identifiers": {"brand": "Brewlane", "model": "CM-4410"}},
    {"ref": "fleet car 7", "category": "vehicle", "identifiers": {"make": "Fictora", "model": "Vela", "model_year": "2024"}},
    {"ref": "pantry snack bag", "category": "food", "identifiers": {"brand": "Hollow Creek", "product_name": "Oat Bites", "lot": "26021"}},
    {"ref": "lobby cosmetic", "category": "cosmetic", "identifiers": {"brand": "Nobrand", "model": "ZZ-9"}},
]


def recognized_text(boxes: list) -> str:
    return "\n".join(f"{b['label']}: {b['text']}" for b in boxes)
