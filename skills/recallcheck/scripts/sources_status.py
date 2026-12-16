#!/usr/bin/env python3
"""List the recall sources, their snapshot time, freshness and whether they may drive alerts."""
from __future__ import annotations

from _client import call, client, run


def main() -> int:
    c = client()
    return run(lambda: call(c, "GET", "/recalls/sources", {}, "recall_sources_status"))


if __name__ == "__main__":
    raise SystemExit(main())
