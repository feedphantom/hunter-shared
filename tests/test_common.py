"""Synthetic contract tests: no network, no real indicators."""
import json
import unittest

import hunter_shared
from hunter_shared.common import load_bundle, make_bundle, safe_web_url


def bundle():
    return make_bundle(
        "DetectionHunter",
        [{"id": "demo:1", "title": "Synthetic finding",
          "summary": "Fictional gateway.example.test resolved to 192.0.2.42.",
          "severity": "high", "kind": "demo",
          "entity_values": ["gateway.example.test", "192.0.2.42"]}],
        [{"type": "domain", "value": "gateway.example.test", "label": "demo"}],
    )


class CommonTests(unittest.TestCase):
    def test_version(self):
        self.assertEqual(hunter_shared.__version__, "0.2.0")

    def test_bundle_round_trip(self):
        clean = load_bundle(json.dumps(bundle()))
        self.assertEqual(clean["schema"], "hunter.bundle/v1")
        self.assertEqual(clean["findings"][0]["severity"], "high")
        self.assertEqual(clean["entities"][0]["value"], "gateway.example.test")

    def test_rejects_bad_schema_and_severity(self):
        with self.assertRaises(ValueError):
            load_bundle('{"schema": "other", "producer": "x", "findings": []}')
        bad = bundle()
        bad["findings"][0]["severity"] = "urgent"
        with self.assertRaises(ValueError):
            load_bundle(json.dumps(bad))

    def test_rejects_credentialed_source_url(self):
        bad = bundle()
        bad["findings"][0]["source_url"] = "https://user:pass@example.test/"
        with self.assertRaises(ValueError):
            load_bundle(json.dumps(bad))

    def test_safe_web_url(self):
        self.assertEqual(safe_web_url("https://example.test/a"),
                         "https://example.test/a")
        for value in ("javascript:alert(1)", "https://user@example.test/",
                      "not a url", "", None, 42):
            self.assertEqual(safe_web_url(value), "")

    def test_suite_apps_cover_seven_tools(self):
        names = [name for name, _ in hunter_shared.SUITE_APPS]
        self.assertEqual(names, ["HunterSuite", "APTHunter", "InfoHunter",
                                 "WatchHunter", "DetectionHunter",
                                 "CaseHunter", "ReverseHunter"])


if __name__ == "__main__":
    unittest.main()
