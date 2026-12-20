"""Local, durable interchange and search index for independently installed apps.

Standard-library only; Streamlit rendering helpers live in
``hunter_shared.ui``. Prior-mentions is a read-only local lookup: it
does not establish identity or attribution.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import sqlite3
import uuid

from .common import load_bundle, safe_web_url, utc_now


def suite_data_dir() -> Path:
    """Directory holding the shared exchange/search index.

    ``HUNTER_SUITE_DIR`` wins. Otherwise the historical layout is kept:
    a ``HunterSuite`` checkout next to the current tool (or the current
    directory itself) holds ``data/``. When no such checkout exists --
    e.g. the package installed standalone -- a per-user data directory
    is used instead of guessing from the package location, which no
    longer sits inside a tool checkout once installed.
    """
    configured = os.environ.get("HUNTER_SUITE_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    cwd = Path.cwd().resolve()
    if cwd.name == "HunterSuite":
        return cwd / "data"
    sibling = cwd.parent / "HunterSuite"
    if sibling.is_dir():
        return sibling / "data"
    # Legacy vendored layout: this file inside a tool checkout.
    root = Path(__file__).resolve().parent
    if root.name == "HunterSuite":
        return root / "data"
    if (root.parent / "HunterSuite").is_dir():
        return root.parent / "HunterSuite" / "data"
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "hunter-suite" / "data"


@contextmanager
def connect():
    root = suite_data_dir()
    root.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(root / "exchange.sqlite3", timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
          CREATE TABLE IF NOT EXISTS cases (
            id TEXT PRIMARY KEY,title TEXT NOT NULL,status TEXT NOT NULL,
            priority TEXT NOT NULL,updated_at TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS deliveries (
            id TEXT PRIMARY KEY,case_id TEXT NOT NULL,producer TEXT NOT NULL,
            bundle TEXT NOT NULL,status TEXT NOT NULL,detail TEXT NOT NULL,
            created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
          CREATE INDEX IF NOT EXISTS pending_deliveries ON deliveries(status,created_at);
          CREATE TABLE IF NOT EXISTS search_items (
            producer TEXT NOT NULL,id TEXT NOT NULL,case_id TEXT NOT NULL,
            case_label TEXT NOT NULL,title TEXT NOT NULL,summary TEXT NOT NULL,
            source TEXT NOT NULL,source_url TEXT NOT NULL,severity TEXT NOT NULL,
            kind TEXT NOT NULL,observed_at TEXT NOT NULL,entity_values TEXT NOT NULL,
            searchable TEXT NOT NULL,body TEXT NOT NULL,updated_at TEXT NOT NULL,
            PRIMARY KEY(producer,id,case_id));
        """)
        columns={row[1] for row in db.execute("PRAGMA table_info(search_items)")}
        if "entities" not in columns:
            try: db.execute("ALTER TABLE search_items ADD COLUMN entities TEXT NOT NULL DEFAULT '[]'")
            except sqlite3.OperationalError as error:
                if "duplicate column" not in str(error).lower(): raise
        _ensure_search_fts(db)
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def upsert_cases(cases: list[dict]) -> None:
    """Synchronize the complete CaseHunter case directory, including deletions."""
    if not isinstance(cases, list):
        raise ValueError("cases must be the full list of case records")
    prepared = []
    for case in cases:
        if not isinstance(case, dict) or not case.get("id") or not case.get("title"):
            raise ValueError("Invalid case directory entry")
        prepared.append((str(case["id"]), str(case["title"]), str(case.get("status", "open")),
                         str(case.get("priority", "medium")), str(case.get("updated_at", utc_now()))))
    with connect() as db:
        previous = {row[0] for row in db.execute("SELECT id FROM cases")}
        current = {row[0] for row in prepared}
        db.executemany("INSERT INTO cases VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,status=excluded.status,priority=excluded.priority,updated_at=excluded.updated_at", prepared)
        for case_id in previous - current:
            db.execute("DELETE FROM cases WHERE id=?", (case_id,))
            db.execute("DELETE FROM search_items WHERE producer='CaseHunter' AND case_id=?", (case_id,))


def list_cases(include_closed: bool = False) -> list[dict]:
    with connect() as db:
        return [dict(row) for row in db.execute("SELECT * FROM cases" + ("" if include_closed else " WHERE status!='closed'") + " ORDER BY title,id")]


