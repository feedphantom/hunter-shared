"""Bridge tests against a temporary HUNTER_SUITE_DIR (synthetic data)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hunter_shared import bridge
from hunter_shared.common import make_bundle


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.dict(os.environ, {"HUNTER_SUITE_DIR": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_suite_data_dir_honours_env(self):
        self.assertEqual(bridge.suite_data_dir(), Path(self.tmp.name).resolve())

    def test_case_queue_and_delivery_flow(self):
        bridge.upsert_cases([{"id": "case-1", "title": "Synthetic case",
                              "status": "open"}])
        self.assertEqual([c["id"] for c in bridge.list_cases()], ["case-1"])
        bundle = make_bundle("DetectionHunter", [{
            "id": "demo:1", "title": "Synthetic", "severity": "low",
            "entity_values": ["gateway.example.test"]}])
        delivery_id = bridge.queue_bundle(bundle, "case-1")
        pending = bridge.pending_deliveries()
        self.assertEqual([d["id"] for d in pending], [delivery_id])
        bridge.mark_delivery(delivery_id, "delivered")
        self.assertEqual(bridge.pending_deliveries(), [])
        self.assertEqual(bridge.deliveries("DetectionHunter")[0]["status"],
                         "delivered")

    def test_queue_rejects_unknown_case(self):
        with self.assertRaises(ValueError):
            bridge.queue_bundle(make_bundle("DetectionHunter", []), "nope")

    def test_index_search_and_prior_mentions(self):
        bundle = make_bundle("InfoHunter", [{
            "id": "demo:2", "title": "Gateway seen",
            "summary": "gateway[.]example[.]test mentioned",
            "entity_values": ["gateway.example.test"]}])
        self.assertEqual(bridge.index_bundle(bundle), 1)
        hits = bridge.search_index("gateway.example.test")
        self.assertEqual(hits[0]["producer"], "InfoHunter")
        mentions = bridge.find_prior_mentions("GATEWAY.EXAMPLE.TEST.")
        self.assertEqual(mentions[0]["match"], "entity")
        self.assertEqual(bridge.index_stats()[0]["records"], 1)
        self.assertEqual(bridge.remove_search_items("InfoHunter"), 1)
        self.assertEqual(bridge.search_index("gateway"), [])

    def test_prior_mentions_absent_index_is_empty_and_creates_nothing(self):
        self.assertEqual(bridge.find_prior_mentions("gateway.example.test"), [])
        self.assertFalse((Path(self.tmp.name) / "exchange.sqlite3").exists())

    def test_normalize_entity(self):
        self.assertEqual(bridge.normalize_entity("hxxps://Gateway[.]Example[.]Test/x"),
                         "gateway.example.test")
        self.assertEqual(bridge.normalize_entity("@Analyst"), "analyst")
        self.assertEqual(bridge.normalize_entity("192.0.2.42"), "192.0.2.42")
        self.assertEqual(bridge.normalize_entity(""), "")


if __name__ == "__main__":
    unittest.main()
