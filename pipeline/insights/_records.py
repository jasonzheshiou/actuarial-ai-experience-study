"""
_records.py — layer 6: the record that outlives the session.

Everything else in this dashboard forgets. Close the window and the findings, the
questions asked and the conclusions are gone, which is why no screen can say "last
quarter this was 1.18". This module is the one place that keeps anything: a single
SQLite file holding runs, the findings each run published, the conversations held, and
the decisions a user recorded against a run.

Design rules, in the order they matter:

* **Append-only.** Nothing here is edited or deleted by the application. A corrected
  conclusion is a new decision next to the old one, because an audit trail that can be
  rewritten is not one.
* **It never breaks a screen.** Every public call swallows its own failure and reports
  ``None`` or an empty list: a locked database or a read-only folder must degrade the
  history, not the numbers on the page. Failures are logged once with the reason.
* **It stores numbers, not prose about numbers.** Findings keep their raw ``statistics``
  dict as JSON, so a comparison two years from now is arithmetic rather than a sentence
  somebody has to re-read.
* **Identity comes from the view, not from the clock.** A run is keyed by bundle
  fingerprint, measure scope, factor and method version, so "the previous run of this
  same view" is a query and not a guess.

Public surface: ``record_run``, ``record_findings``, ``record_decision``, ``open_chat``,
``record_turn``, ``runs``, ``findings_for``, ``previous_run``, ``compare_runs``,
``search``, ``summary``, ``database_path``.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from numbers import Integral, Real
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from pipeline.helpers._logging import get_logger

logger = get_logger("insights.records")

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PATH = REPO_ROOT / "records" / "history.sqlite3"
SCHEMA_VERSION = 7   # 7: section_prompts + section_drafts — the Report Builder keeps
                   #    its per-section prompts (per bundle and globally) and the
                   #    generated section texts here, so prompts and drafts outlive
                   #    the browser that wrote them.
                   # 6: llm_calls keeps the raw reply and the diagnostics, so the
                   #    prompt tab can be rebuilt after the session that ran it dies.

#: Statistics preferred when comparing a finding with its own predecessor. Order matters:
#: the first key present in both runs is the one quoted, so the same measure is always
#: compared against itself rather than an arbitrary column.
COMPARE_PREFERENCE = (
    "ae_vs_line", "ae", "ae_ratio", "observed_vs_expected", "rate_ratio",
    "excess_vs_line", "deviance_vs_line", "claims", "expected",
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS purges (
    id      INTEGER PRIMARY KEY,
    kind    TEXT NOT NULL,
    ref     TEXT NOT NULL,
    actor   TEXT NOT NULL DEFAULT 'user',
    detail  TEXT NOT NULL DEFAULT '{}',
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id             INTEGER PRIMARY KEY,
    fingerprint    TEXT NOT NULL,
    scope          TEXT NOT NULL,
    factor         TEXT NOT NULL,
    method_version TEXT NOT NULL,
    config         TEXT NOT NULL DEFAULT '{}',
    inputs         TEXT NOT NULL DEFAULT '{}',
    findings       INTEGER NOT NULL DEFAULT 0,
    tests_run      INTEGER NOT NULL DEFAULT 0,
    alpha          REAL,
    duration_ms    REAL,
    note           TEXT NOT NULL DEFAULT '',
    created        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS runs_view ON runs (fingerprint, scope, factor, id);
CREATE TABLE IF NOT EXISTS findings (
    id         INTEGER PRIMARY KEY,
    run_id     INTEGER NOT NULL REFERENCES runs (id),
    finding_key TEXT NOT NULL,
    detector   TEXT NOT NULL,
    subject    TEXT NOT NULL,
    measure    TEXT NOT NULL,
    severity   TEXT NOT NULL,
    kind       TEXT NOT NULL DEFAULT 'test',
    headline   TEXT NOT NULL,
    method     TEXT NOT NULL DEFAULT '',
    statistics TEXT NOT NULL DEFAULT '{}',
    created    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS findings_run ON findings (run_id, detector, subject);
CREATE TABLE IF NOT EXISTS chats (
    id          INTEGER PRIMARY KEY,
    fingerprint TEXT NOT NULL DEFAULT '',
    scope       TEXT NOT NULL DEFAULT '',
    factor      TEXT NOT NULL DEFAULT '',
    created     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id       INTEGER PRIMARY KEY,
    chat_id  INTEGER NOT NULL REFERENCES chats (id),
    role     TEXT NOT NULL,
    text     TEXT NOT NULL,
    refs     TEXT NOT NULL DEFAULT '[]',
    created  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_chat ON messages (chat_id, id);
CREATE TABLE IF NOT EXISTS decisions (
    id      INTEGER PRIMARY KEY,
    run_id  INTEGER,
    actor   TEXT NOT NULL DEFAULT 'user',
    text    TEXT NOT NULL,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    sha         TEXT NOT NULL,
    name        TEXT NOT NULL,
    path        TEXT NOT NULL,
    title       TEXT NOT NULL DEFAULT '',
    fingerprint TEXT NOT NULL DEFAULT '',
    scope       TEXT NOT NULL DEFAULT '',
    factor      TEXT NOT NULL DEFAULT '',
    run_id      INTEGER,
    method      TEXT NOT NULL DEFAULT '',
    sections    TEXT NOT NULL DEFAULT '[]',
    blocks      INTEGER NOT NULL DEFAULT 0,
    cited       TEXT NOT NULL DEFAULT '{}',
    chars       INTEGER NOT NULL DEFAULT 0,
    created     TEXT NOT NULL,
    PRIMARY KEY (sha, fingerprint, scope, factor)
);
CREATE INDEX IF NOT EXISTS reports_view ON reports (fingerprint, scope, factor, created);
CREATE TABLE IF NOT EXISTS judgements (
    id             INTEGER PRIMARY KEY,
    run_id         INTEGER,
    batch          TEXT NOT NULL DEFAULT '',
    analyst        TEXT NOT NULL,
    rec_id         TEXT NOT NULL DEFAULT '',
    priority       INTEGER NOT NULL DEFAULT 3,
    subject        TEXT NOT NULL DEFAULT '',
    headline       TEXT NOT NULL DEFAULT '',
    citations      TEXT NOT NULL DEFAULT '[]',
    unsourced      TEXT NOT NULL DEFAULT '[]',
    model          TEXT NOT NULL DEFAULT '',
    prompt_version TEXT NOT NULL DEFAULT '',
    ok             INTEGER NOT NULL DEFAULT 1,
    error          TEXT NOT NULL DEFAULT '',
    created        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS judgements_run ON judgements (run_id, batch);
CREATE TABLE IF NOT EXISTS llm_calls (
    id              INTEGER PRIMARY KEY,
    run_id          INTEGER,
    batch           TEXT NOT NULL DEFAULT '',
    analyst         TEXT NOT NULL,
    model           TEXT NOT NULL DEFAULT '',
    thinking        TEXT NOT NULL DEFAULT '',
    findings_scope  TEXT NOT NULL DEFAULT '',
    prompt_version  TEXT NOT NULL DEFAULT '',
    prompt_tokens   INTEGER NOT NULL DEFAULT 0,
    total_tokens    INTEGER NOT NULL DEFAULT 0,
    max_tokens_sent INTEGER NOT NULL DEFAULT 0,
    items           INTEGER NOT NULL DEFAULT 0,
    latency_ms      REAL NOT NULL DEFAULT 0,
    finish_reason   TEXT NOT NULL DEFAULT '',
    ok              INTEGER NOT NULL DEFAULT 1,
    error           TEXT NOT NULL DEFAULT '',
    repeat_sample   INTEGER NOT NULL DEFAULT 0,
    raw_text        TEXT NOT NULL DEFAULT '',
    diag            TEXT NOT NULL DEFAULT '{}',
    created         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS llm_calls_recent ON llm_calls (created, id);
CREATE INDEX IF NOT EXISTS llm_calls_run ON llm_calls (run_id, batch);
CREATE TABLE IF NOT EXISTS report_blocks (
    sha     TEXT NOT NULL REFERENCES reports (sha),
    ord     INTEGER NOT NULL,
    address TEXT NOT NULL,
    heading TEXT NOT NULL,
    text    TEXT NOT NULL,
    PRIMARY KEY (sha, ord)
);
CREATE TABLE IF NOT EXISTS section_prompts (
    scope_key  TEXT NOT NULL,           -- bundle content hash; '' for the global defaults
    section_id TEXT NOT NULL,
    title      TEXT NOT NULL,
    prompt     TEXT NOT NULL,
    included   INTEGER NOT NULL DEFAULT 1,
    position   INTEGER NOT NULL DEFAULT 0,
    updated    TEXT NOT NULL,
    PRIMARY KEY (scope_key, section_id)
);
CREATE TABLE IF NOT EXISTS section_drafts (
    scope_key  TEXT NOT NULL,           -- same key as the prompts it was generated against
    section_id TEXT NOT NULL,
    prompt_sha TEXT NOT NULL,           -- hash of the prompt text when generated
    cfg_sha    TEXT NOT NULL,           -- analysis settings when generated
    body       TEXT NOT NULL,
    diag       TEXT NOT NULL DEFAULT '{}',
    created    TEXT NOT NULL,
    PRIMARY KEY (scope_key, section_id)
);
"""