def queue_bundle(bundle: dict, case_id: str) -> str:
    clean = load_bundle(json.dumps(bundle, ensure_ascii=False, allow_nan=False))
    with connect() as db:
        case = db.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
        if not case or case["status"] == "closed":
            raise ValueError("Selecciona un expediente abierto / Select an open case")
        delivery_id = uuid.uuid4().hex
        now = utc_now()
        db.execute("INSERT INTO deliveries VALUES(?,?,?,?,?,?,?,?)", (delivery_id, case_id, clean["producer"],
                   json.dumps(clean, ensure_ascii=False), "pending", "", now, now))
    index_bundle(clean)
    return delivery_id


def pending_deliveries() -> list[dict]:
    with connect() as db:
        rows = [dict(row) for row in db.execute("SELECT * FROM deliveries WHERE status='pending' ORDER BY created_at,id LIMIT 100")]
    ready = []
    for row in rows:
        try:
            row["bundle"] = load_bundle(row["bundle"])
            ready.append(row)
        except ValueError as error:
            mark_delivery(row["id"], "error", str(error))
    return ready


def mark_delivery(delivery_id: str, status: str = "delivered", detail: str = "") -> None:
    if status not in {"delivered", "error", "pending"}:
        raise ValueError("Invalid delivery status")
    with connect() as db:
        db.execute("UPDATE deliveries SET status=?,detail=?,updated_at=? WHERE id=?",
                   (status, str(detail)[:2000], utc_now(), delivery_id))


def deliveries(producer: str = "", limit: int = 30) -> list[dict]:
    with connect() as db:
        query = "SELECT id,case_id,producer,status,detail,created_at,updated_at FROM deliveries"
        params = []
        if producer:
            query += " WHERE producer=?"
            params.append(producer)
        return [dict(row) for row in db.execute(query + " ORDER BY created_at DESC LIMIT ?", (*params, min(max(int(limit), 1), 200)))]


def index_bundle(bundle: dict, case_id: str = "", case_label: str = "") -> int:
    clean = load_bundle(json.dumps(bundle, ensure_ascii=False, allow_nan=False))
    findings = list(clean["findings"])
    if isinstance(clean.get("case"), dict):
        case = clean["case"]
        case_id = case_id or str(case.get("id", ""))
        case_label = case_label or str(case.get("title", ""))
        findings.append({"id": "case:" + case_id, "title": case_label,
                         "summary": str(case.get("description", "")), "kind": "case"})
    for note in clean.get("notes", []) if isinstance(clean.get("notes", []), list) else []:
        if isinstance(note, dict):
            findings.append({"id": "note:" + str(note.get("id", hashlib.sha256(str(note).encode()).hexdigest())),
                             "title": "Nota / Note", "summary": str(note.get("body", "")), "kind": "note",
                             "observed_at": str(note.get("created_at", ""))})
    if clean["producer"]=="CaseHunter":
        referenced={str(value).casefold() for item in clean["findings"] for value in item.get("entity_values",[])}
        for entity in clean.get("entities",[]):
            if entity["value"].casefold() in referenced: continue
            identifier=hashlib.sha256((entity["type"]+"\0"+entity["value"]).encode()).hexdigest()
            findings.append({"id":"entity:"+identifier,"title":entity["value"],"summary":entity.get("label", ""),
                             "kind":"entity-reference","source":"CaseHunter","entity_values":[entity["value"]],
                             "evidence":{"entity_type":entity["type"],"scope":"Analyst-recorded entity; not an attribution"}})
    now = utc_now()
    with connect() as db:
        for row in findings:
            values = row.get("entity_values", [])
            value_set={str(value).casefold() for value in values}
            typed_entities=[entity for entity in clean.get("entities",[]) if entity["value"].casefold() in value_set]
            searchable = _searchable_text(row.get("title", ""), row.get("summary", ""),
                row.get("source", ""), row.get("kind", ""), case_label, values,
                typed_entities, row.get("evidence", {}))
            db.execute("""INSERT INTO search_items(producer,id,case_id,case_label,title,summary,source,source_url,severity,kind,observed_at,entity_values,searchable,body,updated_at,entities) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(producer,id,case_id) DO UPDATE SET case_label=excluded.case_label,
                title=excluded.title,summary=excluded.summary,source=excluded.source,
                source_url=excluded.source_url,severity=excluded.severity,kind=excluded.kind,
                observed_at=excluded.observed_at,entity_values=excluded.entity_values,
                searchable=excluded.searchable,body=excluded.body,updated_at=excluded.updated_at,entities=excluded.entities""", (
                clean["producer"], row["id"], case_id, case_label, str(row.get("title", "")),
                str(row.get("summary", "")), str(row.get("source", "")), safe_web_url(row.get("source_url", "")),
                str(row.get("severity", "info")), str(row.get("kind", "")), str(row.get("observed_at", "")),
                json.dumps(values, ensure_ascii=False), searchable, json.dumps(row, ensure_ascii=False), now,
                json.dumps(typed_entities,ensure_ascii=False)))
    return len(findings)


