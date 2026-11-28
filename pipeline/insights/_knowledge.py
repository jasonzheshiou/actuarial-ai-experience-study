"""
_knowledge.py — the reviewer's curated set of insights: what the report is written from.

A calculated screen says everything the arithmetic found; a report should say what a
person has decided matters. This store is the bridge: on the Statistical Screen and the
LLM Recommendations slide, any insight can be *added to the report*, and the Report
Builder then writes only from what is in here — nothing that was merely calculated
counts as curated until a reviewer says so.

**Every entry is bound to the data it was curated against.** The scope key is the
bundle's content hash — the SHA-256 of the actual file bytes, the same identity the
derived store trusts — not the generator's ``metadata.json`` fingerprint, which does
not move when someone replaces a parquet file in place (the derived store says this
in its own words, and the knowledge base must not be the one component that trusts it
anyway). Change any byte of the data and the knowledge base the report reads is a
fresh empty one associated with the new data; put the old data back and its curated
insights are exactly where they were. Nothing migrates across data changes, because
an insight curated against one book's numbers is not a statement about another's.

It is a separate SQLite file from the other two, for the same reason they are separate
from each other: they answer different questions and are trusted differently.
``derived.sqlite3`` is a cache (throwaway, keyed on inputs); ``history.sqlite3`` is an
append-only audit record; this is a *working selection* — items get added and removed
freely while a report is being shaped, and a curation list that could not be edited
would not be a selection at all.

Recommendation refs are ``analyst|id`` within a data snapshot: a model's advice was
generated from one book's numbers too, and is no more portable than a finding is.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional

from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PATH = REPO_ROOT / "records" / "knowledge.sqlite3"

#: What kind of thing was added. ``stat`` is a calculated finding (ref = finding id),
#: ``llm`` is a model recommendation (ref = ``analyst|rec id``).
STAT = "stat"
LLM = "llm"
KINDS = (STAT, LLM)


@dataclass(frozen=True)
class KnowledgeConfig:
    """Where the knowledge base lives, and whether curation drives the report at all."""

    enabled: bool = True
    path: Path = DEFAULT_PATH


def load_knowledge_config(overrides: Optional[Dict[str, Any]] = None) -> KnowledgeConfig:
    """
    Read ``[knowledge]`` from ``config.toml``. Never raises, for the same reason
    the record's loader never raises: a typo in a path must not stop a slide.
    """
    enabled, raw_path = True, str(DEFAULT_PATH)
    try:
        from pipeline.helpers._config import read_config_toml

        table = read_config_toml().get("knowledge") or {}
        if isinstance(table, dict):
            if table.get("enabled") is not None:
                enabled = str(table.get("enabled")).strip().lower() not in ("0", "false", "no", "off")
            if table.get("path"):
                raw_path = str(table.get("path")).strip()
    except Exception as exc:  # noqa: BLE001 - config must never break a slide
        logger.warning(f"[knowledge] config unreadable, using defaults: {exc}")
    if overrides:
        enabled = bool(overrides.get("enabled", enabled))
        raw_path = str(overrides.get("path") or raw_path)

    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = REPO_ROOT / path
    return KnowledgeConfig(enabled=enabled, path=path)


def database_path(cfg: Optional[KnowledgeConfig] = None) -> Path:
    """The SQLite file this build reads and writes."""
    return (cfg or load_knowledge_config()).path


_SCHEMA = """
CREATE TABLE IF NOT EXISTS knowledge (
    id          INTEGER PRIMARY KEY,
    kind        TEXT NOT NULL,
    ref         TEXT NOT NULL,
    data_sha    TEXT NOT NULL DEFAULT '',
    fingerprint TEXT NOT NULL DEFAULT '',
    scope       TEXT NOT NULL DEFAULT '',
    factor      TEXT NOT NULL DEFAULT '',
    subject     TEXT NOT NULL DEFAULT '',
    headline    TEXT NOT NULL DEFAULT '',
    matches     TEXT NOT NULL DEFAULT '',
    created     TEXT NOT NULL,
    UNIQUE (kind, ref, data_sha)
)
"""


def connect(cfg: Optional[KnowledgeConfig] = None) -> Optional[sqlite3.Connection]:
    """Open the knowledge base and make sure it has its table; None when unavailable."""
    cfg = cfg or load_knowledge_config()
    if not cfg.enabled:
        return None
    try:
        cfg.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(cfg.path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        columns = {row[1] for row in conn.execute("PRAGMA table_info(knowledge)")}
        if columns and "matches" not in columns:
            # An ``llm`` entry records the finding ids its citations resolved to,
            # so "the same insight as a statistical finding" outlives the browser
            # session that saw the badge. Recorded at curation time against the
            # same data snapshot, which is the only snapshot it can be true of.
            conn.execute("ALTER TABLE knowledge ADD COLUMN matches TEXT NOT NULL DEFAULT ''")
        _migrate(conn)
        conn.execute(_SCHEMA)
        conn.commit()
        return conn
    except sqlite3.Error as exc:
        logger.warning(f"[knowledge] could not open {cfg.path}: {exc}")
        return None


def _migrate(conn: sqlite3.Connection) -> None:
    """
    One recorded schema step, never a silent one.

    The first build scoped entries by the generator's ``metadata.json`` fingerprint,
    which does not change when data files are replaced in place — so curation could
    outlive the numbers it was made against. Entries made under that key cannot be
    re-labelled with a content hash truthfully (the bytes that justified them are
    unknown now), so the old table is renamed and kept, not rewritten or dropped.
    """
    try:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(knowledge)")}
    except sqlite3.Error:
        return
    if columns and "data_sha" not in columns:
        conn.execute("ALTER TABLE knowledge RENAME TO knowledge_fingerprint_scoped")
        logger.warning("[knowledge] re-keyed the knowledge base onto the bundle "
                       "content hash; the fingerprint-scoped entries are kept in "
                       "table knowledge_fingerprint_scoped, untouched but no longer "
                       "read — they were curated against bytes nobody can name now.")


def data_identity(store: Any) -> tuple:
    """
    ``(data_sha, fingerprint)`` — what the curation is keyed on for this view.

    ``data_sha`` is the SHA-256 of the bundle's file bytes, via the same
    ``bundle_signature`` the derived store keys on (memoised per process, so it is
    cheap on every widget rerun). The generator fingerprint travels alongside for
    display only. If the bundle directory cannot be read, the identity falls back to
    the fingerprint — a degraded key is stated in the panel, and a silent mismatch
    against real bytes never happens, because real bytes always win.
    """
    store = store or {}
    meta = store.get("bundle_meta") or {}
    fingerprint = str(meta.get("fingerprint") or "")
    bundle_dir = str(store.get("bundle_dir") or meta.get("bundle_dir") or "")
    if bundle_dir:
        try:
            from pipeline.insights import _derived

            _fast, content = _derived.bundle_signature(bundle_dir)
            if content:
                return content, fingerprint
        except Exception as exc:  # noqa: BLE001 - a missing drive must not break the slide
            logger.warning(f"[knowledge] data identity failed for {bundle_dir}: {exc}")
    return (f"fp:{fingerprint}" if fingerprint else ""), fingerprint


@dataclass(frozen=True)
class Entry:
    """One curated insight, with enough text to be recognised without reopening it."""

    id: int
    kind: str
    ref: str
    data_sha: str
    fingerprint: str
    scope: str
    factor: str
    subject: str
    headline: str
    created: str
    #: For an ``llm`` entry, the finding ids its citations resolved to at curation
    #: time — the recorded proof that the advice is the same insight a calculated
    #: finding states. Empty for a stat entry, which is the finding itself.
    matches: str = ""

    @property
    def icon(self) -> str:
        return "📊" if self.kind == STAT else "🤖"

    @property
    def match_ids(self) -> tuple:
        return tuple(m for m in self.matches.split(", ") if m)

    def one_line(self) -> str:
        text = self.headline.replace("|", "/")
        return f"{self.icon} **{self.subject or self.ref}** — {text}"


@dataclass(frozen=True)
class Selection:
    """What the knowledge base holds for one data snapshot, as lookup sets."""

    stat: FrozenSet[str]        # finding ids the reviewer added
    llm: FrozenSet[str]         # analyst|rec-id refs the reviewer added
    entries: tuple              # the Entry rows themselves, oldest first

    def __bool__(self) -> bool:
        return bool(self.stat or self.llm)


def add(kind: str, ref: str, *, data_sha: str = "", fingerprint: str = "",
        scope: str = "", factor: str = "", subject: str = "",
        headline: str = "", matches: str = "") -> bool:
    """Add an insight to the knowledge base against one data snapshot.

    True when it was not already there for that data. ``matches`` records the
    finding ids an advice entry cites as calculated findings — see ``Entry.matches``.
    """
    conn = connect()
    if conn is None:
        return False
    try:
        cur = conn.execute(
            "INSERT OR IGNORE INTO knowledge (kind, ref, data_sha, fingerprint, scope,"
            " factor, subject, headline, matches, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (kind, str(ref), str(data_sha or ""), str(fingerprint or ""),
             str(scope or ""), str(factor or ""), str(subject or ""),
             str(headline or ""), str(matches or ""),
             datetime.now().isoformat(timespec="seconds")),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def remove(kind: str, ref: str, *, data_sha: str = "") -> bool:
    """Take an insight back out of the knowledge base. True when something was removed."""
    conn = connect()
    if conn is None:
        return False
    try:
        cur = conn.execute(
            "DELETE FROM knowledge WHERE kind = ? AND ref = ? AND data_sha = ?",
            (kind, str(ref), str(data_sha or "")),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def remove_by_id(entry_id: int) -> bool:
    """Remove one listed entry, addressed by its row id."""
    conn = connect()
    if conn is None:
        return False
    try:
        cur = conn.execute("DELETE FROM knowledge WHERE id = ?", (int(entry_id),))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def has(kind: str, ref: str, data_sha: str = "") -> bool:
    """Is this insight currently in the knowledge base for this data snapshot?"""
    conn = connect()
    if conn is None:
        return False
    try:
        row = conn.execute(
            "SELECT 1 FROM knowledge WHERE kind = ? AND ref = ? AND data_sha = ?",
            (kind, str(ref), str(data_sha or "")),
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def entries(kind: Optional[str] = None, data_sha: Optional[str] = None) -> List[Entry]:
    """Curated entries, oldest first; filtered by kind and/or data snapshot when given."""
    conn = connect()
    if conn is None:
        return []
    try:
        sql, args = "SELECT * FROM knowledge", []
        clauses = []
        if kind:
            clauses.append("kind = ?")
            args.append(kind)
        if data_sha is not None:
            clauses.append("data_sha = ?")
            args.append(str(data_sha))
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created, id"
        return [
            Entry(id=int(r["id"]), kind=str(r["kind"]), ref=str(r["ref"]),
                  data_sha=str(r["data_sha"]), fingerprint=str(r["fingerprint"]),
                  scope=str(r["scope"]), factor=str(r["factor"]),
                  subject=str(r["subject"]), headline=str(r["headline"]),
                  created=str(r["created"]), matches=str(r["matches"]))
            for r in conn.execute(sql, args)
        ]
    finally:
        conn.close()


def selection(data_sha: str = "") -> Optional[Selection]:
    """
    The curation for one data snapshot, or None when the knowledge base cannot be opened.

    The difference matters downstream: an empty Selection means "nothing has been
    curated yet against *this* data, so the report writes nothing of its own" — that
    is the point of the feature — while None means "the store is broken, fall back to
    writing the full run rather than silently producing an empty report".
    """
    conn = connect()
    if conn is None:
        return None
    conn.close()
    rows = entries(data_sha=data_sha)
    return Selection(
        stat=frozenset(r.ref for r in rows if r.kind == STAT),
        llm=frozenset(r.ref for r in rows if r.kind == LLM),
        entries=tuple(rows),
    )