# ---------------------------------------------------------------------------
# configuration and connection
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RecordsConfig:
    """Where the record lives, and whether keeping one is switched on at all."""

    enabled: bool = True
    path: Path = DEFAULT_PATH


def load_records_config(overrides: Optional[Dict[str, Any]] = None) -> RecordsConfig:
    """
    Read ``[records]`` from ``config.toml``. Never raises: a broken stanza means "use
    the default file", because losing history quietly is bad but stopping the dashboard
    for a typo in a path is worse.
    """
    enabled, raw_path = True, str(DEFAULT_PATH)
    try:
        from pipeline.helpers._config import read_config_toml

        table = read_config_toml().get("records") or {}
        if isinstance(table, dict):
            if table.get("enabled") is not None:
                enabled = str(table.get("enabled")).strip().lower() not in ("0", "false", "no", "off")
            if table.get("path"):
                raw_path = str(table.get("path")).strip()
    except Exception as exc:  # noqa: BLE001 - config must never break a slide
        logger.warning(f"[records] config unreadable, using defaults: {exc}")
    if overrides:
        enabled = bool(overrides.get("enabled", enabled))
        raw_path = str(overrides.get("path") or raw_path)

    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = REPO_ROOT / path
    return RecordsConfig(enabled=enabled, path=path)


def database_path(cfg: Optional[RecordsConfig] = None) -> Path:
    """The SQLite file this build of the dashboard reads and writes."""
    return (cfg or load_records_config()).path


def connect(cfg: Optional[RecordsConfig] = None) -> Optional[sqlite3.Connection]:
    """
    Open the record, creating the file and schema on first use.

    Returns ``None`` when recording is disabled or the file cannot be opened, so every
    caller has exactly one failure mode to handle.
    """
    cfg = cfg or load_records_config()
    if not cfg.enabled:
        return None
    try:
        cfg.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(cfg.path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.executescript(_SCHEMA)
        _upgrade(conn)
        conn.execute(
            "INSERT OR IGNORE INTO meta (key, value) VALUES ('schema', ?)", (str(SCHEMA_VERSION),)
        )
        conn.commit()
        return conn
    except (sqlite3.Error, OSError) as exc:
        # OSError as well as sqlite3.Error: the folder may be missing, read-only, on a
        # mount that has gone away, or out of space. All of them mean "no history today".
        logger.warning(f"record store unavailable at {cfg.path}: {exc}")
        return None


def _upgrade(conn: sqlite3.Connection) -> None:
    """
    Add columns a version-1 or version-2 record does not have.

    ``CREATE TABLE IF NOT EXISTS`` is a no-op on an existing table, so a record created
    before the audit trail existed would quietly keep writing nothing into the columns the
    trail reads. Old rows keep their emptiness: a run recorded without a census genuinely
    has no census, and the trail says so rather than inventing one.
    """
    for table, column, definition in (
        ("runs", "inputs", "TEXT NOT NULL DEFAULT '{}'"),
        ("reports", "cited", "TEXT NOT NULL DEFAULT '{}'"),
        ("llm_calls", "raw_text", "TEXT NOT NULL DEFAULT ''"),
        ("llm_calls", "diag", "TEXT NOT NULL DEFAULT '{}'"),
    ):
        have = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in have:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('schema', ?)",
                 (str(SCHEMA_VERSION),))


def is_enabled() -> bool:
    """Whether history is being kept, for the honest empty states in the UI."""
    return load_records_config().enabled


# ---------------------------------------------------------------------------
# rows
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RunRow:
    """One recorded run of the statistical screen."""

    id: int
    fingerprint: str
    scope: str
    factor: str
    method_version: str
    config: Dict[str, Any]
    findings: int
    tests_run: int
    alpha: Optional[float]
    duration_ms: Optional[float]
    note: str
    created: str
    #: What was read, excluded and withheld on the way to this run (see
    #: ``helpers._audit_census``). Empty means it was never recorded — a run from before
    #: the audit trail — and is reported as a gap, not as "nothing was excluded".
    inputs: Dict[str, Any] = field(default_factory=dict)

    @property
    def label(self) -> str:
        """Short human name, used in the report and the comparison captions."""
        return f"{self.scope} / {self.factor} · {self.created}"


@dataclass(frozen=True)
class FindingRow:
    """One published finding, as it stood at the time it was recorded."""

    run_id: int
    finding_key: str
    detector: str
    subject: str
    measure: str
    severity: str
    kind: str
    headline: str
    method: str
    statistics: Dict[str, Any]
    created: str


@dataclass(frozen=True)
class MessageRow:
    """One turn of a recorded conversation."""

    chat_id: int
    role: str
    text: str
    refs: List[str]
    created: str


@dataclass(frozen=True)
class DecisionRow:
    """Something a person decided, stated as their own words against a run."""

    id: int
    run_id: Optional[int]
    actor: str
    text: str
    created: str


@dataclass(frozen=True)
class Comparison:
    """The same finding in two runs, and what moved."""

    finding_key: str
    detector: str
    subject: str
    measure: str
    statistic: str
    before: float
    after: float
    severity_before: str
    severity_after: str

    @property
    def delta(self) -> float:
        return self.after - self.before

    @property
    def pct(self) -> Optional[float]:
        if not self.before:
            return None
        return (self.after / self.before - 1.0) * 100.0


# ---------------------------------------------------------------------------
# writing
# ---------------------------------------------------------------------------

def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _numbers(statistics: Any) -> Dict[str, Any]:
    """
    Keep only JSON-safe scalars: the record stores numbers, not numpy types.

    A ``numpy.float64`` happens to serialise, a ``numpy.int64`` does not, and a finding
    holding either must not be the reason a run is missing from history. Anything that is
    a real number is stored as a Python one; strings are shortened rather than dropped,
    because a statistic's label is often the only explanation of it.
    """
    out: Dict[str, Any] = {}
    if not isinstance(statistics, dict):
        return out
    for key, value in statistics.items():
        if isinstance(value, bool):
            out[str(key)] = bool(value)
        elif type(value).__name__ in ("bool_", "bool", "bool8"):
            # numpy's scalar boolean is not a Python bool and is not registered as a
            # number either; a flag lost here is a caveat nobody sees.
            out[str(key)] = bool(value)
        elif isinstance(value, int):
            out[str(key)] = int(value)
        elif isinstance(value, float):
            out[str(key)] = None if value != value else float(value)
        elif isinstance(value, str):
            out[str(key)] = value[:240]
        elif isinstance(value, Integral):
            # numpy integers are not Python ints and do not serialise on their own; a claim
            # count must still come back as a count and not as 88.0.
            out[str(key)] = int(value)
        elif isinstance(value, Real):
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError):
                continue
            out[str(key)] = None if number != number else number
    return out


def method_version() -> str:
    """The statistics version stamped on every run."""
    try:
        from pipeline.insights.stats._engine import METHOD_VERSION

        return str(METHOD_VERSION)
    except Exception:  # noqa: BLE001 - a version stamp is not worth an outage
        return "unknown"


def record_run(report: Any, *, scope: str, factor: str, fingerprint: str,
               config: Optional[Dict[str, Any]] = None, note: str = "",
               census: Optional[Dict[str, Any]] = None) -> Optional[int]:
    """
    Store that the screen was run, and return its id (``None`` if not recorded).

    ``report`` is duck-typed on purpose: this is called from the slide with a
    ``StatReport`` and from tests with anything that carries the same fields.
    """
    conn = connect()
    if conn is None:
        return None
    try:
        cursor = conn.execute(
            "INSERT INTO runs (fingerprint, scope, factor, method_version, config, inputs,"
            " findings, tests_run, alpha, duration_ms, note, created)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                str(fingerprint or ""), str(scope or ""), str(factor or ""), method_version(),
                json.dumps(dict(config or {}), sort_keys=True, default=str),
                json.dumps(dict(census or {}), sort_keys=True, default=str),
                int(getattr(report, "n_findings", None) or len(getattr(report, "findings", []) or [])),
                int(getattr(report, "tests_run", 0) or 0),
                _maybe_float(getattr(report, "alpha", None)),
                _maybe_float(getattr(report, "duration_ms", None)),
                str(note or ""), _now(),
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)
    except sqlite3.Error as exc:
        logger.warning(f"could not record run: {exc}")
        return None
    finally:
        conn.close()