# --- Full-text search (FTS5) -------------------------------------------------
# ``search_items_fts`` mirrors ``search_items`` by rowid: title (BM25 weight
# 10), entity values/types/labels (5) and the casefolded ``searchable`` text
# (1). Triggers keep the mirror coherent for every writer of search_items
# (index_bundle upserts, remove_search_items, upsert_cases deletions), so no
# caller has to sync it by hand. When the system SQLite lacks FTS5 the
# mirror is skipped and search falls back to ``instr`` substring matching.

def _evidence_text(evidence: object, *, max_chars: int = 2000,
                   max_items: int = 50, max_value: int = 200) -> str:
    """Bounded flattening of evidence keys/values for the search text."""
    parts: list[str] = []
    total = 0
    stack: list[object] = [evidence]
    while stack and len(parts) < max_items and total < max_chars:
        item = stack.pop()
        if isinstance(item, dict):
            for key, value in item.items():
                stack.append(value)
                stack.append(str(key))
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
        elif isinstance(item, (str, int, float, bool)) and str(item):
            text = str(item)[:max_value]
            parts.append(text)
            total += len(text) + 1
    return " ".join(parts)[:max_chars]


def _searchable_text(title: object, summary: object, source: object,
                     kind: object, case_label: object, values: list,
                     typed_entities: list, evidence: object) -> str:
    """Casefolded search text: finding fields + entity type/label/value +
    bounded evidence keys/values (never the whole body)."""
    entity_text = " ".join(
        f"{entity.get('type', '')} {entity.get('label', '')} {entity.get('value', '')}"
        for entity in typed_entities if isinstance(entity, dict))
    return " ".join([str(title or ""), str(summary or ""), str(source or ""),
                     str(kind or ""), str(case_label or ""),
                     " ".join(map(str, values)), entity_text,
                     _evidence_text(evidence)]).casefold()


def _fts_available(db) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                      "AND name='search_items_fts'").fetchone() is not None


def _ensure_search_fts(db) -> bool:
    """Create/populate the FTS5 mirror idempotently; False without FTS5.

    On first creation the ``searchable`` text of existing rows is rebuilt
    (entity type/label + evidence included) so old indexes gain the new
    coverage without a manual refresh; the UPDATE triggers fill the mirror.
    Later connects only repair missing/orphan mirror rows.
    """
    existed = _fts_available(db)
    try:
        db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS search_items_fts USING "
                   "fts5(title, entities, searchable, "
                   "tokenize='unicode61 remove_diacritics 2')")
    except sqlite3.Error:
        return False
    db.executescript("""
      CREATE TRIGGER IF NOT EXISTS search_items_fts_insert
      AFTER INSERT ON search_items BEGIN
        INSERT INTO search_items_fts(rowid,title,entities,searchable)
        VALUES(NEW.rowid, NEW.title,
               NEW.entity_values || ' ' || NEW.entities, NEW.searchable);
      END;
      CREATE TRIGGER IF NOT EXISTS search_items_fts_update
      AFTER UPDATE OF title,entity_values,entities,searchable ON search_items BEGIN
        DELETE FROM search_items_fts WHERE rowid=OLD.rowid;
        INSERT INTO search_items_fts(rowid,title,entities,searchable)
        VALUES(NEW.rowid, NEW.title,
               NEW.entity_values || ' ' || NEW.entities, NEW.searchable);
      END;
      CREATE TRIGGER IF NOT EXISTS search_items_fts_delete
      AFTER DELETE ON search_items BEGIN
        DELETE FROM search_items_fts WHERE rowid=OLD.rowid;
      END;
    """)
    if not existed:
        rows = db.execute("SELECT rowid,title,summary,source,kind,case_label,"
                          "entity_values,entities,body FROM search_items").fetchall()
        for row in rows:
            try:
                body = json.loads(row["body"])
            except (ValueError, TypeError):
                body = {}
            searchable = _searchable_text(
                row["title"], row["summary"], row["source"], row["kind"],
                row["case_label"], _json_list(row["entity_values"]),
                _json_list(row["entities"]),
                body.get("evidence", {}) if isinstance(body, dict) else {})
            db.execute("UPDATE search_items SET searchable=? WHERE rowid=?",
                       (searchable, row["rowid"]))
    db.execute("INSERT INTO search_items_fts(rowid,title,entities,searchable) "
               "SELECT rowid,title,entity_values || ' ' || entities,searchable "
               "FROM search_items WHERE rowid NOT IN "
               "(SELECT rowid FROM search_items_fts)")
    db.execute("DELETE FROM search_items_fts WHERE rowid NOT IN "
               "(SELECT rowid FROM search_items)")
    return True


