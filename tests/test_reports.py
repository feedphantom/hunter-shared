"""Report rendering: escaping, TLP marking, synthetic data only."""
import unittest

from hunter_shared.common import make_bundle
from hunter_shared.reports import (
    bundle_html, bundle_markdown, findings_csv, normalize_tlp, severity_counts,
)


def bundle():
    return make_bundle("ReverseHunter", [
        {"id": "demo:low", "title": "Low <script>alert(1)</script>",
         "severity": "low", "entity_values": ["sample.example.test"]},
        {"id": "demo:high", "title": "High synthetic", "severity": "high",
         "summary": "Fictional.", "source": "demo",
         "source_url": "https://example.test/report"},
    ], [{"type": "domain", "value": "sample.example.test"}])


class ReportTests(unittest.TestCase):
    def test_tlp_normalization(self):
        self.assertEqual(normalize_tlp("tlp:red"), "RED")
        self.assertEqual(normalize_tlp("amber+strict"), "AMBER+STRICT")
        self.assertEqual(normalize_tlp("nonsense"), "AMBER")
        self.assertEqual(normalize_tlp(None), "AMBER")

    def test_html_escapes_and_marks_tlp(self):
        page = bundle_html(bundle(), tlp="GREEN", language="en")
        self.assertIn("TLP:GREEN", page)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("establishes identity or attribution", page)
        # Severity order: high before low.
        self.assertLess(page.index("High synthetic"), page.index("Low "))

    def test_markdown_and_csv(self):
        md = bundle_markdown(bundle(), language="en")
        self.assertIn("**TLP:AMBER —", md)
        self.assertIn("## Findings", md)
        rows = findings_csv(bundle(), tlp="RED").decode("utf-8-sig").splitlines()
        self.assertTrue(rows[0].startswith("tlp,producer,id"))
        self.assertIn("TLP:RED,ReverseHunter,demo:high", rows[1])

    def test_csv_formula_injection_guard(self):
        evil = make_bundle("WatchHunter", [
            {"id": "demo:evil", "title": "=cmd|' /C calc'!A0",
             "severity": "info"}])
        rows = findings_csv(evil).decode("utf-8-sig").splitlines()
        self.assertIn("'=cmd", rows[1])

    def test_severity_counts(self):
        counts = severity_counts(bundle())
        self.assertEqual(counts["high"], 1)
        self.assertEqual(counts["low"], 1)
        self.assertEqual(counts["critical"], 0)

    def test_empty_bundle(self):
        page = bundle_html(make_bundle("WatchHunter", []), language="en")
        self.assertIn("No findings.", page)


if __name__ == "__main__":
    unittest.main()