def _maybe_float(value: Any) -> Optional[float]:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def record_findings(run_id: int, findings: Iterable[Any]) -> int:
    """Store the findings a run published. Returns how many were written."""
    conn = connect()
    if conn is None or not run_id:
        return 0
    written = 0
    try:
        created = _now()
        for finding in findings:
            conn.execute(
                "INSERT INTO findings (run_id, finding_key, detector, subject, measure, severity,"
                " kind, headline, method, statistics, created) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    int(run_id), str(getattr(finding, "id", "")), str(getattr(finding, "detector", "")),
                    str(getattr(finding, "subject", "")), str(getattr(finding, "measure", "")),
                    str(getattr(finding, "severity", "")), str(getattr(finding, "kind", "test")),
                    str(getattr(finding, "headline", "")), str(getattr(finding, "method", "")),
                    json.dumps(_numbers(getattr(finding, "statistics", {})), sort_keys=True), created,
                ),
            )
            written += 1
        conn.commit()
        return written
    except sqlite3.Error as exc:
        logger.warning(f"could not record findings: {exc}")
        return written
    finally:
        conn.close()


def record_decision(text: str, run_id: Optional[int] = None, actor: str = "user") -> Optional[int]:
    """Write down a decision. This is the audit trail in its entirety: words, dated."""
    if not str(text or "").strip():
        return None
    conn = connect()
    if conn is None:
        return None
    try:
        cursor = conn.execute(
            "INSERT INTO decisions (run_id, actor, text, created) VALUES (?,?,?,?)",
            (int(run_id) if run_id else None, str(actor or "user"), str(text).strip(), _now()),
        )
        conn.commit()
        return int(cursor.lastrowid)
    except sqlite3.Error as exc:
        logger.warning(f"could not record decision: {exc}")
        return None
    finally:
        conn.close()


def open_chat(*, fingerprint: str = "", scope: str = "", factor: str = "") -> Optional[int]:
    """Start a recorded conversation and return its id."""
    conn = connect()
    if conn is None:
        return None
    try:
        cursor = conn.execute(
            "INSERT INTO chats (fingerprint, scope, factor, created) VALUES (?,?,?,?)",
            (str(fingerprint or ""), str(scope or ""), str(factor or ""), _now()),
        )
        conn.commit()
        return int(cursor.lastrowid)
    except sqlite3.Error as exc:
        logger.warning(f"could not open a recorded conversation: {exc}")
        return None
    finally:
        conn.close()


def record_turn(chat_id: Optional[int], role: str, text: str,
                refs: Optional[Sequence[str]] = None) -> None:
    """Append one question or answer to a recorded conversation."""
    if not chat_id or not str(text or "").strip():
        return
    conn = connect()
    if conn is None:
        return
    try:
        conn.execute(
            "INSERT INTO messages (chat_id, role, text, refs, created) VALUES (?,?,?,?,?)",
            (int(chat_id), str(role), str(text).strip(), json.dumps(list(refs or [])), _now()),
        )
        conn.commit()
    except sqlite3.Error as exc:
        logger.warning(f"could not record a conversation turn: {exc}")
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# reading
# ---------------------------------------------------------------------------

def _rows(conn: sqlite3.Connection, sql: str, params: Tuple = ()) -> List[sqlite3.Row]:
    try:
        return list(conn.execute(sql, params))
    except sqlite3.Error as exc:
        logger.warning(f"record query failed: {exc}")
        return []


def _run_row(row: sqlite3.Row) -> RunRow:
    try:
        config = json.loads(row["config"] or "{}")
    except json.JSONDecodeError:
        config = {}
    try:
        inputs = json.loads(row["inputs"] or "{}") if "inputs" in row.keys() else {}
    except (json.JSONDecodeError, TypeError):
        inputs = {}
    return RunRow(
        id=int(row["id"]), fingerprint=str(row["fingerprint"]), scope=str(row["scope"]),
        factor=str(row["factor"]), method_version=str(row["method_version"]),
        config=config if isinstance(config, dict) else {},
        inputs=inputs if isinstance(inputs, dict) else {},
        findings=int(row["findings"] or 0),
        tests_run=int(row["tests_run"] or 0),
        alpha=None if row["alpha"] is None else float(row["alpha"]),
        duration_ms=None if row["duration_ms"] is None else float(row["duration_ms"]),
        note=str(row["note"] or ""), created=str(row["created"]),
    )


def runs(*, fingerprint: Optional[str] = None, scope: Optional[str] = None,
         factor: Optional[str] = None, limit: int = 20) -> List[RunRow]:
    """Recorded runs, newest first, optionally narrowed to one view."""
    conn = connect()
    if conn is None:
        return []
    where, params = [], []
    for column, value in (("fingerprint", fingerprint), ("scope", scope), ("factor", factor)):
        if value:
            where.append(f"{column} = ?")
            params.append(str(value))
    sql = "SELECT * FROM runs"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(int(limit))
    out = [_run_row(row) for row in _rows(conn, sql, tuple(params))]
    conn.close()
    return out


def findings_for(run_id: int) -> List[FindingRow]:
    """Every finding recorded against one run."""
    conn = connect()
    if conn is None or not run_id:
        return []
    out: List[FindingRow] = []
    for row in _rows(conn, "SELECT * FROM findings WHERE run_id = ? ORDER BY detector, subject",
                     (int(run_id),)):
        try:
            statistics = json.loads(row["statistics"] or "{}")
        except json.JSONDecodeError:
            statistics = {}
        out.append(FindingRow(
            run_id=int(row["run_id"]), finding_key=str(row["finding_key"]),
            detector=str(row["detector"]), subject=str(row["subject"]), measure=str(row["measure"]),
            severity=str(row["severity"]), kind=str(row["kind"]), headline=str(row["headline"]),
            method=str(row["method"]),
            statistics=statistics if isinstance(statistics, dict) else {},
            created=str(row["created"]),
        ))
    conn.close()
    return out


def previous_run(run_id: Optional[int], *, fingerprint: Optional[str] = None) -> Optional[RunRow]:
    """
    The last recorded run of the same view before ``run_id``.

    Same view means same bundle, same measure scope and same factor: a lapse run is
    never compared with an all-benefit run, and a differently priced book is not a
    previous period, it is a different portfolio.
    """
    conn = connect()
    if conn is None or not run_id:
        return None
    try:
        current = conn.execute("SELECT * FROM runs WHERE id = ?", (int(run_id),)).fetchone()
        if current is None:
            return None
        sql = ("SELECT * FROM runs WHERE id < ? AND fingerprint = ? AND scope = ? AND factor = ?"
               " ORDER BY id DESC LIMIT 1")
        row = conn.execute(sql, (int(run_id), current["fingerprint"], current["scope"],
                                 current["factor"])).fetchone()
        return _run_row(row) if row is not None else None
    except sqlite3.Error as exc:
        logger.warning(f"could not find the previous run: {exc}")
        return None
    finally:
        conn.close()


def compare_runs(run_id: int, prior_id: Optional[int] = None) -> Dict[str, List[Any]]:
    """
    Match this run's findings against the previous run of the same view.

    Returns a dict with ``moved`` (list of :class:`Comparison`), ``new``, ``resolved``
    and ``prior``. Findings are matched on their own id — ``detector|subject`` — which
    is the same identity the citation keys use, so a match here means the same test on
    the same thing, not two sentences that look alike.
    """
    prior = prior_id if prior_id is not None else (previous_run(run_id) or RunRow(
        0, "", "", "", "", {}, 0, 0, None, None, "", "")).id
    now_rows = findings_for(run_id)
    before_rows = findings_for(prior) if prior else []
    before_by_key = {row.finding_key: row for row in before_rows}
    now_keys = {row.finding_key for row in now_rows}

    moved: List[Comparison] = []
    new: List[FindingRow] = []
    for finding in now_rows:
        earlier = before_by_key.get(finding.finding_key)
        if earlier is None:
            new.append(finding)
            continue
        picked = _pick_statistic(earlier.statistics, finding.statistics)
        if picked is None:
            continue
        name, before_value, after_value = picked
        moved.append(Comparison(
            finding_key=finding.finding_key, detector=finding.detector, subject=finding.subject,
            measure=finding.measure, statistic=name, before=float(before_value),
            after=float(after_value), severity_before=earlier.severity, severity_after=finding.severity,
        ))
    resolved = [row for row in before_rows if row.finding_key not in now_keys]
    prior_row = next((run for run in runs(limit=200) if run.id == prior), None) if prior else None
    return {"moved": moved, "new": new, "resolved": resolved, "prior": prior_row}


def _pick_statistic(before: Dict[str, Any], after: Dict[str, Any]) -> Optional[Tuple[str, float, float]]:
    """First shared numeric statistic, in the order of ``COMPARE_PREFERENCE``."""
    for name in COMPARE_PREFERENCE:
        if name in before and name in after:
            first, second = before.get(name), after.get(name)
            if isinstance(first, (int, float)) and isinstance(second, (int, float)):
                return name, float(first), float(second)
    return None