_QUERY_PART = re.compile(r'"([^"]*)"(\*)?|(\S+)')
_QUERY_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)


def _parse_query(query: str) -> list[dict]:
    """Split a user query into AND parts: terms, "phrases" and prefix*.

    Each part keeps its word tokens (domains/IPs/CVEs/hashes split on
    punctuation, matching how unicode61 indexed them) and the raw text for
    the instr fallback. FTS5 operators typed by the user (AND/OR/NEAR,
    column filters, parentheses) are treated as literal terms, never as
    query syntax.
    """
    parts = []
    for match in _QUERY_PART.finditer(query):
        phrase, phrase_prefix, term = match.groups()
        if phrase is not None:
            raw, prefix = phrase, bool(phrase_prefix)
        else:
            raw = term
            prefix = len(term) > 1 and term.endswith("*")
            if prefix:
                raw = term.rstrip("*")
        tokens = _QUERY_TOKEN.findall(raw.casefold())
        if tokens:
            parts.append({"tokens": tokens, "prefix": prefix, "raw": raw})
    return parts


def _fts_match(parts: list[dict]) -> str:
    """Safe FTS5 MATCH expression: every part a quoted phrase, AND-joined.

    A multi-token part (``gateway.example.test``, ``CVE-2024-12345``) stays
    an adjacency phrase, so it cannot match its tokens scattered across a
    document; a trailing ``*`` prefixes the last token.
    """
    clauses = []
    for part in parts:
        clause = '"' + " ".join(part["tokens"]) + '"'
        if part["prefix"]:
            clause += "*"
        clauses.append(clause)
    return " AND ".join(clauses)


def _in_clause(column: str, values) -> tuple[str, list]:
    cleaned = list(dict.fromkeys(str(value) for value in values or []))
    if not cleaned:
        return "", []
    return (f"{column} IN (" + ",".join("?" for _ in cleaned) + ")", cleaned)


def _filter_clauses(producers, severities, kinds, entity_types, case_id,
                    since, until) -> tuple[list[str], list]:
    clauses: list[str] = []
    params: list = []
    for column, values in (("s.producer", producers),
                           ("s.severity", severities), ("s.kind", kinds)):
        clause, clause_params = _in_clause(column, values)
        if clause:
            clauses.append(clause)
            params.extend(clause_params)
    types = list(dict.fromkeys(str(value) for value in entity_types or []))
    if types:
        # Typed entities live in s.entities; CaseHunter entity references
        # also record evidence.entity_type in the body.
        alternatives = []
        for entity_type in types:
            alternatives.append("(instr(s.entities,?)>0 OR instr(s.body,?)>0)")
            params.append('"type": ' + json.dumps(entity_type, ensure_ascii=False))
            params.append('"entity_type": ' + json.dumps(entity_type, ensure_ascii=False))
        clauses.append("(" + " OR ".join(alternatives) + ")")
    if case_id is not None:
        clauses.append("s.case_id=?")
        params.append(str(case_id))
    observed = "COALESCE(NULLIF(s.observed_at,''),s.updated_at)"
    for bound, operator in ((since, ">="), (until, "<=")):
        if bound:
            bound = str(bound)
            if len(bound) == 10:  # date only: compare the date part, inclusive
                clauses.append(f"substr({observed},1,10){operator}?")
            else:
                clauses.append(f"{observed}{operator}?")
            params.append(bound)
    return clauses, params


