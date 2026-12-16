#!/usr/bin/env python3
"""Read a demo label image (simulated recognition): boxes, values and low-confidence characters."""
from __future__ import annotations

import argparse
import base64

from _client import call, client, run


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--sample", help="missing-number, look-alike, child-seat, vehicle, food, coffee-machine, ...")
    g.add_argument("--image", help="path to a demo PNG made by decisionkit.core.simocr")
    a = ap.parse_args()
    if a.sample:
        body = {"sample": a.sample}
    else:
        with open(a.image, "rb") as fh:
            body = {"image_base64": base64.b64encode(fh.read()).decode(), "filename": a.image.rsplit("/", 1)[-1]}
    c = client()
    return run(lambda: call(c, "POST", "/recalls/recognize", body, "recognize_label"))


if __name__ == "__main__":
    raise SystemExit(main())