def conversations(*, limit: int = 5, fingerprint: Optional[str] = None) -> List[Dict[str, Any]]:
    """The most recent recorded conversations with their turns, newest first."""
    conn = connect()
    if conn is None:
        return []
    sql, params = "SELECT * FROM chats", []
    if fingerprint:
        sql += " WHERE fingerprint = ?"
        params.append(str(fingerprint))
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(int(limit))
    out: List[Dict[str, Any]] = []
    for chat in _rows(conn, sql, tuple(params)):
        turns = [
            MessageRow(int(row["chat_id"]), str(row["role"]), str(row["text"]),
                       _json_list(row["refs"]), str(row["created"]))
            for row in _rows(conn, "SELECT * FROM messages WHERE chat_id = ? ORDER BY id",
                             (int(chat["id"]),))
        ]
        out.append({"id": int(chat["id"]), "created": str(chat["created"]),
                    "scope": str(chat["scope"]), "factor": str(chat["factor"]), "turns": turns})
    conn.close()
    return out


def decisions(*, run_id: Optional[int] = None, limit: int = 20) -> List[DecisionRow]:
    """Recorded decisions, newest first."""
    conn = connect()
    if conn is None:
        return []
    sql, params = "SELECT * FROM decisions", []
    if run_id:
        sql += " WHERE run_id = ?"
        params.append(int(run_id))
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(int(limit))
    out = [DecisionRow(int(row["id"]), None if row["run_id"] is None else int(row["run_id"]),
                       str(row["actor"]), str(row["text"]), str(row["created"]))
           for row in _rows(conn, sql, tuple(params))]
    conn.close()
    return out


def _json_list(raw: Any) -> List[str]:
    try:
        value = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return []
    return [str(item) for item in value] if isinstance(value, list) else []


# ---------------------------------------------------------------------------
# retrieval over the record: the part that behaves like the memory people expect
# ---------------------------------------------------------------------------

_WORD = re.compile(r"[a-z0-9][a-z0-9_%\-]*")
_STOP = {
    "the", "a", "an", "is", "are", "was", "were", "be", "do", "does", "did", "of", "and",
    "or", "to", "in", "on", "for", "with", "what", "which", "why", "how", "many", "much",
    "it", "its", "this", "that", "these", "those", "there", "please", "me", "you", "we",
    "show", "tell", "give", "any", "about", "from", "at", "by", "than", "then", "last",
    "quarter", "previous", "previously", "before", "again", "got", "get",
}


def _tokens(text: str) -> List[str]:
    return [word for word in _WORD.findall(str(text).lower()) if word not in _STOP and len(word) > 1]


@dataclass(frozen=True)
class Hit:
    """One retrieved item from the record, with why it matched."""

    kind: str
    title: str
    body: str
    created: str
    score: int

    def render(self) -> str:
        return f"[{self.kind} {self.created}] {self.title} — {self.body}"


def search(query: str, *, limit: int = 10, fingerprint: Optional[str] = None,
           include_chats: bool = True) -> List[Hit]:
    """
    Keyword retrieval over findings, decisions and past conversations.

    Deliberately the same shape as the slide's own retriever: deterministic token
    overlap, ranked, no model, no embeddings. An answer that quotes history has to be
    explainable, and "the vector was near" is not an explanation an auditor accepts.
    """
    tokens = set(_tokens(query))
    if not tokens:
        return []
    hits: List[Hit] = []

    for run in runs(fingerprint=fingerprint, limit=40):
        for finding in findings_for(run.id):
            score = len(tokens & set(_tokens(f"{finding.detector} {finding.subject} "
                                            f"{finding.measure} {finding.headline}")))
            if score:
                hits.append(Hit(f"finding {finding.severity}", finding.subject,
                                finding.headline, run.created, score))
    for decision in decisions(limit=60):
        score = len(tokens & set(_tokens(decision.text)))
        if score:
            hits.append(Hit("decision", decision.actor, decision.text, decision.created, score))
    if include_chats:
        for chat in conversations(limit=20, fingerprint=fingerprint):
            for message in chat["turns"]:
                if message.role != "user":
                    continue
                score = len(tokens & set(_tokens(message.text)))
                if score:
                    hits.append(Hit("asked", chat["created"], message.text, message.created, score))

    hits.sort(key=lambda hit: (-hit.score, hit.created))
    return hits[: int(limit)]


def summary(fingerprint: Optional[str] = None) -> Dict[str, Any]:
    """Counts for the UI: what is actually in the record right now."""
    conn = connect()
    if not is_enabled() or conn is None:
        return {"enabled": False, "path": str(database_path()), "runs": 0, "findings": 0,
                "chats": 0, "messages": 0, "decisions": 0}
    counts: Dict[str, Any] = {"enabled": True, "path": str(database_path())}
    try:
        for table, name in (("runs", "runs"), ("findings", "findings"), ("chats", "chats"),
                            ("messages", "messages"), ("decisions", "decisions")):
            sql = f"SELECT COUNT(*) FROM {table}"  # noqa: S608 - table names are literals above
            params: Tuple = ()
            if table == "runs" and fingerprint:
                sql += " WHERE fingerprint = ?"
                params = (str(fingerprint),)
            counts[name] = int(conn.execute(sql, params).fetchone()[0])
    except sqlite3.Error as exc:
        logger.warning(f"record summary failed: {exc}")
    finally:
        conn.close()
    return counts


# ---------------------------------------------------------------------------
# reports — the documents themselves, kept byte for byte
# ---------------------------------------------------------------------------
#
# Everything else in this file stores *observations*: numbers a run computed, which the
# transforms can produce again from the bundle. A report is different. It is the thing that
# left the building, it was written under one particular method version, and re-rendering
# it today is a different document even when the numbers agree. So the exact bytes are
# kept, and a later question about it is answered by quoting those bytes rather than by
# reconstructing anything.
#
# Retrieval is by identity — which book, which view, which date — because "the report we
# sent in August" is a lookup, not a similarity search. Blocks exist so a quote can be
# pointed at a named section and checked word for word.

def _slug(text: str, limit: int = 36) -> str:
    """A heading made safe to put inside an address, keeping it recognisable."""
    cleaned = re.sub(r"[^0-9a-zA-Z]+", "-", text or "").strip("-").lower()
    return (cleaned[:limit] or "section")


#: Headings that start a citable block. The document is split on its own structure rather
#: than at a fixed length, so an address means something to a human reading the .md.
_BLOCK_HEADINGS = ("## ", "### ")


@dataclass(frozen=True)
class ReportRow:
    """One stored document: what it was called, where its bytes are, what it covered."""

    sha: str
    name: str
    path: str
    title: str
    fingerprint: str
    scope: str
    factor: str
    run_id: Optional[int]
    method: str
    sections: List[str]
    blocks: int
    chars: int
    created: str

    @property
    def short(self) -> str:
        return self.sha[:12]

    def label(self) -> str:
        """How the document should be named when it is quoted back to someone."""
        view = " / ".join(part for part in (self.scope, self.factor) if part)
        return f"{self.name} ({view}, {self.created[:10]}, run #{self.run_id})" \
            if view else f"{self.name} ({self.created[:10]})"


@dataclass(frozen=True)
class BlockRow:
    """One section of one stored document, addressable on its own."""

    sha: str
    ord: int
    address: str
    heading: str
    text: str

    def cite(self) -> str:
        return f"[{self.sha[:12]} · {self.heading}]"


def reports_dir(cfg: Optional[RecordsConfig] = None) -> Path:
    """Where stored documents live — beside the database, so one folder is the archive."""
    return database_path(cfg).parent / "reports"


def split_blocks(markdown: str) -> List[Tuple[str, str]]:
    """
    Split a document into (heading, body) blocks at its own headings.

    Anything before the first heading becomes the preamble, because a report's opening
    paragraph states its scope and is exactly what a citation should be able to point at.
    """
    blocks: List[Tuple[str, str]] = []
    heading, body = "Scope and basis", []
    for line in (markdown or "").splitlines():
        if line.startswith(_BLOCK_HEADINGS):
            if "".join(body).strip() or blocks or heading != "Scope and basis":
                blocks.append((heading, "\n".join(body).strip()))
            heading, body = line.lstrip("#").strip(), []
        else:
            body.append(line)
    if "".join(body).strip():
        blocks.append((heading, "\n".join(body).strip()))
    return [(h, b) for h, b in blocks if b]