def _fallback_snippet(searchable: str, parts: list[dict], summary: str) -> str:
    for part in parts:
        needle = part["raw"].casefold()
        position = searchable.find(needle)
        if position >= 0:
            start = max(0, position - 60)
            end = position + len(needle) + 60
            return ("…" if start else "") + searchable[start:position] + \
                "<mark>" + searchable[position:position + len(needle)] + \
                "</mark>" + searchable[position + len(needle):end] + \
                ("…" if end < len(searchable) else "")
    return summary[:160]


def _run_search(db, query: str, *, producers=None, severities=None,
                kinds=None, entity_types=None, case_id=None, since=None,
                until=None, limit: int | None = 200, offset: int = 0) -> list[dict]:
    raw_query = str(query).strip()
    if len(raw_query) > 500:
        raise ValueError("Search term exceeds 500 characters")
    parts = _parse_query(raw_query)
    clauses, params = _filter_clauses(producers, severities, kinds,
                                      entity_types, case_id, since, until)
    where = list(clauses)
    where_params = list(params)
    if parts and _fts_available(db):
        sql = ("SELECT s.*, bm25(search_items_fts,10.0,5.0,1.0) AS _bm25, "
               "snippet(search_items_fts,2,'<mark>','</mark>','…',16) AS _snippet "
               "FROM search_items s JOIN search_items_fts "
               "ON search_items_fts.rowid=s.rowid "
               "WHERE search_items_fts MATCH ?")
        where_params = [_fts_match(parts), *where_params]
        order = "ORDER BY _bm25 ASC,s.updated_at DESC,s.producer,s.title"
        score_of = lambda row: -float(row.pop("_bm25") or 0.0)  # noqa: E731
    else:
        # instr fallback: no FTS5, an empty query (list everything, as
        # before) or a punctuation-only query. Multi-term is AND of literal
        # substrings; accents are not folded here.
        needles = [part["raw"].casefold() for part in parts]
        if not needles and raw_query:
            needles = [raw_query.casefold()]
        for needle in needles:
            where.append("instr(s.searchable,?)>0")
            where_params.append(needle)
        sql = "SELECT s.* FROM search_items s"
        order = "ORDER BY s.updated_at DESC,s.producer,s.title"
        score_of = lambda row: float(len(parts))  # noqa: E731
    if where:
        sql += (" AND " if "MATCH ?" in sql else " WHERE ") + " AND ".join(where)
    sql += " " + order
    if limit is not None:
        sql += " LIMIT ? OFFSET ?"
        where_params.extend([limit, offset])
    rows = []
    for record in db.execute(sql, where_params):
        row = dict(record)
        snippet = row.pop("_snippet", "") or ""
        row["score"] = score_of(row)
        searchable = row.pop("searchable", "")
        row["entity_values"] = _json_list(row["entity_values"])
        row["entities"] = _json_list(row["entities"])
        try:
            row["finding"] = json.loads(row.pop("body"))
        except (ValueError, TypeError):
            row["finding"] = {}
        row["snippet"] = snippet or _fallback_snippet(
            searchable, parts, str(row.get("summary", "")))
        rows.append(row)
    return rows


def search_index(query: str, producers: list[str] | None = None,
                 limit: int = 200, *, severities: list[str] | None = None,
                 kinds: list[str] | None = None,
                 entity_types: list[str] | None = None,
                 case_id: str | None = None, since: str | None = None,
                 until: str | None = None, offset: int = 0) -> list[dict]:
    """Search the local index, best match first.

    Query syntax: whitespace-separated terms are ANDed, ``"quoted text"``
    is a phrase and a trailing ``*`` is a prefix (``ransom*``). Matching
    folds case and accents (``investigacion`` finds ``investigación``) and
    punctuation inside a term stays an adjacency phrase, so domains, IPs,
    CVEs and hashes (``gateway.example.test``, ``CVE-2024-12345``) keep
    working. An empty query lists everything, as before. Optional filters
    narrow by producer/severity/kind/entity type/case and by observed date
    (``since``/``until``, ``YYYY-MM-DD`` inclusive or full timestamps;
    rows without ``observed_at`` use ``updated_at``). Each row gains
    ``score`` (higher is better) and ``snippet`` with matches wrapped in
    ``<mark>…</mark>`` — the rest of the snippet text is unescaped, so
    escape it before rendering as HTML. Without FTS5 in the system SQLite
    this falls back to literal substring AND matching (no accent folding,
    ``score`` is just the number of query parts).
    """
    with connect() as db:
        return _run_search(db, query, producers=producers,
                           severities=severities, kinds=kinds,
                           entity_types=entity_types, case_id=case_id,
                           since=since, until=until,
                           limit=min(max(int(limit), 1), 1000),
                           offset=max(int(offset), 0))


