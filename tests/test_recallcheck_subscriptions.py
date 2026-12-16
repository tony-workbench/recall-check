"""Recall Check saved items and alerts: sign-in, dedup by notice number and version, retractions, publishable flag,
unsubscribe, corrections and deletion (with image, alerts and to-dos)."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from unittest import mock

import decisionkit.recallcheck.service as svc
from decisionkit.core import reminders
from decisionkit.core.ids import pin_clock
from decisionkit.core.kit import InputError, NeedsSignIn, Toolkit
from decisionkit.recallcheck import fixture_specs, sources, subscriptions
from decisionkit.recallcheck.build_fixtures import update_record

UPD = {u["key"]: u for u in fixture_specs.INGEST_UPDATES}


def base_record(source, number):
    for r in sources.fixture_records(source):
        if sources.normalize(source, r)["notice_number"] == number:
            return r
    raise AssertionError(number)


class Subs(unittest.TestCase):
    def setUp(self):
        pin_clock(fixture_specs.DEMO_CLOCK)
        self.env = mock.patch.dict(os.environ, {"DK_RECALL_FAIL": "", "DK_LIVE_RECALLS": ""})
        self.env.start()
        self.tmp = tempfile.mkdtemp()
        self.kit = Toolkit(self.tmp)
        self.kit.register(svc.PRODUCT)
        self.tok = self.kit.sign_in(self.kit.anonymous()["token"], "subscriber")["token"]
        self.ws = self.kit.session(self.tok)["workspace_id"]

    def tearDown(self):
        self.env.stop()
        pin_clock(None)
        self.kit.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, method, path, payload, purpose, token=None):
        return self.kit.call(token or self.tok, method, path, payload, purpose=purpose)

    def save(self, ids, alerts, category="child_product", **extra):
        return self.call("POST", "/recalls/items", {"category": category, "identifiers": ids, "alerts": alerts, **extra}, "save_recall_item")

    def ingest(self, source, record, action):
        return self.call("POST", "/recalls/notices/ingest", {"source": source, "record": record, "action": action}, "ingest_recall_notice")

    def test_needs_sign_in(self):
        anon = self.kit.anonymous()["token"]
        with self.assertRaises(NeedsSignIn):
            self.call("POST", "/recalls/items", {"category": "child_product", "identifiers": {"model": "PB-310"}, "alerts": []},
                      "save_recall_item", token=anon)

    def test_alert_choice_is_explicit(self):
        with self.assertRaises(InputError):
            self.call("POST", "/recalls/items", {"category": "child_product", "identifiers": {"model": "PB-310"}}, "save_recall_item")
        with self.assertRaises(InputError):
            self.save({"model": "PB-310"}, ["everything"])

    def test_update_alert_deduplicated_by_number_and_version(self):
        item = self.save({"brand": "Pebblecart", "model": "PB-310", "lot": "2313"}, ["notice_update"])
        src, rec = update_record(UPD["U1"])
        first = self.ingest(src, rec, "update")
        self.assertEqual((first["alerts"], first["duplicates"]), (1, 0))
        again = self.ingest(src, rec, "update")
        self.assertEqual((again["alerts"], again["duplicates"]), (0, 1))
        items = self.call("GET", "/recalls/items", {}, "list_recall_items")["items"]
        self.assertEqual(len(items[0]["alert_history"]), 1)
        self.assertEqual(items[0]["alert_history"][0]["version"], first["version"])
        todos = reminders.todos(self.kit.db, self.ws)["today"]
        self.assertTrue(any(t["dedup_key"] == f"recallcheck:alert:{first['notice_number']}:{item['item_id']}" for t in todos))

    def test_item_outside_the_notice_gets_no_alert(self):
        self.save({"brand": "Pebblecart", "model": "PB-310", "lot": "2399"}, ["notice_update"])
        src, rec = update_record(UPD["U1"])
        self.assertEqual(self.ingest(src, rec, "update")["alerts"], 0)

    def test_retraction_reaches_only_alerted_items(self):
        self.save({"brand": "Brewlane", "model": "CM-4410", "lot": "B2604"}, ["new_notice", "retraction"], category="consumer_product")
        self.save({"brand": "Brewlane", "model": "CM-4410", "lot": "B2999"}, ["new_notice", "retraction"], category="consumer_product")
        new = self.ingest("cpsc_recalls", base_record("cpsc_recalls", "FICT-CPSC-26P-009"), "new")
        self.assertEqual(new["alerts"], 1)
        src, rec = update_record(UPD["U2"])
        out = self.ingest(src, rec, "retraction")
        self.assertEqual(out["alerts"], 1)
        hist = [a for it in self.call("GET", "/recalls/items", {}, "list_recall_items")["items"] for a in it["alert_history"]]
        self.assertEqual(sorted(a["action"] for a in hist), ["new", "retraction"])

    def test_background_source_never_alerts(self):
        self.save({"brand": "Hollow Creek", "product_name": "Oat Bites", "lot": "26021"}, ["new_notice", "notice_update"], category="food")
        src, rec = update_record(UPD["U3"])
        out = self.ingest(src, rec, "update")
        self.assertFalse(out["publishable"])
        self.assertEqual(out["alerts"], 0)
        self.assertIn("Background", out["reason"])

    def test_unsubscribe(self):
        item = self.save({"brand": "Pebblecart", "model": "PB-310", "lot": "2313"}, ["notice_update"])
        off = self.call("POST", "/recalls/alerts", {"item_id": item["item_id"], "alerts": []}, "set_recall_alerts")
        self.assertFalse(off["subscribed"])
        src, rec = update_record(UPD["U1"])
        self.assertEqual(self.ingest(src, rec, "update")["alerts"], 0)

    def test_correction_keeps_history(self):
        item = self.save({"brand": "Pebblecart", "model": "PB-310", "lot": "2399"}, ["notice_update"])
        out = self.call("POST", "/recalls/items/correct", {"item_id": item["item_id"], "identifiers": {"lot": "2313"}}, "correct_recall_item")
        self.assertEqual(out["changes"], [{"field": "lot", "before": "2399", "after": "2313"}])
        src, rec = update_record(UPD["U1"])
        self.assertEqual(self.ingest(src, rec, "update")["alerts"], 1)
        items = self.call("GET", "/recalls/items", {}, "list_recall_items")["items"]
        self.assertEqual(len(items[0]["history"]), 1)

    def test_delete_removes_image_alerts_and_todos(self):
        rec = self.call("POST", "/recalls/recognize", {"sample": "missing-number-retake"}, "recognize_label")
        image = rec["data"]["image_ref"]
        ids = {k: {"value": f["value"], "source": "recognized", "confirmed": True, "image_ref": image}
               for k, f in rec["data"]["fields"].items() if f["value"]}
        res = self.call("POST", "/recalls/check", {"category": "child_product", "identifiers": ids}, "check_recalls")
        self.assertEqual(res["status"], "matches")
        ids["lot"]["value"] = "2313"
        item = self.save(ids, ["notice_update"], result_id=res["result_id"])
        src, r = update_record(UPD["U1"])
        self.assertEqual(self.ingest(src, r, "update")["alerts"], 1)
        self.assertTrue(self.kit.db.one("SELECT COUNT(*) AS n FROM blobs WHERE blob_id=?", (image,))["n"])
        out = self.call("POST", "/recalls/items/delete", {"item_id": item["item_id"]}, "delete_recall_item")
        self.assertTrue(out["deleted"])
        self.assertIn(image, out["images"])
        self.assertEqual(self.call("GET", "/recalls/items", {}, "list_recall_items")["items"], [])
        self.assertEqual(self.kit.db.one("SELECT COUNT(*) AS n FROM blobs WHERE blob_id=?", (image,))["n"], 0)
        left = [t for t in reminders.todos(self.kit.db, self.ws)["today"] if t["product"] == "recallcheck"]
        self.assertEqual(left, [])
        with self.assertRaises(PermissionError):
            self.call("POST", "/recalls/items/delete", {"item_id": item["item_id"]}, "delete_recall_item")

    def test_other_workspace_is_isolated(self):
        item = self.save({"brand": "Pebblecart", "model": "PB-310", "lot": "2313"}, ["notice_update"])
        other = self.kit.sign_in(self.kit.anonymous()["token"], "other")["token"]
        with self.assertRaises(PermissionError):
            self.call("POST", "/recalls/items/delete", {"item_id": item["item_id"]}, "delete_recall_item", token=other)

    def test_operator_fan_out_all_workspaces(self):
        self.save({"brand": "Pebblecart", "model": "PB-310", "lot": "2313"}, ["notice_update"])
        src, rec = update_record(UPD["U1"])
        out = subscriptions.fan_out(self.kit.db, None, src, rec, "update")
        self.assertEqual(out["alerts"], 1)


if __name__ == "__main__":
    unittest.main()