def store_report(markdown: str, *, name: str, view: Optional[Dict[str, Any]] = None,
                 fingerprint: str = "", run_id: Optional[int] = None,
                 sections: Iterable[str] = (), cited: Optional[Dict[str, Any]] = None,
                 cfg: Optional[RecordsConfig] = None) -> Optional[ReportRow]:
    """
    Keep a rendered report exactly as written, and index its sections.

    The name is the one the download button already uses — nothing is renamed. If a
    *different* document already holds that name, the new one is suffixed rather than
    written over: two builds are two documents, and the older one is the evidence of what
    was said at the time. Returns None when the record is switched off or unwritable.
    """
    body = markdown or ""
    if not body.strip():
        return None
    conn = connect(cfg)
    if conn is None:
        return None

    view = view or {}
    data = body.encode("utf-8")
    sha = hashlib.sha256(data).hexdigest()
    title = next((ln.lstrip("#").strip() for ln in body.splitlines()
                  if ln.startswith("# ")), name)
    try:
        # Identity is the document *and* the view it describes: two views can produce
        # byte-identical text, and each of them needs to be able to point at its own copy.
        same = conn.execute("SELECT path FROM reports WHERE sha = ? AND fingerprint = ? "
                            "AND scope = ? AND factor = ?",
                            (sha, fingerprint, str(view.get("measure") or ""),
                             str(view.get("factor") or ""))).fetchone()
        target = reports_dir(cfg) / f"{name}.md"
        if same:
            target = Path(same["path"])
        elif target.exists() and target.read_bytes() != data:
            target = reports_dir(cfg) / f"{name}-{sha[:8]}.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(data)

        blocks = split_blocks(body)
        conn.execute(
            "INSERT OR IGNORE INTO reports (sha, name, path, title, fingerprint, scope, "
            "factor, run_id, method, sections, blocks, cited, chars, created) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sha, name, str(target), title, fingerprint, str(view.get("measure") or ""),
             str(view.get("factor") or ""), run_id, method_version(),
             json.dumps(list(sections)), len(blocks),
             json.dumps(dict(cited or {}), sort_keys=True), len(body), _now()))
        for index, (heading, text) in enumerate(blocks):
            conn.execute(
                "INSERT OR IGNORE INTO report_blocks (sha, ord, address, heading, text) "
                "VALUES (?,?,?,?,?)",
                (sha, index, f"{sha[:12]}:{index}:{_slug(heading)}", heading, text))
        conn.commit()
    except (sqlite3.Error, OSError) as exc:
        logger.warning(f"could not store the report: {exc}")
        return None
    finally:
        conn.close()
    return ReportRow(sha, name, str(target), title, fingerprint,
                     str(view.get("measure") or ""), str(view.get("factor") or ""),
                     run_id, method_version(), list(sections), len(blocks), len(body),
                     _now())


def reports(*, fingerprint: Optional[str] = None, scope: Optional[str] = None,
            factor: Optional[str] = None, limit: int = 5) -> List[ReportRow]:
    """Stored documents, newest first, optionally narrowed to one view."""
    conn = connect()
    if conn is None:
        return []
    try:
        sql, params, clauses = "SELECT * FROM reports", [], []
        for column, value in (("fingerprint", fingerprint), ("scope", scope),
                              ("factor", factor)):
            if value:
                clauses.append(f"{column} = ?")
                params.append(value)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created DESC, rowid DESC LIMIT ?"
        params.append(int(limit))
        return [_report_row(r) for r in _rows(conn, sql, tuple(params))]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def latest_report(*, fingerprint: Optional[str] = None, scope: Optional[str] = None,
                  factor: Optional[str] = None) -> Optional[ReportRow]:
    """The most recent stored document for a view, or None."""
    found = reports(fingerprint=fingerprint, scope=scope, factor=factor, limit=1)
    return found[0] if found else None


def report_blocks(sha: str, *, containing: str = "", limit: int = 0) -> List[BlockRow]:
    """
    The sections of a stored report, optionally only those matching some words.

    Filtering is word overlap, and it is used to *choose which sections to show a model*,
    never to decide what a report said: every block is still retrievable by address.
    """
    conn = connect()
    if conn is None:
        return []
    try:
        rows = _rows(conn, "SELECT * FROM report_blocks WHERE sha = ? ORDER BY ord", (sha,))
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    blocks = [BlockRow(r["sha"], int(r["ord"]), r["address"], r["heading"], r["text"])
              for r in rows]
    words = set(_tokens(containing))
    if words:
        scored = [(len(words & set(_tokens(b.heading + " " + b.text))), i, b)
                  for i, b in enumerate(blocks)]
        kept = [b for score, _, b in scored if score > 0]
        blocks = kept or blocks
    return blocks[:int(limit)] if limit else blocks


def report_bytes(sha: str) -> str:
    """
    The exact stored text, re-read from disk. Empty when the file has gone missing.

    The same bytes can be filed under more than one view, so every path holding that hash
    is tried; a report whose file has been deleted reads as empty, which callers treat as
    "I cannot quote this" rather than as an empty document.
    """
    conn = connect()
    if conn is None:
        return ""
    try:
        rows = conn.execute("SELECT path FROM reports WHERE sha = ?", (sha,)).fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        conn.close()
    for row in rows:
        try:
            return Path(row["path"]).read_text(encoding="utf-8")
        except OSError:
            continue
    return ""


def _quote_key(text: str) -> str:
    """
    A comparison form for verbatim checking: case, spacing and typographic marks ignored.

    Everything else is kept, including the digits. A quote that differs from the stored
    text in wording still fails, which is the point; only the differences that happen on
    the way through a markdown renderer or a copy-paste are forgiven.
    """
    flat = re.sub(r"[\s\u00a0]+", " ", text or "").strip().lower()
    return flat.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"') \
        .replace("\u201d", '"').replace("\u2013", "-").replace("\u2014", "-")


def unquoted_phrases(text: str, sha: str) -> List[str]:
    """
    Passages this answer put in quotation marks that the stored report does not contain.

    This is what makes "quote exactly" a checked claim instead of an instruction. Only
    explicit quotations are tested — a paraphrase without quote marks is allowed, and
    will be read as the model's own wording, which is what it is.
    """
    body = report_bytes(sha)
    if not body:
        return []
    haystack = _quote_key(body)
    found: List[str] = []
    for pattern in (r"\u201c(.{8,400}?)\u201d", r'"(.{8,400}?)"', r"\u00ab(.{8,400}?)\u00bb"):
        for match in re.finditer(pattern, text or "", flags=re.S):
            quote = match.group(1).strip()
            if len(quote) < 8:
                continue
            needle = _quote_key(quote)
            if needle and needle not in haystack and quote not in found:
                found.append(quote)
    return found


def _report_row(row: sqlite3.Row) -> ReportRow:
    return ReportRow(
        sha=row["sha"], name=row["name"], path=row["path"], title=row["title"],
        fingerprint=row["fingerprint"], scope=row["scope"], factor=row["factor"],
        run_id=int(row["run_id"]) if row["run_id"] is not None else None,
        method=row["method"], sections=_json_list(row["sections"]),
        blocks=int(row["blocks"] or 0), chars=int(row["chars"] or 0), created=row["created"])


def count_reports(fingerprint: Optional[str] = None) -> int:
    """How many documents are kept, for the honest one-line summary on the page."""
    conn = connect()
    if conn is None:
        return 0
    try:
        if fingerprint:
            return int(conn.execute("SELECT COUNT(*) FROM reports WHERE fingerprint = ?",
                                    (fingerprint,)).fetchone()[0])
        return int(conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0])
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# judgements — what the model made of a run, and what it said it was looking at
# ---------------------------------------------------------------------------
#
# A recommendation is the only place in this system that says *why* something matters, so
# losing it on a page refresh is losing the reasoning, not the decoration. These rows do
# not assert that the model was right. They record what it claimed: which findings it said
# it was relying on, which figures it could not source, and how it was configured at the
# time. A citation is the model's own account of its evidence — the audit trail shows it
# beside the citation check, which says whether the cited line actually carries the figure.

@dataclass(frozen=True)
class JudgementRow:
    """One recommendation as the model returned it, with its claimed evidence."""

    id: int
    run_id: Optional[int]
    batch: str
    analyst: str
    rec_id: str
    priority: int
    subject: str
    headline: str
    citations: List[str]
    unsourced: List[str]
    model: str
    prompt_version: str
    ok: bool
    error: str
    created: str


def clean_citation(text: Any) -> str:
    """
    Reduce a citation to the thing it points at.

    The prompt asks for a finding id or a fact-sheet line id, and models decorate what they
    return: ``id=level|IP``, ```level|IP` ``, ``\u201clevel|IP\u201d``. All of them mean the same
    pointer, and leaving the decoration in would make a real citation look unresolved —
    which is worse than a missing one, because it invites someone to go looking for a bug
    in the findings instead of the spelling.
    """
    import re as _re
    out = str(text or "").strip().strip("`'‘’“”\" ")
    decoration = _re.compile(r"^(?:id|finding|line|fact|cite)\s*=\s*(.+)$", _re.IGNORECASE)
    changed = True
    while changed:
        changed = False
        match = decoration.match(out)
        if match:
            out = match.group(1).strip().strip("`'‘’“”\" ")
            changed = True
    return out