def search_count(query: str = "", producers: list[str] | None = None, *,
                 severities: list[str] | None = None,
                 kinds: list[str] | None = None,
                 entity_types: list[str] | None = None,
                 case_id: str | None = None, since: str | None = None,
                 until: str | None = None) -> int:
    """Total matches for a query/filter set, ignoring limit/offset."""
    with connect() as db:
        return len(_run_search(db, query, producers=producers,
                               severities=severities, kinds=kinds,
                               entity_types=entity_types, case_id=case_id,
                               since=since, until=until, limit=None))


def search_facets(query: str = "", producers: list[str] | None = None, *,
                  severities: list[str] | None = None,
                  kinds: list[str] | None = None,
                  entity_types: list[str] | None = None,
                  case_id: str | None = None, since: str | None = None,
                  until: str | None = None) -> dict:
    """Facet counts within the current query/filter set.

    Returns ``{"total", "producers", "severities", "kinds",
    "entity_types", "cases"}`` where each facet maps value -> row count
    (entity types count a row once per type; ``cases`` only counts rows
    attached to a case). Counts describe the filtered set as given — they
    do not widen a dimension by dropping its own filter.
    """
    with connect() as db:
        rows = _run_search(db, query, producers=producers,
                           severities=severities, kinds=kinds,
                           entity_types=entity_types, case_id=case_id,
                           since=since, until=until, limit=None)
    facets: dict[str, dict[str, int]] = {
        "producers": {}, "severities": {}, "kinds": {},
        "entity_types": {}, "cases": {}}
    for row in rows:
        for facet, value in (("producers", row["producer"]),
                             ("severities", row["severity"]),
                             ("kinds", row["kind"]),
                             ("cases", row["case_id"])):
            if value:
                facets[facet][value] = facets[facet].get(value, 0) + 1
        for entity_type in {str(entity.get("type", ""))
                            for entity in row["entities"]
                            if isinstance(entity, dict)}:
            if entity_type:
                facets["entity_types"][entity_type] = \
                    facets["entity_types"].get(entity_type, 0) + 1
    result: dict = {"total": len(rows)}
    for facet, counts in facets.items():
        result[facet] = dict(sorted(counts.items(),
                                    key=lambda item: (-item[1], item[0])))
    return result


def prune_search_items(producer: str, keep_ids=None, *,
                       case_id: str | None = None, keep_keys=None) -> int:
    """Drop a producer's indexed rows that no longer exist at the source.

    Exactly one keep-set is required: ``keep_ids`` (ids still present,
    optionally scoped to one ``case_id``) or ``keep_keys`` (``(id,
    case_id)`` pairs still present, for producers indexing the same id
    under several cases). An empty keep-set prunes the whole scope.
    Returns how many rows were removed; source evidence is untouched.
    """
    if not producer:
        raise ValueError("An explicit producer is required")
    if (keep_ids is None) == (keep_keys is None):
        raise ValueError("Pass exactly one of keep_ids or keep_keys")
    if keep_keys is not None and case_id is not None:
        raise ValueError("case_id cannot be combined with keep_keys")
    with connect() as db:
        if keep_keys is not None:
            keep = {(str(item_id), str(item_case)) for item_id, item_case in keep_keys}
            stale = [(row[0], row[1]) for row in db.execute(
                "SELECT id,case_id FROM search_items WHERE producer=?",
                (producer,)) if (row[0], row[1]) not in keep]
            count = 0
            for item_id, item_case in stale:
                count += db.execute(
                    "DELETE FROM search_items WHERE producer=? AND id=? "
                    "AND case_id=?", (producer, item_id, item_case)).rowcount
            return count
        keep = {str(item_id) for item_id in keep_ids}
        query = "SELECT id FROM search_items WHERE producer=?"
        params: list = [producer]
        if case_id is not None:
            query += " AND case_id=?"
            params.append(str(case_id))
        stale_ids = [row[0] for row in db.execute(query, params)
                     if row[0] not in keep]
        delete = "DELETE FROM search_items WHERE producer=?"
        delete_params: list = [producer]
        if case_id is not None:
            delete += " AND case_id=?"
            delete_params.append(str(case_id))
        count = 0
        for start in range(0, len(stale_ids), 200):
            batch = stale_ids[start:start + 200]
            count += db.execute(
                delete + " AND id IN (" + ",".join("?" for _ in batch) + ")",
                (*delete_params, *batch)).rowcount
        return count


