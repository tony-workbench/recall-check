"""Shared helper for the Recall Check skill scripts: an in-process client and JSON output."""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def client():
    """decisionkit.sdk.Client() in-process; falls back to Recall Check alone if another product cannot load."""
    from decisionkit.sdk import Client
    try:
        return Client()
    except (ImportError, AttributeError) as exc:      # another product missing: register Recall Check alone
        from decisionkit.core.kit import Toolkit
        import decisionkit.recallcheck.service as service
        c = Client.__new__(Client)
        c.base_url, c.kit = None, Toolkit(os.environ.get("DK_HOME")).register(service.PRODUCT)
        c.token = c.kit.anonymous()["token"]
        sys.stderr.write(f"note: only Recall Check registered ({exc})\n")
        return c


def call(c, method: str, path: str, payload: dict, purpose: str) -> dict:
    return c.kit.call(c.token, method, path, payload, purpose=purpose)


def emit(obj) -> None:
    print(json.dumps(obj, indent=2, default=str, ensure_ascii=True))


def run(fn) -> int:
    from decisionkit.core.kit import InputError
    try:
        emit(fn())
        return 0
    except InputError as exc:
        emit({"error": "input", "message": str(exc)})
        return 2
    except Exception as exc:   # report any other refusal (paused, sign-in needed) as JSON
        emit({"error": type(exc).__name__, "message": str(exc)})
        return 3