def record_judgement(run_id: Optional[int], results: Iterable[Any], *,
                     batch: Optional[str] = None) -> Optional[str]:
    """
    Store what the analysts concluded about a run. Returns the batch id.

    Appended, never replaced: re-running the analysts on the same run produces a second
    batch, and "the model changed its mind between 10:15 and 11:40" is a fact worth having
    rather than something to overwrite. Readers take the latest batch by default and can
    ask for the rest.
    """
    conn = connect()
    if conn is None:
        return None
    stamp = batch or _now()
    written = 0
    try:
        for result in results or []:
            for rec in getattr(result, "recommendations", None) or []:
                conn.execute(
                    "INSERT INTO judgements (run_id, batch, analyst, rec_id, priority, subject,"
                    " headline, citations, unsourced, model, prompt_version, ok, error, created)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (run_id, stamp, str(getattr(result, "analyst", "")),
                     str(getattr(rec, "id", "")), int(getattr(rec, "priority", 3) or 3),
                     str(getattr(rec, "subject", "")), str(getattr(rec, "headline", "")),
                     json.dumps([clean_citation(c)
                                 for c in (getattr(rec, "citations", None) or [])]),
                     json.dumps(list(getattr(rec, "unsourced", None) or [])),
                     str(getattr(result, "model", "")), str(getattr(result, "prompt_version", "")),
                     1 if getattr(result, "ok", True) else 0,
                     str(getattr(result, "error", ""))[:400], _now()))
                written += 1
        # A failed analyst has no recommendations, and a silent failure in the record would
        # look exactly like an analyst that found nothing.
        for result in results or []:
            if not (getattr(result, "recommendations", None) or []):
                conn.execute(
                    "INSERT INTO judgements (run_id, batch, analyst, rec_id, priority, subject,"
                    " headline, citations, unsourced, model, prompt_version, ok, error, created)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (run_id, stamp, str(getattr(result, "analyst", "")), "", 3, "", "",
                     "[]", "[]", str(getattr(result, "model", "")),
                     str(getattr(result, "prompt_version", "")),
                     1 if getattr(result, "ok", True) else 0,
                     str(getattr(result, "error", ""))[:400], _now()))
        conn.commit()
    except sqlite3.Error as exc:
        logger.warning(f"could not record the judgement: {exc}")
        return None
    finally:
        conn.close()
    return stamp if written else stamp


def record_llm_calls(run_id: Optional[int], results: Iterable[Any], *,
                     batch: Optional[str] = None, model: str = "",
                     thinking: str = "", findings_scope: str = "",
                     repeat_sample: bool = False,
                     diag: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """
    Store what each model call cost. Returns the batch id it was written under.

    This is the missing half of ``record_judgement``: the judgements table keeps what the
    model *said* and drops every measurement of what it cost, so the dashboard cannot say
    how long a run will take and a run-count selector would have to guess. Latency,
    tokens, the analyst, the reasoning switch and the findings scope go in per call, because
    those are the four things that actually change the price of a run.

    ``repeat_sample`` marks a batch produced by re-running a bundle already sampled rather
    than by inspecting something new. It matters for the count-on-repeat rule: ten samples
    of one bundle are ten measurements of the same question, not ten independent
    inspections, and a reader entitled to know the difference is entitled to see it stored.
    """
    conn = connect()
    if conn is None:
        return None
    stamp = batch or _now()
    # The raw reply and the run's diagnostics are what let the prompt tab be rebuilt
    # from the record after its session dies; they travel with every call row so any
    # row alone can answer "what was asked, what came back, under what settings".
    diag_json = json.dumps({k: str(v) for k, v in (diag or {}).items()
                            if k != "analysts"}, ensure_ascii=False)
    try:
        for result in results or []:
            conn.execute(
                "INSERT INTO llm_calls (run_id, batch, analyst, model, thinking, findings_scope,"
                " prompt_version, prompt_tokens, total_tokens, max_tokens_sent, items,"
                " latency_ms, finish_reason, ok, error, repeat_sample, raw_text, diag, created)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, stamp, str(getattr(result, "analyst", "")),
                 str(getattr(result, "model", "") or model), thinking, findings_scope,
                 str(getattr(result, "prompt_version", "")),
                 int(getattr(result, "prompt_tokens", 0) or 0),
                 int(getattr(result, "total_tokens", 0) or 0),
                 int(getattr(result, "max_tokens_sent", 0) or 0),
                 len(getattr(result, "recommendations", None) or []),
                 float(getattr(result, "latency_ms", 0.0) or 0.0),
                 str(getattr(result, "finish_reason", "") or ""),
                 1 if getattr(result, "ok", True) else 0,
                 str(getattr(result, "error", ""))[:400],
                 1 if repeat_sample else 0,
                 str(getattr(result, "raw_text", "") or ""),
                 diag_json, _now()))
        conn.commit()
    except sqlite3.Error as exc:
        logger.warning(f"could not record the model calls: {exc}")
        return None
    finally:
        conn.close()
    return stamp