_DEFANGED_DOT = re.compile(r"\[\.\]|\(\.\)|\{\.\}|\[ ?dot ?\]|\( ?dot ?\)", re.I)
_DEFANGED_AT = re.compile(r"\[ ?at ?\]|\( ?at ?\)|\{ ?at ?\}|\[@\]|\(@\)", re.I)
_TOKEN_SPLIT = re.compile(r"[^\w.@%+\-]+", re.UNICODE)


def _refang(text: str) -> str:
    """Undo common defanging (example[.]com, user[at]example.com, hxxp)."""
    text = re.sub(r"(?i)\bhxxps\b", "https", text)
    text = re.sub(r"(?i)\bhxxp\b", "http", text)
    text = _DEFANGED_AT.sub("@", text)
    text = _DEFANGED_DOT.sub(".", text)
    return text


def normalize_entity(value: object) -> str:
    """Normalize a domain/IP/email/username the way index matching compares it.

    Casefolds, refangs defanged forms, drops a URL scheme/path, a leading
    ``@`` handle marker and a trailing dot, canonicalizes IP addresses and
    IDNA-encodes non-ASCII domains. Returns "" for empty input.
    """
    text = str(value or "").strip().strip("<>\"'").casefold()
    if len(text) > 4096:
        return ""
    text = _refang(text).replace(" at ", "@").replace(" dot ", ".")
    # Entities carry no meaningful whitespace once defanging is undone.
    text = "".join(text.split())
    if "://" in text:
        text = text.split("://", 1)[1].split("/", 1)[0].rsplit("@", 1)[-1]
        text = text.split(":", 1)[0] if text.count(":") == 1 else text
    text = text.strip().strip("<>[](){}.,;:\"'").casefold().rstrip(".")
    if text.startswith("@") and text.count("@") == 1:
        text = text[1:]
    if not text:
        return ""
    try:
        return str(ipaddress.ip_address(text.strip("[]")))
    except ValueError:
        pass
    host = text.rsplit("@", 1)[-1]
    if "." in host and not host.isascii():
        try:
            encoded = host.encode("idna").decode("ascii")
            text = text[: len(text) - len(host)] + encoded
        except UnicodeError:
            pass
    return text


def _search_variants(normalized: str, raw: str) -> list[str]:
    """Substrings that may appear in the casefolded ``searchable`` column."""
    variants = {normalized, raw.strip().casefold()}
    dotted = normalized.replace(".", "[.]")
    variants.add(dotted)
    for at_form in ("[at]", "(at)", "[@]", " [at] ", " (at) "):
        variants.add(normalized.replace("@", at_form))
        variants.add(dotted.replace("@", at_form))
    if "@" not in normalized:
        variants.add("@" + normalized)
    try:
        exploded = ipaddress.ip_address(normalized).exploded.casefold()
        variants.add(exploded)
        variants.add(":".join(part.lstrip("0") or "0"
                              for part in exploded.split(":")))
    except ValueError:
        pass
    return sorted(variant for variant in variants if variant)


def _json_list(raw: object) -> list:
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else []
    except (ValueError, TypeError):
        return []
    return parsed if isinstance(parsed, list) else []


def _row_matches(row: dict, normalized: str) -> str:
    """Return "entity", "mention" or "" for one candidate index row."""
    values = [str(value) for value in _json_list(row.get("entity_values"))]
    values += [str(item.get("value", "")) for item in _json_list(row.get("entities"))
               if isinstance(item, dict)]
    if any(normalize_entity(value) == normalized for value in values if value):
        return "entity"
    text = _refang(" ".join(str(row.get(field, "")) for field in
                             ("title", "summary", "case_label", "searchable")))
    for token in _TOKEN_SPLIT.split(text.casefold()):
        if token and normalize_entity(token) == normalized:
            return "mention"
    return ""


