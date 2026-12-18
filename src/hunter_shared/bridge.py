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
            searchable = " ".join([str(row.get("title", "")), str(row.get("summary", "")),
                str(row.get("source", "")), str(row.get("kind", "")), case_label,
                " ".join(map(str, values))]).casefold()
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


def search_index(query: str, producers: list[str] | None = None, limit: int = 200) -> list[dict]:
    needle = str(query).strip().casefold()
    if len(needle) > 500:
        raise ValueError("Search term exceeds 500 characters")
    sql = "SELECT * FROM search_items WHERE instr(searchable,?)>0"
    params: list = [needle]
    if producers:
        sql += " AND producer IN (" + ",".join("?" for _ in producers) + ")"
        params.extend(producers)
    with connect() as db:
        rows = [dict(row) for row in db.execute(sql + " ORDER BY updated_at DESC,producer,title LIMIT ?",
                (*params, min(max(int(limit), 1), 1000)))]
    for row in rows:
        row["entity_values"] = json.loads(row["entity_values"])
        row["entities"] = json.loads(row["entities"])
        row["finding"] = json.loads(row.pop("body"))
        row.pop("searchable", None)
    return rows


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
    "search_index", "normalize_entity", "find_prior_mentions", "index_stats",
    "remove_search_items",
]