def recent_call_latency(*, limit: int = 40, thinking: Optional[str] = None,
                        findings_scope: Optional[str] = None) -> Dict[str, Any]:
    """
    What the last few model calls cost, for an honest "about how long will this take".

    An estimate typed into a config file is a guess that goes stale the first time the
    server is busier, so the run-count selector is built on measured calls instead. Only
    the settings that change the price are matched: reasoning depth and findings scope.
    Returns ``{"n": 0}`` when there is nothing to learn from, and the caller has to say so
    out loud rather than show a number from nowhere.
    """
    conn = connect()
    if conn is None:
        return {"n": 0}
    sql = ("SELECT latency_ms, total_tokens, analyst, thinking, findings_scope, created"
           " FROM llm_calls WHERE ok = 1 AND latency_ms > 0")
    params: List[Any] = []
    if thinking is not None:
        sql += " AND thinking = ?"
        params.append(thinking)
    if findings_scope is not None:
        sql += " AND findings_scope = ?"
        params.append(findings_scope)
    sql += " ORDER BY created DESC, id DESC LIMIT ?"
    params.append(max(1, int(limit)))
    try:
        rows = _rows(conn, sql, tuple(params))
    except sqlite3.Error:
        return {"n": 0}
    finally:
        conn.close()
    if not rows:
        return {"n": 0}
    lat = sorted(float(r["latency_ms"]) for r in rows)
    return {
        "n": len(lat),
        "median_ms": lat[len(lat) // 2],
        "slow_ms": lat[-1],
        "mean_ms": sum(lat) / len(lat),
        "median_tokens": sorted(int(r["total_tokens"]) for r in rows)[len(rows) // 2],
        "last_created": rows[0]["created"],
        "thinking": rows[0]["thinking"],
        "findings_scope": rows[0]["findings_scope"],
    }


def llm_calls_for(run_id: Optional[int]) -> List[Dict[str, Any]]:
    """Every recorded model call for a run — what asking cost, per analyst."""
    conn = connect()
    if conn is None or run_id is None:
        return []
    try:
        rows = _rows(conn, "SELECT * FROM llm_calls WHERE run_id = ? ORDER BY id",
                     (int(run_id),))
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    return [dict(r) for r in rows]


def judgements_for(run_id: Optional[int], *, latest_only: bool = True) -> List[JudgementRow]:
    """The recorded judgement for a run — by default only the most recent batch."""
    conn = connect()
    if conn is None or run_id is None:
        return []
    try:
        sql = "SELECT * FROM judgements WHERE run_id = ?"
        params: Tuple = (int(run_id),)
        if latest_only:
            sql += (" AND batch = (SELECT batch FROM judgements WHERE run_id = ?"
                    " ORDER BY created DESC, id DESC LIMIT 1)")
            params = (int(run_id), int(run_id))
        rows = _rows(conn, sql + " ORDER BY analyst, priority, id", params)
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    return [_judgement_row(r) for r in rows]


def judgements_for_view(*, fingerprint: str = "", scope: str = "", factor: str = "",
                        limit_runs: int = 200) -> List[JudgementRow]:
    """
    Every recorded judgement for one view, across every run of it — the sampling pool.

    A single run answers one question once; the value of the audit trail is that the same
    question can be asked many times and the spread seen. This is the reader that makes that
    possible: it walks the runs recorded for this bundle/window/line and returns their
    judgements together, newest runs first, so the caller can count *samplings* rather than
    guess at them.

    Batches are returned whole and unfiltered on purpose. Whether two samplings are
    comparable — same prompt, same findings scope, same analysts — is a question about the
    question being asked, and belongs to whoever asks it, not to the storage layer.
    """
    conn = connect()
    if conn is None:
        return []
    try:
        run_ids = [int(r["id"]) for r in conn.execute(
            "SELECT id FROM runs WHERE fingerprint = ? AND scope = ? AND factor = ?"
            " ORDER BY id DESC LIMIT ?", (fingerprint, scope, factor, max(1, int(limit_runs))))]
        if not run_ids:
            return []
        placeholders = ",".join("?" * len(run_ids))
        rows = _rows(conn,
                     f"SELECT * FROM judgements WHERE run_id IN ({placeholders})"
                     " ORDER BY run_id DESC, batch DESC, analyst, priority, id",
                     tuple(run_ids))
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    return [_judgement_row(r) for r in rows]


def last_llm_batch(*, fingerprint: str = "", scope: str = "", factor: str = "") -> Dict[str, Any]:
    """
    The most recent recorded model-call batch for one view, raw replies included.

    The prompt tab was session-scoped, so a reload or a server restart left a reader
    staring at "nothing generated" next to a tally proving twenty samplings happened.
    The record already kept every call's cost and conclusions; with the raw reply and
    the run's diagnostics now stored beside them, this reads the newest batch back
    whole so the transparency view no longer depends on the browser that ran it.
    """
    conn = connect()
    if conn is None:
        return {}
    try:
        runs = conn.execute(
            "SELECT id FROM runs WHERE fingerprint = ? AND scope = ? AND factor = ?"
            " ORDER BY id DESC LIMIT 3", (fingerprint, scope, factor)).fetchall()
        for run in runs:
            latest = conn.execute(
                "SELECT batch FROM llm_calls WHERE run_id = ? AND raw_text != ''"
                " ORDER BY created DESC, id DESC LIMIT 1", (int(run["id"]),)).fetchone()
            if not latest:
                continue
            rows = _rows(conn,
                         "SELECT * FROM llm_calls WHERE run_id = ? AND batch = ?"
                         " ORDER BY id", (int(run["id"]), latest["batch"]))
            diag: Dict[str, Any] = {}
            for row in rows:
                try:
                    diag = json.loads(row["diag"] or "{}") or diag
                except (ValueError, TypeError):
                    pass
            return {"batch": latest["batch"], "calls": rows, "diag": diag}
    except sqlite3.Error:
        return {}
    finally:
        conn.close()
    return {}


def judgement_batches(run_id: Optional[int]) -> List[Dict[str, Any]]:
    """Every recorded batch for a run, oldest first — how often the model was asked."""
    conn = connect()
    if conn is None or run_id is None:
        return []
    try:
        rows = _rows(conn,
                     "SELECT batch, MIN(created) AS at, COUNT(*) AS items,"
                     " SUM(ok) AS ok_items, COUNT(DISTINCT analyst) AS analysts"
                     " FROM judgements WHERE run_id = ? GROUP BY batch ORDER BY MIN(created)",
                     (int(run_id),))
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    return [{"batch": r["batch"], "at": r["at"], "items": int(r["items"] or 0),
             "ok": int(r["ok_items"] or 0), "analysts": int(r["analysts"] or 0)} for r in rows]


def judgement_citations(run_id: Optional[int]) -> Dict[str, List[str]]:
    """
    Which findings the analysts cited, as ``finding id -> [recommendation ids]``.

    This is the seam the audit trail needs: "was this finding used" is otherwise a guess.
    It is the model's own account of its evidence, so an empty list means *the model did
    not say it used it*, which is not quite the same as it not having influenced anything.
    """
    out: Dict[str, List[str]] = {}
    for judgement in judgements_for(run_id):
        for citation in judgement.citations:
            out.setdefault(citation, []).append(
                f"{judgement.analyst}/{judgement.rec_id}" if judgement.rec_id else judgement.analyst)
    return out


def _judgement_row(row: sqlite3.Row) -> JudgementRow:
    return JudgementRow(
        id=int(row["id"]), run_id=int(row["run_id"]) if row["run_id"] is not None else None,
        batch=str(row["batch"]), analyst=str(row["analyst"]), rec_id=str(row["rec_id"]),
        priority=int(row["priority"] or 3), subject=str(row["subject"]),
        headline=str(row["headline"]),
        citations=[clean_citation(c) for c in _json_list(row["citations"])],
        unsourced=_json_list(row["unsourced"]), model=str(row["model"]),
        prompt_version=str(row["prompt_version"]), ok=bool(row["ok"]),
        error=str(row["error"]), created=str(row["created"]))


def report_citations(sha: str) -> Dict[str, List[str]]:
    """
    Which findings and recommendations the stored document says it used, by section.

    Emitted by the sections themselves as they wrote, so it answers "was this insight used
    in the report" without anyone guessing from the prose. An empty dict means the report
    was stored before citations were recorded — not that it used nothing.
    """
    conn = connect()
    if conn is None or not sha:
        return {}
    try:
        row = conn.execute("SELECT cited FROM reports WHERE sha = ? LIMIT 1",
                           (str(sha),)).fetchone()
    except sqlite3.Error:
        return {}
    finally:
        conn.close()
    if row is None:
        return {}
    try:
        payload = json.loads(row["cited"] or "{}")
    except json.JSONDecodeError:
        return {}
    return {str(k): [str(i) for i in (v or [])] for k, v in payload.items()} if isinstance(payload, dict) else {}


# ---------------------------------------------------------------------------
# purging — removal that leaves a record behind
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PurgeRow:
    """
    One deliberate removal.

    The point of keeping these is that "we never had it" and "we had it and removed it on
    9 November" are different statements about the evidence. The row names what went —
    counts, bundle, view, the report titles — not the content, which by definition is gone.
    """

    id: int
    kind: str
    ref: str
    actor: str
    detail: Dict[str, Any]
    created: str


def record_purge(*, kind: str, ref: Any, detail: Optional[Dict[str, Any]] = None,
                 actor: str = "user") -> Optional[int]:
    """
    Write the line saying something has been removed.

    This is the only sanctioned way for the application to make a deletion visible in the
    record, and it is called *before* the deletion wherever the order can be controlled: a
    crash between the two leaves a record claiming a purge that did not happen, which is
    the safe direction to be wrong in.
    """
    conn = connect()
    if conn is None:
        return None
    try:
        cursor = conn.execute(
            "INSERT INTO purges (kind, ref, actor, detail, created) VALUES (?,?,?,?,?)",
            (str(kind), str(ref), str(actor or "user"),
             json.dumps(detail or {}, default=str, sort_keys=True), _now()),
        )
        conn.commit()
        return int(cursor.lastrowid)
    except sqlite3.Error as exc:
        logger.warning(f"could not record purge of {kind} {ref}: {exc}")
        return None
    finally:
        conn.close()


def purge_log(*, limit: int = 20) -> List[PurgeRow]:
    """What has been deliberately removed, most recent first."""
    conn = connect()
    if conn is None:
        return []
    try:
        out: List[PurgeRow] = []
        for row in _rows(conn, "SELECT * FROM purges ORDER BY id DESC LIMIT ?", (int(limit),)):
            try:
                detail = json.loads(row["detail"] or "{}")
            except ValueError:
                detail = {}
            out.append(PurgeRow(id=int(row["id"]), kind=row["kind"], ref=row["ref"],
                                actor=row["actor"], detail=detail, created=row["created"]))
        return out
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def history_totals() -> Dict[str, Any]:
    """What the audit trail currently holds, so a purge can say what it will cost."""
    conn = connect()
    if conn is None:
        return {"enabled": False}
    out: Dict[str, Any] = {"enabled": True, "path": str(database_path())}
    try:
        for table in ("runs", "findings", "judgements", "decisions", "chats", "messages",
                      "reports", "purges"):
            out[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        out["file_bytes"] = database_path().stat().st_size if database_path().exists() else 0
        return out
    except sqlite3.Error:
        out["error"] = "the record could not be read"
        return out
    finally:
        conn.close()


def _report_paths(conn: sqlite3.Connection, run_id: int) -> List[Path]:
    """Stored report files for a run, restricted to the archive folder by construction."""
    keep, folder = [], reports_dir().resolve()
    for row in conn.execute("SELECT path FROM reports WHERE run_id = ?", (int(run_id),)).fetchall():
        raw = str(row["path"] or "")
        if not raw:
            continue
        try:
            resolved = Path(raw).resolve()
        except OSError:
            continue
        if folder in resolved.parents and resolved.exists():
            keep.append(resolved)
    return keep


def purge_runs(run_ids: Iterable[int], *, actor: str = "user") -> Dict[str, Any]:
    """
    Delete recorded runs and everything hanging off them, after recording that it happened.

    Deliberate and total: findings, judgements, decisions and the stored report — file
    included — go with the run, because a finding with no run has no bundle, no window and
    no method version, and a half-deleted audit trail is worse than a deleted one. The
    ``purges`` row naming the counts stays, so the trail still says what used to be there.
    """
    wanted = [int(r) for r in run_ids if str(r).strip()]
    gone: Dict[str, Any] = {"runs": [], "findings": 0, "judgements": 0, "decisions": 0,
                            "reports": 0, "files": 0}
    if not wanted:
        return gone
    conn = connect()
    if conn is None:
        gone["error"] = "the record is unavailable, so nothing was removed"
        return gone
    try:
        for run_id in wanted:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                continue
            titles = [str(r["name"]) for r in conn.execute(
                "SELECT name FROM reports WHERE run_id = ?", (run_id,)).fetchall()]
            counts = {
                "findings": conn.execute("SELECT COUNT(*) FROM findings WHERE run_id = ?",
                                         (run_id,)).fetchone()[0],
                "judgements": conn.execute("SELECT COUNT(*) FROM judgements WHERE run_id = ?",
                                           (run_id,)).fetchone()[0],
                "decisions": conn.execute("SELECT COUNT(*) FROM decisions WHERE run_id = ?",
                                          (run_id,)).fetchone()[0],
            }
            record_purge(kind="run", ref=run_id, actor=actor, detail={
                **counts,
                "reports": titles, "fingerprint": row["fingerprint"], "scope": row["scope"],
                "factor": row["factor"], "created": row["created"],
            })
            files = _report_paths(conn, run_id)
            shas = [str(r["sha"]) for r in conn.execute(
                "SELECT sha FROM reports WHERE run_id = ?", (run_id,)).fetchall()]
            for sha in shas:
                conn.execute("DELETE FROM report_blocks WHERE sha = ?", (sha,))
            conn.execute("DELETE FROM reports WHERE run_id = ?", (run_id,))
            conn.execute("DELETE FROM findings WHERE run_id = ?", (run_id,))
            conn.execute("DELETE FROM judgements WHERE run_id = ?", (run_id,))
            conn.execute("DELETE FROM decisions WHERE run_id = ?", (run_id,))
            conn.execute("DELETE FROM runs WHERE id = ?", (run_id,))
            removed = 0
            for path in files:
                try:
                    path.unlink()
                    removed += 1
                except OSError as exc:
                    logger.warning(f"stored report {path} could not be removed: {exc}")
            gone["runs"].append(int(run_id))
            gone["findings"] += int(counts["findings"])
            gone["judgements"] += int(counts["judgements"])
            gone["decisions"] += int(counts["decisions"])
            gone["reports"] += len(shas)
            gone["files"] += removed
        conn.commit()
        try:
            conn.execute("VACUUM")
        except sqlite3.Error:
            pass
        return gone
    except sqlite3.Error as exc:
        gone["error"] = f"the purge could not be completed: {exc}"
        return gone
    finally:
        conn.close()


def purge_conversations(chat_ids: Iterable[int], *, actor: str = "user") -> Dict[str, Any]:
    """Delete recorded Ask-the-Data conversations, recorded as they go."""
    wanted = [int(c) for c in chat_ids if str(c).strip()]
    gone: Dict[str, Any] = {"chats": [], "messages": 0}
    if not wanted:
        return gone
    conn = connect()
    if conn is None:
        gone["error"] = "the record is unavailable, so nothing was removed"
        return gone
    try:
        for chat_id in wanted:
            row = conn.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
            if row is None:
                continue
            messages = conn.execute("SELECT COUNT(*) FROM messages WHERE chat_id = ?",
                                    (chat_id,)).fetchone()[0]
            record_purge(kind="conversation", ref=chat_id, actor=actor, detail={
                "fingerprint": row["fingerprint"], "scope": row["scope"],
                "factor": row["factor"], "created": row["created"], "messages": messages})
            conn.execute("DELETE FROM messages WHERE chat_id = ?", (chat_id,))
            conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
            gone["chats"].append(int(chat_id))
            gone["messages"] += int(messages)
        conn.commit()
        return gone
    except sqlite3.Error as exc:
        gone["error"] = f"the purge could not be completed: {exc}"
        return gone
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Report Builder: section prompts and generated drafts
# ---------------------------------------------------------------------------
#: The scope key for the shared, editable default prompts — the ones a fresh bundle
#: copies from, and the ones a reviewer can revise once for every bundle.
GLOBAL_SCOPE = ""


def load_section_prompts(scope_key: str) -> List[Dict[str, Any]]:
    """
    The prompt catalogue for one scope, in order.

    ``scope_key`` is the bundle's content hash, or :data:`GLOBAL_SCOPE` for the
    shared defaults. An empty list means nothing has been saved for that scope —
    which is not the same as the catalogue being empty, because a scope with no
    rows should be seeded from the defaults by the caller.
    """
    conn = connect()
    if conn is None:
        return []
    try:
        rows = conn.execute(
            "SELECT section_id, title, prompt, included, position, updated "
            "FROM section_prompts WHERE scope_key = ? ORDER BY position, section_id",
            (scope_key,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def save_section_prompt(scope_key: str, section_id: str, *, title: str, prompt: str,
                        included: bool = True, position: int = 0) -> None:
    """Create or overwrite one section prompt in place (upsert)."""
    conn = connect()
    if conn is None:
        return
    try:
        conn.execute(
            "INSERT INTO section_prompts (scope_key, section_id, title, prompt, "
            "included, position, updated) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (scope_key, section_id) DO UPDATE SET "
            "title = excluded.title, prompt = excluded.prompt, "
            "included = excluded.included, position = excluded.position, "
            "updated = excluded.updated",
            (scope_key, section_id, title, prompt, 1 if included else 0,
             position, _now()))
        conn.commit()
    finally:
        conn.close()


def set_section_prompt_flag(scope_key: str, section_id: str, *,
                            included: Optional[bool] = None,
                            position: Optional[int] = None) -> None:
    """Change just the include flag or just the order slot of a stored prompt."""
    conn = connect()
    if conn is None:
        return
    try:
        if included is not None:
            conn.execute("UPDATE section_prompts SET included = ?, updated = ? "
                         "WHERE scope_key = ? AND section_id = ?",
                         (1 if included else 0, _now(), scope_key, section_id))
        if position is not None:
            conn.execute("UPDATE section_prompts SET position = ?, updated = ? "
                         "WHERE scope_key = ? AND section_id = ?",
                         (position, _now(), scope_key, section_id))
        conn.commit()
    finally:
        conn.close()


def delete_section_prompt(scope_key: str, section_id: str) -> None:
    conn = connect()
    if conn is None:
        return
    try:
        conn.execute("DELETE FROM section_prompts WHERE scope_key = ? AND section_id = ?",
                     (scope_key, section_id))
        conn.commit()
    finally:
        conn.close()


def replace_section_prompts(scope_key: str, sections: List[Dict[str, Any]]) -> None:
    """
    Overwrite a whole scope with ``sections`` — used when a bundle loads the global
    defaults, and when it is restored to them. Each dict needs section_id, title,
    prompt; included and position are optional.
    """
    conn = connect()
    if conn is None:
        return
    try:
        conn.execute("DELETE FROM section_prompts WHERE scope_key = ?", (scope_key,))
        for position, entry in enumerate(sections):
            conn.execute(
                "INSERT INTO section_prompts (scope_key, section_id, title, prompt, "
                "included, position, updated) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (scope_key, str(entry["section_id"]), str(entry.get("title") or ""),
                 str(entry.get("prompt") or ""), 1 if entry.get("included", True) else 0,
                 int(entry.get("position", position)), _now()))
        conn.commit()
    finally:
        conn.close()


def load_section_draft(scope_key: str, section_id: str) -> Optional[Dict[str, Any]]:
    """The generated text for one section, if one was ever generated for this scope."""
    conn = connect()
    if conn is None:
        return None
    try:
        row = conn.execute("SELECT * FROM section_drafts WHERE scope_key = ? "
                           "AND section_id = ?", (scope_key, section_id)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def save_section_draft(scope_key: str, section_id: str, *, prompt_sha: str,
                       cfg_sha: str, body: str,
                       diag: Optional[Dict[str, Any]] = None) -> None:
    """
    Store the text a section was generated to, with the two hashes that decide whether
    it is still current. A draft is reused only while its ``prompt_sha`` (the prompt as
    written) and ``cfg_sha`` (the analysis settings it was answered under) both still
    match the live view — the same staleness discipline as the report itself.
    """
    conn = connect()
    if conn is None:
        return
    try:
        conn.execute(
            "INSERT INTO section_drafts (scope_key, section_id, prompt_sha, cfg_sha, "
            "body, diag, created) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (scope_key, section_id) DO UPDATE SET "
            "prompt_sha = excluded.prompt_sha, cfg_sha = excluded.cfg_sha, "
            "body = excluded.body, diag = excluded.diag, created = excluded.created",
            (scope_key, section_id, prompt_sha, cfg_sha, body,
             json.dumps({str(k): str(v) for k, v in (diag or {}).items()},
                        ensure_ascii=False), _now()))
        conn.commit()
    finally:
        conn.close()


def delete_section_draft(scope_key: str, section_id: str) -> None:
    conn = connect()
    if conn is None:
        return
    try:
        conn.execute("DELETE FROM section_drafts WHERE scope_key = ? AND section_id = ?",
                     (scope_key, section_id))
        conn.commit()
    finally:
        conn.close()