def find_prior_mentions(entity: object, limit: int = 20,
                        exclude: set[tuple[str, str]] | None = None) -> list[dict]:
    """Read-only cross-enrichment lookup in the shared local index.

    Returns prior cases/findings whose recorded entities or text mention
    ``entity`` exactly (after normalization), newest first, with the
    producing tool and case reference. Never creates the suite directory or
    database, never uses the network, and returns [] when the index is
    absent, unreadable or corrupt so analysis is never blocked. ``exclude``
    holds ``(producer, id)`` pairs, e.g. the current session's own findings.
    """
    normalized = normalize_entity(entity)
    if not normalized or len(normalized) > 500:
        return []
    database = suite_data_dir() / "exchange.sqlite3"
    if not database.is_file():
        return []
    variants = _search_variants(normalized, str(entity))
    where = " OR ".join("instr(searchable,?)>0" for _ in variants)
    fetch = min(max(int(limit), 1), 100) * 10
    # Without a WAL sidecar, immutable=1 guarantees no -wal/-shm files are
    # created next to the index. With one present (another app may hold the
    # index open), mode=ro still reads the latest committed rows.
    wal = database.with_name(database.name + "-wal")
    try:
        mode = "mode=ro" if wal.is_file() and wal.stat().st_size else "immutable=1"
        db = sqlite3.connect(database.resolve().as_uri() + "?" + mode,
                             uri=True, timeout=2)
        try:
            db.row_factory = sqlite3.Row
            rows = [dict(row) for row in db.execute(
                "SELECT producer,id,case_id,case_label,title,summary,source,"
                "source_url,severity,kind,observed_at,entity_values,entities,"
                "searchable,updated_at FROM search_items WHERE " + where +
                " ORDER BY updated_at DESC,producer,title LIMIT ?",
                (*variants, fetch))]
        finally:
            db.close()
    except (sqlite3.Error, OSError, ValueError):
        return []
    mentions = []
    seen = set()
    for row in rows:
        key = (row["producer"], row["id"], row["case_id"])
        if key in seen or (exclude and (row["producer"], row["id"]) in exclude):
            continue
        match = _row_matches(row, normalized)
        if not match:
            continue
        seen.add(key)
        mentions.append({
            "producer": row["producer"], "id": row["id"],
            "case_id": row["case_id"], "case_label": row["case_label"],
            "title": row["title"], "summary": row["summary"],
            "source": row["source"], "source_url": safe_web_url(row["source_url"]),
            "severity": row["severity"], "kind": row["kind"],
            "observed_at": row["observed_at"], "updated_at": row["updated_at"],
            "entity_values": [str(value) for value in _json_list(row["entity_values"])],
            "match": match,
        })
        if len(mentions) >= min(max(int(limit), 1), 100):
            break
    return mentions



def index_stats() -> list[dict]:
    with connect() as db:
        return [dict(row) for row in db.execute("SELECT producer,count(*) AS records,max(updated_at) AS updated_at FROM search_items GROUP BY producer ORDER BY producer")]


def remove_search_items(producer: str, ids: list[str] | None = None, case_id: str | None = None) -> int:
    """Remove an explicit producer scope; no effect on source evidence or cases."""
    if not producer:
        raise ValueError("An explicit producer is required")
    if ids is not None and not ids:
        return 0
    query = "DELETE FROM search_items WHERE producer=?"
    params: list = [producer]
    if case_id is not None:
        query += " AND case_id=?"; params.append(case_id)
    with connect() as db:
        if ids is None:
            return db.execute(query, params).rowcount
        count = 0
        for start in range(0, len(ids), 200):
            batch = ids[start:start+200]
            count += db.execute(query+" AND id IN ("+",".join("?" for _ in batch)+")", (*params,*batch)).rowcount
        return count



__all__ = [
    "suite_data_dir", "connect", "upsert_cases", "list_cases", "queue_bundle",
    "pending_deliveries", "mark_delivery", "deliveries", "index_bundle",
    "search_index", "search_count", "search_facets", "prune_search_items",
    "normalize_entity", "find_prior_mentions", "index_stats",
    "remove_search_items",
]
