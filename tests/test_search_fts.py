"""FTS5 search contract tests (synthetic data, temporary suite dir)."""
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hunter_shared import bridge
from hunter_shared.common import make_bundle

HASH = "a" * 64


def bundle(producer="InfoHunter", findings=(), entities=()):
    return make_bundle(producer, list(findings), list(entities))


class SearchFtsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.dict(os.environ, {"HUNTER_SUITE_DIR": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def ids(self, query, **kwargs):
        return [row["id"] for row in bridge.search_index(query, **kwargs)]

    def seed(self):
        bridge.index_bundle(bundle(findings=[
            {"id": "a", "title": "Ransomware en el hospital",
             "summary": "Investigación del incidente con gateway.example.test",
             "severity": "high", "kind": "finding",
             "observed_at": "2026-12-01T10:00:00+00:00",
             "entity_values": ["gateway.example.test", "192.0.2.42"],
             "evidence": {"sha256": HASH, "cve": "CVE-2024-12345"}},
            {"id": "b", "title": "Hospital notes",
             "summary": "ransomware mentioned separately from the hospital wing",
             "severity": "low", "kind": "note",
             "observed_at": "2026-11-01T10:00:00+00:00"},
            {"id": "c", "title": "Gateway inventory",
             "summary": "gateway and example and test as separate words",
             "severity": "info", "kind": "inventory"},
        ], entities=[{"type": "domain", "value": "gateway.example.test",
                      "label": "Puerta principal"},
                     {"type": "ip", "value": "192.0.2.42", "label": ""}]))
        bridge.index_bundle(bundle(producer="WatchHunter", findings=[
            {"id": "w", "title": "Ransomware alert", "severity": "critical",
             "kind": "alert", "observed_at": "2026-12-10T10:00:00+00:00"}]),
            case_id="case-1", case_label="Caso sintético")

    def test_multi_term_and_accents_phrase_prefix(self):
        self.seed()
        self.assertEqual(set(self.ids("ransomware hospital")), {"a", "b"})
        self.assertEqual(self.ids("investigacion"), ["a"])  # accent folding
        self.assertEqual(self.ids("investigación"), ["a"])
        self.assertEqual(self.ids('"hospital wing"'), ["b"])  # phrase
        self.assertEqual(self.ids('"wing hospital"'), [])
        self.assertEqual(set(self.ids("ransom*")), {"a", "b", "w"})  # prefix
        self.assertEqual(self.ids("ransomware inexistente"), [])

    def test_ioc_terms_stay_adjacency_phrases(self):
        self.seed()
        self.assertEqual(self.ids("gateway.example.test"), ["a"])  # not "c"
        self.assertEqual(self.ids("192.0.2.42"), ["a"])
        self.assertEqual(self.ids("CVE-2024-12345"), ["a"])  # only in evidence
        self.assertEqual(self.ids(HASH), ["a"])  # hash only in evidence
        self.assertEqual(self.ids("sha256"), ["a"])  # evidence key
        self.assertEqual(self.ids("domain"), ["a"])  # entity type
        self.assertEqual(self.ids("puerta"), ["a"])  # entity label

    def test_ranking_snippet_and_score(self):
        bridge.index_bundle(bundle(findings=[
            {"id": "title-hit", "title": "Ransomware",
             "summary": " ".join(["filler"] * 40)},
            {"id": "body-hit", "title": "Weekly notes",
             "summary": "ransomware " + " ".join(["filler"] * 40)},
        ]))
        hits = bridge.search_index("ransomware")
        self.assertEqual([hit["id"] for hit in hits], ["title-hit", "body-hit"])
        self.assertGreater(hits[0]["score"], hits[1]["score"])
        self.assertIn("<mark>ransomware</mark>", hits[0]["snippet"])

    def test_filters_offset_count_facets(self):
        self.seed()
        self.assertEqual(self.ids("ransomware", producers=["WatchHunter"]), ["w"])
        self.assertEqual(set(self.ids("ransomware", severities=["high", "critical"])),
                         {"a", "w"})
        self.assertEqual(self.ids("ransomware", kinds=["alert"]), ["w"])
        self.assertEqual(self.ids("gateway", entity_types=["domain"]), ["a"])
        self.assertEqual(self.ids("gateway", entity_types=["hash"]), [])
        self.assertEqual(self.ids("ransomware", case_id="case-1"), ["w"])
        self.assertEqual(set(self.ids("ransomware", since="2026-12-01")), {"a", "w"})
        self.assertEqual(self.ids("ransomware", until="2026-11-30"), ["b"])
        page1 = self.ids("", producers=["InfoHunter"], limit=2)
        page2 = self.ids("", producers=["InfoHunter"], limit=2, offset=2)
        self.assertEqual(len(page1), 2)
        self.assertEqual(len(page2), 1)
        self.assertEqual(set(page1) | set(page2), {"a", "b", "c"})
        self.assertEqual(bridge.search_count("ransomware"), 3)
        facets = bridge.search_facets("ransomware")
        self.assertEqual(facets["total"], 3)
        self.assertEqual(facets["producers"], {"InfoHunter": 2, "WatchHunter": 1})
        self.assertEqual(facets["severities"]["critical"], 1)
        self.assertEqual(facets["cases"], {"case-1": 1})
        self.assertEqual(bridge.search_facets("gateway")["entity_types"],
                         {"domain": 1, "ip": 1})

    def test_empty_query_lists_all_with_score_and_snippet(self):
        self.seed()
        hits = bridge.search_index("")
        self.assertEqual(len(hits), 4)
        self.assertTrue(all("score" in hit and "snippet" in hit for hit in hits))

    def test_migration_from_pre_fts_database(self):
        # Old index: no FTS table, searchable without evidence/entity type.
        root = Path(self.tmp.name)
        db = sqlite3.connect(root / "exchange.sqlite3")
        db.execute("""CREATE TABLE search_items (
            producer TEXT NOT NULL,id TEXT NOT NULL,case_id TEXT NOT NULL,
            case_label TEXT NOT NULL,title TEXT NOT NULL,summary TEXT NOT NULL,
            source TEXT NOT NULL,source_url TEXT NOT NULL,severity TEXT NOT NULL,
            kind TEXT NOT NULL,observed_at TEXT NOT NULL,entity_values TEXT NOT NULL,
            searchable TEXT NOT NULL,body TEXT NOT NULL,updated_at TEXT NOT NULL,
            entities TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY(producer,id,case_id))""")
        body = {"id": "old", "title": "Investigación antigua",
                "evidence": {"sha256": HASH}}
        db.execute("INSERT INTO search_items VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   ("InfoHunter", "old", "", "", "Investigación antigua", "", "",
                    "", "info", "finding", "", '["gateway.example.test"]',
                    "investigación antigua gateway.example.test",
                    json.dumps(body), "2026-01-01T00:00:00+00:00",
                    json.dumps([{"type": "domain",
                                 "value": "gateway.example.test",
                                 "label": "Puerta"}])))
        db.commit()
        db.close()
        # Prior mentions stays read-only: it must not create the FTS mirror.
        self.assertEqual(
            bridge.find_prior_mentions("gateway.example.test")[0]["match"],
            "entity")
        db = sqlite3.connect(root / "exchange.sqlite3")
        self.assertIsNone(db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='search_items_fts'"
        ).fetchone())
        db.close()
        # First connect migrates: FTS populated, searchable rebuilt.
        self.assertEqual(self.ids("investigacion"), ["old"])
        self.assertEqual(self.ids(HASH), ["old"])
        self.assertEqual(self.ids("domain"), ["old"])
        # Idempotent: a second connect keeps exactly one mirror row.
        self.assertEqual(self.ids("investigacion"), ["old"])
        db = sqlite3.connect(root / "exchange.sqlite3")
        self.assertEqual(db.execute(
            "SELECT count(*) FROM search_items_fts").fetchone()[0], 1)
        db.close()

    def test_deletion_and_upsert_keep_mirror_coherent(self):
        self.seed()
        self.assertEqual(bridge.remove_search_items("InfoHunter", ids=["a"]), 1)
        self.assertEqual(self.ids("gateway.example.test"), [])
        # Re-indexing the same id replaces, never duplicates, the mirror row.
        bridge.index_bundle(bundle(findings=[
            {"id": "b", "title": "Renamed", "summary": "nothing here"}]))
        self.assertEqual(self.ids("ransomware", producers=["InfoHunter"]), [])
        self.assertEqual(self.ids("renamed"), ["b"])
        # Case deletion through upsert_cases clears CaseHunter rows (and
        # their mirror entries); other producers' rows stay, as before.
        bridge.upsert_cases([{"id": "case-1", "title": "Caso sintético"}])
        bridge.upsert_cases([])
        self.assertEqual(self.ids("ransomware", producers=["WatchHunter"]), ["w"])
        bridge.index_bundle(bundle(producer="CaseHunter", findings=[
            {"id": "f", "title": "Ransomware case finding"}]),
            case_id="case-9", case_label="Otro")
        bridge.upsert_cases([{"id": "case-9", "title": "Otro"}])
        bridge.upsert_cases([])
        self.assertEqual(self.ids("ransomware", producers=["CaseHunter"]), [])

    def test_prune_search_items(self):
        self.seed()
        self.assertEqual(
            bridge.prune_search_items("InfoHunter", keep_ids=["a", "b"]), 1)
        self.assertEqual(self.ids("inventory"), [])
        self.assertEqual(
            bridge.prune_search_items("WatchHunter",
                                      keep_keys=[("other", "case-1")]), 1)
        self.assertEqual(self.ids("alert"), [])
        with self.assertRaises(ValueError):
            bridge.prune_search_items("InfoHunter")
        with self.assertRaises(ValueError):
            bridge.prune_search_items("InfoHunter", keep_ids=[],
                                      keep_keys=[])
        self.assertEqual(bridge.prune_search_items("InfoHunter", keep_ids=[]), 2)
        self.assertEqual(bridge.search_index(""), [])

    def test_instr_fallback_without_fts5(self):
        with mock.patch.object(bridge, "_ensure_search_fts",
                               return_value=False):
            self.seed()
            self.assertEqual(set(self.ids("ransomware hospital")), {"a", "b"})
            self.assertEqual(self.ids("gateway.example.test"), ["a"])
            self.assertEqual(self.ids(HASH), ["a"])  # evidence in searchable
            hits = bridge.search_index("ransomware")
            self.assertIn("<mark>", hits[0]["snippet"])
            self.assertEqual(bridge.search_count("ransomware"), 3)
            # No accent folding in the fallback (documented limitation).
            self.assertEqual(self.ids("investigacion"), [])


if __name__ == "__main__":
    unittest.main()
