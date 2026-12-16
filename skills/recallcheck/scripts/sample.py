#!/usr/bin/env python3
"""Run the no-sign-in sample "Which number is missing from this label?" (POST /recalls/sample)."""
from __future__ import annotations

import argparse

from _client import call, client, run


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--name", default="missing-number", choices=["missing-number", "missing-number-retake"])
    a = ap.parse_args()
    c = client()
    return run(lambda: call(c, "POST", "/recalls/sample", {"name": a.name}, "run_recall_sample"))


if __name__ == "__main__":
    raise SystemExit(main())
