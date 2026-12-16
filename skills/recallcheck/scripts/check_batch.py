#!/usr/bin/env python3
"""Check many labels at once (POST /recalls/batch, purpose check_recalls_batch). Nothing is saved unless --save."""
from __future__ import annotations

import argparse
import json

from _client import call, client, run


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--file", help="JSON file: a list of {ref, category, identifiers} or {\"items\": [...]}")
    ap.add_argument("--sample", action="store_true", help="the fictional sample batch")
    ap.add_argument("--save", action="store_true", help="save every item (needs a signed-in session)")
    a = ap.parse_args()
    if bool(a.file) == bool(a.sample):
        ap.error("give exactly one of --file or --sample")
    body = {"sample": True} if a.sample else {}
    if a.file:
        with open(a.file, encoding="utf-8") as fh:
            data = json.load(fh)
        body["items"] = data.get("items") if isinstance(data, dict) else data
    if a.save:
        body["save"] = True
    c = client()
    return run(lambda: call(c, "POST", "/recalls/batch", body, "check_recalls_batch"))


if __name__ == "__main__":
    raise SystemExit(main())
