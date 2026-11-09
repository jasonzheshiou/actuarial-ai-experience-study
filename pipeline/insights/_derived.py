"""
_derived.py — what has already been worked out, kept in SQLite rather than in a browser.

Everything the dashboard computes used to live in ``st.session_state``: close the tab and
250,000 exposure rows, twenty derived frames and eleven seconds of statistics were gone,
and the next refresh paid for them again. The record in ``_records.py`` kept the
*conclusions* but not the working, so there was nothing to retrieve. This module keeps the
working.

Design rules, in the order they matter:

* **No Streamlit.** Nothing here imports it and nothing here needs it. A script, a pytest
  run or a cron job computes the same frames through the same door, and the dashboard is
  one more client rather than a requirement of the modelling.
* **A row is the identity of its inputs.** The key is a hash of the bundle's files, the
  analysis configuration, the code that does the arithmetic and the libraries it runs on.
  Same inputs, same key, instant retrieval. Different inputs, different key — so nothing
  is ever *updated* here, only added, and a row cannot be stale in the way a mutable cache
  goes stale.
* **Nothing is deleted automatically.** Old identities are not wrong, they are old. Storage
  is cheap and a demo that throws away its own history teaches nothing. Removal is a
  deliberate act, done by a person in **Records and purging**, and it is itself recorded:
  a purge writes a line into the history database before it removes anything, so the
  record shows what used to be there.
* **It never raises.** A missing file, a locked database, a read-only mount: the answer is
  "nothing stored, compute it", logged once. A cache that can fail must not be able to
  take the dashboard down with it.

Two kinds of row: ``frames`` (the loader and transform output for one bundle under one
configuration) and ``result`` (the statistical screen for one view of those frames, which
additionally depends on the measure and factor on the sidebar).
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

from pipeline.helpers._logging import get_logger

logger = get_logger("insights.derived")

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PATH = REPO_ROOT / "records" / "derived.sqlite3"
SCHEMA_VERSION = 1

#: Code whose output these rows describe. Editing any of it invalidates every identity,
#: which is the honest way to avoid a "bump the version number" ritual nobody performs.
#: Everything whose bytes can change a stored result: the loaders and transforms that make
#: the frames, the statistics engine, and every helper they lean on — including the bundle
#: reader, which is where a frame's rows are actually chosen. Whole directories rather than
#: a hand-picked list because a hand-picked list is forgotten the first time a file is added.
CODE_PATHS = ("pipeline/transforms", "pipeline/loaders", "pipeline/insights/stats",
              "pipeline/helpers")

#: Frames are stored as tables, and a table name in SQLite cannot be bound as a parameter.
#: Names are checked against this before interpolation, so nothing user-supplied reaches DDL.
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_]{1,60}$")

#: Identities removed in this process. A purge that is immediately undone by the next
#: screen refresh is not a purge, and a live session still holds the frames in memory — so
#: a removed identity is refused for the life of the process. Rebuilding after a restart
#: stores it again, which is a new decision rather than a relapse.
_PURGED: set = set()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inputs (
    identity       TEXT PRIMARY KEY,
    kind           TEXT NOT NULL,
    bundle_dir     TEXT NOT NULL DEFAULT '',
    fingerprint    TEXT NOT NULL DEFAULT '',
    bundle_sha     TEXT NOT NULL DEFAULT '',
    code_sha       TEXT NOT NULL DEFAULT '',
    env_sha        TEXT NOT NULL DEFAULT '',
    config         TEXT NOT NULL DEFAULT '{}',
    scope          TEXT NOT NULL DEFAULT '',
    factor         TEXT NOT NULL DEFAULT '',
    method_version TEXT NOT NULL DEFAULT '',
    note           TEXT NOT NULL DEFAULT '',
    bytes          INTEGER NOT NULL DEFAULT 0,
    hits           INTEGER NOT NULL DEFAULT 0,
    created        TEXT NOT NULL,
    last_hit       TEXT
);
CREATE INDEX IF NOT EXISTS inputs_kind ON inputs (kind, created);
CREATE TABLE IF NOT EXISTS files (
    identity  TEXT NOT NULL,
    name      TEXT NOT NULL,
    size      INTEGER NOT NULL,
    mtime_ns  INTEGER NOT NULL,
    sha       TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (identity, name)
);
CREATE TABLE IF NOT EXISTS frames (
    identity   TEXT NOT NULL,
    name       TEXT NOT NULL,
    table_name TEXT NOT NULL,
    rows       INTEGER NOT NULL DEFAULT 0,
    dtypes     TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (identity, name)
);
CREATE TABLE IF NOT EXISTS scalars (
    identity  TEXT PRIMARY KEY,
    payload   BLOB NOT NULL,
    created   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS results (
    identity  TEXT PRIMARY KEY,
    source    TEXT NOT NULL,
    run_id    INTEGER,
    payload   BLOB NOT NULL,
    findings  INTEGER NOT NULL DEFAULT 0,
    ms        REAL,
    created   TEXT NOT NULL
);
"""


# ---------------------------------------------------------------------------
# configuration and connection
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DerivedConfig:
    """Where computed results live, and whether keeping any is switched on."""

    enabled: bool = True
    path: Path = DEFAULT_PATH


def load_derived_config(overrides: Optional[Dict[str, Any]] = None) -> DerivedConfig:
    """
    Read ``[derived]`` from ``config.toml``. Never raises: an unreadable stanza means the
    default file, because a slow dashboard is survivable and a startup that stops is not.
    """
    enabled, raw_path = True, str(DEFAULT_PATH)
    try:
        from pipeline.helpers._config import read_config_toml

        table = read_config_toml().get("derived") or {}
        if isinstance(table, dict):
            if table.get("enabled") is not None:
                enabled = str(table.get("enabled")).strip().lower() not in ("0", "false", "no", "off")
            if table.get("path"):
                raw_path = str(table.get("path")).strip()
    except Exception as exc:  # noqa: BLE001 - config must never break a screen
        logger.warning(f"[derived] config unreadable, using defaults: {exc}")
    if overrides:
        enabled = bool(overrides.get("enabled", enabled))
        raw_path = str(overrides.get("path") or raw_path)

    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = REPO_ROOT / path
    return DerivedConfig(enabled=enabled, path=path)


def enabled() -> bool:
    return load_derived_config().enabled


def database_path(cfg: Optional[DerivedConfig] = None) -> Path:
    return (cfg or load_derived_config()).path


def connect(cfg: Optional[DerivedConfig] = None) -> Optional[sqlite3.Connection]:
    """
    Open the store, creating file and schema on first use. ``None`` means "compute it",
    and every caller has exactly that one failure mode to handle.
    """
    cfg = cfg or load_derived_config()
    if not cfg.enabled:
        return None
    try:
        cfg.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(cfg.path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.executescript(_SCHEMA)
        conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('schema', ?)",
                     (str(SCHEMA_VERSION),))
        conn.commit()
        return conn
    except (sqlite3.Error, OSError) as exc:
        logger.warning(f"derived store unavailable at {cfg.path}: {exc}")
        return None


def is_empty(conn: Optional[sqlite3.Connection] = None) -> bool:
    """True when nothing has been stored yet — used to explain a slow first pass."""
    conn = conn or connect()
    if conn is None:
        return True
    try:
        return conn.execute("SELECT COUNT(*) FROM inputs").fetchone()[0] == 0
    except sqlite3.Error:
        return True


# ---------------------------------------------------------------------------
# identity: what a row is a picture of
# ---------------------------------------------------------------------------

_BUNDLE_MEMO: Dict[str, Tuple[str, str]] = {}


def bundle_signature(bundle_dir: Any) -> Tuple[str, str]:
    """
    ``(fast, content)`` for every file in a bundle.

    ``fast`` is name + size + mtime, which costs about a millisecond and is what a rerun
    checks. ``content`` is a full SHA-256 of the bytes — 205 ms over a 64.5 MB bundle —
    and is only recomputed when the fast signature changes, so it is paid once per process
    per bundle rather than on every widget click. Reading the bytes is not paranoia: the
    bundle's own ``metadata.json`` fingerprint is written by the generator and does not
    move when someone replaces a parquet file in place, and a store that trusted it would
    serve old answers to new data.
    """
    path = Path(str(bundle_dir))
    key = str(path.resolve()) if path.exists() else str(path)
    try:
        files = sorted(p for p in path.rglob("*") if p.is_file())
    except OSError:
        return ("", "")
    fast = hashlib.sha256()
    for f in files:
        try:
            stat = f.stat()
            fast.update(f"{f.relative_to(path)}|{stat.st_size}|{stat.st_mtime_ns}".encode())
        except OSError:
            continue
    fast_hex = fast.hexdigest()[:16]
    memo = _BUNDLE_MEMO.get(key)
    if memo and memo[0] == fast_hex:
        return memo
    deep = hashlib.sha256()
    for f in files:
        try:
            deep.update(f.name.encode())
            with f.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1 << 20), b""):
                    deep.update(chunk)
        except OSError:
            continue
    pair = (fast_hex, deep.hexdigest()[:16])
    _BUNDLE_MEMO[key] = pair
    return pair


def file_rows(bundle_dir: Any) -> List[Tuple[str, int, int]]:
    """Per-file ``(name, size, mtime_ns)`` so a purge page can show what a row was made from."""
    path = Path(str(bundle_dir))
    out: List[Tuple[str, int, int]] = []
    if not path.exists():
        return out
    for f in sorted(p for p in path.rglob("*") if p.is_file()):
        try:
            stat = f.stat()
            out.append((str(f.relative_to(path)), stat.st_size, stat.st_mtime_ns))
        except OSError:
            continue
    return out


_CODE_MEMO: Dict[str, str] = {}


def code_signature() -> str:
    """
    Hash of the code that produced these numbers.

    A transform edit under an unchanged bundle would otherwise be invisible to every key
    in the system — the same hole that made *Refresh the dashboard* necessary. Reading the
    ~60 module files that can matter costs a few milliseconds, so it can be checked on
    every call rather than remembered at review time.
    """
    key = "code"
    if key in _CODE_MEMO:
        return _CODE_MEMO[key]
    digest = hashlib.sha256()
    for entry in CODE_PATHS:
        target = REPO_ROOT / entry
        files = sorted(target.glob("*.py")) if target.is_dir() else ([target] if target.exists() else [])
        for f in files:
            try:
                digest.update(str(f.relative_to(REPO_ROOT)).encode())
                digest.update(f.read_bytes())
            except OSError:
                continue
    digest.update(b"|method=" + _method_version().encode())
    value = digest.hexdigest()[:16]
    _CODE_MEMO[key] = value
    return value


def env_signature() -> str:
    """Library versions, because a scipy upgrade moves a p-value and no config field shows it."""
    import numpy
    import pandas
    import scipy

    return hashlib.sha256(
        f"pandas {pandas.__version__}|numpy {numpy.__version__}|scipy {scipy.__version__}".encode()
    ).hexdigest()[:12]


def _method_version() -> str:
    try:
        from pipeline.insights import _records

        return _records.method_version()
    except Exception:  # noqa: BLE001 - the version is decoration if the record is unavailable
        return "unknown"


def frames_identity(*, bundle_dir: Any, fingerprint: str = "",
                    config: Any = None, conn: Optional[sqlite3.Connection] = None) -> str:
    """
    Identity of the working: bundle bytes + analysis configuration + code + libraries.

    The study window is inside ``config``, so a narrower window is a different row and
    going back to the full window is a retrieval rather than a recalculation. What is
    deliberately *not* here is the sidebar's measure and factor: slicing a frame does not
    change how it was built.
    """
    from pipeline.helpers._cache import AnalysisConfig

    cfg = config if isinstance(config, AnalysisConfig) else AnalysisConfig.from_store(None)
    fast, content = bundle_signature(bundle_dir)
    payload = json.dumps({
        "bundle": content or fast,
        "fingerprint": str(fingerprint or ""),
        "config": cfg.signature(),
        "code": code_signature(),
        "env": env_signature(),
        "schema": SCHEMA_VERSION,
    }, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def result_identity(source: str, *, scope: str, factor: str) -> str:
    """The screen's identity: the working it was run against, plus the measure and factor."""
    payload = json.dumps({"source": source, "scope": str(scope or ""), "factor": str(factor or "")},
                         sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# storing and retrieving frames
# ---------------------------------------------------------------------------

def _table_for(identity: str, name: str) -> Optional[str]:
    if not _SAFE_NAME.match(identity) or not _SAFE_NAME.match(name):
        return None
    return f"frame_{identity}_{name}"


def _encode(value: Any) -> Any:
    """
    A store value as JSON, without losing the difference between a tuple and a list.

    The store holds more than frames: where the bundle lives, what the bundle said about
    itself, which benefits it carries, whether recovery data was found, and the census of
    what was read. Those have to come back the same way or the screens downstream behave
    differently — a tuple compared against a list is simply not equal — so tuples, sets and
    paths are marked rather than flattened. Anything that cannot be represented is
    stringified rather than dropped, so it is still readable.
    """
    if isinstance(value, tuple):
        return {"__tuple__": [_encode(v) for v in value]}
    if isinstance(value, (set, frozenset)):
        return {"__set__": [_encode(v) for v in sorted(value, key=str)]}
    if isinstance(value, Path):
        return {"__path__": str(value)}
    if isinstance(value, dict):
        return {str(k): _encode(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_encode(v) for v in value]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def _decode(value: Any) -> Any:
    """The inverse of :func:`_encode`, forgiving about anything it does not recognise."""
    if isinstance(value, dict):
        if "__tuple__" in value:
            return tuple(_decode(v) for v in value["__tuple__"])
        if "__set__" in value:
            return {_decode(v) for v in value["__set__"]}
        if "__path__" in value:
            return Path(str(value["__path__"]))
        return {k: _decode(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_decode(v) for v in value]
    return value


def dump_scalars(mapping: Dict[str, Any]) -> Optional[bytes]:
    """The non-frame part of a working, as bytes. ``None`` if it cannot be represented."""
    try:
        return json.dumps(_encode(dict(mapping)), sort_keys=True).encode("utf-8")
    except (TypeError, ValueError):
        return None


def _quote(identifier: str) -> str:
    """A column or table name, safe to put in a statement. Doubled quotes, nothing else."""
    return '"' + str(identifier).replace('"', '""') + '"'


def _sql_value(value: Any) -> Any:
    """
    A cell as sqlite3 will accept it.

    The driver takes ``int``, ``float``, ``str``, ``bytes`` and ``None`` and nothing else,
    so a numpy ``int64`` or ``bool_`` fails with a message about unsupported types, and a
    ``NaT`` fails quietly by becoming a string. Booleans become 1 and 0 because SQLite has
    no boolean — which is exactly the drift the dtype manifest exists to undo on the way
    back out.
    """
    if value is None or value is pd.NaT:
        return None
    if isinstance(value, float) and value != value:          # NaN
        return None
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return float(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value)
    if isinstance(value, str):
        return value
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    return str(value)


def _write_frame(conn: sqlite3.Connection, table: str, frame: pd.DataFrame) -> int:
    """
    Write one frame as a table, in one prepared statement per chunk.

    ``DataFrame.to_sql`` looks like the obvious call and is not: without ``method="multi"``
    it inserts row by row through the DBAPI, which costs seconds for twenty frames, and
    with it the largest frames blow past SQLite's bind-parameter limit and store nothing at
    all. Handing ``executemany`` plain Python values is both fast and honest about types.
    """
    columns = [str(c) for c in frame.columns]
    if not columns:
        conn.execute(f"CREATE TABLE {_quote(table)} (empty TEXT)")
        return 0
    names = ", ".join(_quote(c) for c in columns)
    placeholders = ", ".join(["?"] * len(columns))
    conn.execute(f"DROP TABLE IF EXISTS {_quote(table)}")
    conn.execute(f"CREATE TABLE {_quote(table)} ({names})")
    body = [[_sql_value(value) for value in row]
            for row in frame.to_numpy(dtype=object, copy=False)]
    conn.executemany(f"INSERT INTO {_quote(table)} VALUES ({placeholders})", body)
    return len(body)


def store_frames(identity: str, frames: Dict[str, Any], *, bundle_dir: Any = "",
                 fingerprint: str = "", config: Any = None, note: str = "",
                 scalars: Optional[Dict[str, Any]] = None) -> int:
    """
    Write every DataFrame in ``frames`` as its own table, with a dtype manifest.

    Storing a frame as an ordinary SQL table means it can be opened and queried with any
    SQLite client, which is worth more than the 1 MB a binary format would save. The cost
    is that SQLite has no boolean type and 14 of these 20 frames would come back with
    ``MeetsMinCohort`` as an integer, so the manifest is stored with it and applied on read.
    """
    if identity in _PURGED:
        logger.info(f"derived: {identity} was purged in this session; not written back")
        return 0
    conn = connect()
    if conn is None:
        return 0
    written, total_bytes = 0, 0
    try:
        for name, frame in frames.items():
            if not isinstance(frame, pd.DataFrame) or not _SAFE_NAME.match(name):
                continue
            table = _table_for(identity, name)
            if table is None:
                continue
            try:
                _write_frame(conn, table, frame)
            except Exception as exc:  # noqa: BLE001 - one unusable frame must not lose the rest
                logger.warning(f"derived: {name} could not be stored: {exc}")
                continue
            dtypes = json.dumps({c: str(frame[c].dtype) for c in frame.columns})
            conn.execute(
                "INSERT OR REPLACE INTO frames (identity, name, table_name, rows, dtypes)"
                " VALUES (?,?,?,?,?)",
                (identity, name, table, int(len(frame)), dtypes),
            )
            written += 1
            total_bytes += int(frame.memory_usage(deep=True).sum().sum())
        conn.execute(
            "INSERT OR REPLACE INTO inputs (identity, kind, bundle_dir, fingerprint, bundle_sha,"
            " code_sha, env_sha, config, method_version, note, bytes, created)"
            " VALUES (?, 'frames', ?,?,?,?,?,?,?,?,?,?)",
            (identity, str(bundle_dir or ""), str(fingerprint or ""), bundle_signature(bundle_dir)[1],
             code_signature(), env_signature(), _config_json(config), _method_version(), note,
             total_bytes, _now()),
        )
        if scalars:
            blob = dump_scalars(scalars)
            if blob is not None:
                conn.execute("INSERT OR REPLACE INTO scalars (identity, payload, created)"
                             " VALUES (?,?,?)", (identity, blob, _now()))
        _note_files(conn, identity, bundle_dir)
        conn.commit()
        return written
    except (sqlite3.Error, OSError) as exc:
        logger.warning(f"derived store unavailable while writing frames: {exc}")
        return 0
    finally:
        conn.close()


def has_frames(identity: str) -> bool:
    """Whether this identity is already stored — so a rerun does not write the same work twice."""
    if not identity:
        return False
    conn = connect()
    if conn is None:
        return False
    try:
        return conn.execute("SELECT 1 FROM frames WHERE identity = ? LIMIT 1", (identity,)).fetchone() is not None
    except sqlite3.Error:
        return False
    finally:
        conn.close()


def load_frames(identity: str) -> Dict[str, pd.DataFrame]:
    """The frames for an identity, dtypes restored. Empty means "compute it"."""
    conn = connect()
    if conn is None:
        return {}
    try:
        rows = conn.execute("SELECT name, table_name, dtypes FROM frames WHERE identity = ?",
                            (identity,)).fetchall()
        out: Dict[str, pd.DataFrame] = {}
        for row in rows:
            table = row["table_name"]
            if not _SAFE_NAME.match(table):
                continue
            frame = pd.read_sql(f"SELECT * FROM {_quote(table)}", conn)
            wanted = json.loads(row["dtypes"] or "{}")
            for column, dtype in wanted.items():
                if column not in frame.columns or str(frame[column].dtype) == dtype:
                    continue
                try:
                    if dtype.startswith("datetime"):
                        frame[column] = pd.to_datetime(frame[column], errors="coerce")
                    else:
                        frame[column] = frame[column].astype(dtype)
                except (TypeError, ValueError):
                    pass
            out[row["name"]] = frame
        if out:
            touch(identity)
        return out
    except (sqlite3.Error, ValueError) as exc:
        logger.warning(f"derived frames unreadable for {identity}: {exc}")
        return {}
    finally:
        conn.close()


def has_scalars(identity: str) -> bool:
    """
    Whether the non-frame part of a working is stored too.

    It can be missing while the frames are present: a store written before the scalars were
    kept, or a pass that could not encode them. Either way the working looks complete until a
    retrieved view finds it has no idea which benefits the bundle carries, and the audit
    trail has no record of what was read. So the gap is checked and filled, not assumed.
    """
    if not identity:
        return False
    conn = connect()
    if conn is None:
        return False
    try:
        return conn.execute("SELECT 1 FROM scalars WHERE identity = ? LIMIT 1",
                            (identity,)).fetchone() is not None
    except sqlite3.Error:
        return False
    finally:
        conn.close()


def usable(identity: str) -> bool:
    """
    Whether a stored working can stand in for computing one.

    The frames are the bulk of a working but not all of it. The non-frame keys say which
    benefits the bundle carries, where it lives and whether recovery data was found, and the
    census among them is the only record of **which files produced those frames**. Retrieve
    a working without that and the screen is fine while the audit trail cannot name a single
    source — which is the one failure this dashboard is not allowed to have. So a row counts
    as usable only when the frames, the scalars and at least one recorded read are all there.
    """
    if not identity or identity in _PURGED:
        return False
    if not has_frames(identity) or not has_scalars(identity):
        return False
    census = load_scalars(identity).get("audit_census") or {}
    return bool(census.get("reads"))


def load_scalars(identity: str) -> Dict[str, Any]:
    """The non-frame keys that belonged to a stored working, decoded back to their types."""
    conn = connect()
    if conn is None or not identity:
        return {}
    try:
        row = conn.execute("SELECT payload FROM scalars WHERE identity = ?", (identity,)).fetchone()
        if row is None:
            return {}
        decoded = _decode(json.loads(bytes(row["payload"]).decode("utf-8")))
        return decoded if isinstance(decoded, dict) else {}
    except (sqlite3.Error, TypeError, ValueError):
        return {}
    finally:
        conn.close()


def store_result(identity: str, payload: Dict[str, Any], *, source: str = "",
                 scope: str = "", factor: str = "", run_id: Optional[int] = None,
                 ms: Optional[float] = None) -> bool:
    """The statistical screen for one view, whole — charts and evidence rows included."""
    if identity in _PURGED or (source and source in _PURGED):
        logger.info(f"derived: {identity} belongs to purged work; not written back")
        return False
    if not identity:
        logger.warning("derived: a result was offered with no identity; nothing stored")
        return False
    conn = connect()
    if conn is None:
        return False
    try:
        blob = json.dumps(payload, default=str).encode("utf-8")
        conn.execute(
            "INSERT OR REPLACE INTO results (identity, source, run_id, payload, findings, ms, created)"
            " VALUES (?,?,?,?,?,?,?)",
            (identity, source, run_id, blob, len(payload.get("findings") or []), ms, _now()),
        )
        conn.execute(
            "INSERT OR REPLACE INTO inputs (identity, kind, bundle_dir, fingerprint, bundle_sha,"
            " code_sha, env_sha, config, scope, factor, method_version, bytes, created)"
            " VALUES (?, 'result', '', '', '', ?, ?, '{}', ?, ?, ?, ?, ?)",
            (identity, code_signature(), env_signature(), str(scope or ""), str(factor or ""),
             _method_version(), len(blob), _now()),
        )
        conn.commit()
        return True
    except (sqlite3.Error, TypeError, ValueError) as exc:
        logger.warning(f"derived result not stored: {exc}")
        return False
    finally:
        conn.close()


def load_result(identity: str) -> Optional[Dict[str, Any]]:
    conn = connect()
    if conn is None:
        return None
    try:
        row = conn.execute("SELECT payload FROM results WHERE identity = ?", (identity,)).fetchone()
        if row is None:
            return None
        touch(identity)
        return json.loads(bytes(row["payload"]).decode("utf-8"))
    except (sqlite3.Error, ValueError) as exc:
        logger.warning(f"derived result unreadable for {identity}: {exc}")
        return None
    finally:
        conn.close()


def result_info(identity: str) -> Dict[str, Any]:
    """Where a stored result came from — when it was calculated, which run it became, how long it took."""
    conn = connect()
    if conn is None or not identity:
        return {}
    try:
        row = conn.execute("SELECT run_id, findings, ms, created FROM results WHERE identity = ?",
                           (identity,)).fetchone()
        if row is None:
            return {}
        return {"run_id": row["run_id"], "findings": int(row["findings"] or 0),
                "ms": float(row["ms"] or 0.0), "created": row["created"]}
    except sqlite3.Error:
        return {}
    finally:
        conn.close()


def touch(identity: str) -> None:
    conn = connect()
    if conn is None:
        return
    try:
        conn.execute("UPDATE inputs SET hits = hits + 1, last_hit = ? WHERE identity = ?",
                     (_now(), identity))
        conn.commit()
    except sqlite3.Error:
        pass
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# what is stored, and removing it
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Entry:
    """One stored identity, as the purge page shows it."""

    identity: str
    kind: str
    bundle_dir: str
    fingerprint: str
    scope: str
    factor: str
    config: Dict[str, Any]
    method_version: str
    created: str
    last_hit: Optional[str]
    hits: int
    frames: int
    rows: int
    bytes: int
    result: bool
    run_id: Optional[int]

    @property
    def window(self) -> str:
        start = str(self.config.get("study_start") or "")[:4]
        end = str(self.config.get("study_end") or "")[:4]
        return f"{start} to {end}" if start and end else "whole window"

    @property
    def size(self) -> str:
        return f"{self.bytes / 1e6:.1f} MB" if self.bytes else "—"

    @property
    def label(self) -> str:
        scope = self.scope or "whole book"
        factor = self.factor or "no factor"
        return f"{scope} · {factor} · {self.window}"


def entries(kind: Optional[str] = None) -> List[Entry]:
    """Every stored identity, newest first, with what it cost to keep."""
    conn = connect()
    if conn is None:
        return []
    try:
        sql = ("SELECT i.*, (SELECT COUNT(*) FROM frames f WHERE f.identity = i.identity) AS n_frames,"
               " (SELECT COALESCE(SUM(rows), 0) FROM frames f WHERE f.identity = i.identity) AS n_rows,"
               " (SELECT r.run_id FROM results r WHERE r.identity = i.identity) AS run_id,"
               " (SELECT 1 FROM results r WHERE r.identity = i.identity) AS has_result"
               " FROM inputs i" + (" WHERE i.kind = ?" if kind else "") + " ORDER BY i.created DESC, i.identity")
        params: Tuple = (kind,) if kind else ()
        out: List[Entry] = []
        for row in conn.execute(sql, params).fetchall():
            try:
                config = json.loads(row["config"] or "{}")
            except ValueError:
                config = {}
            out.append(Entry(
                identity=row["identity"], kind=row["kind"], bundle_dir=row["bundle_dir"],
                fingerprint=row["fingerprint"], scope=row["scope"], factor=row["factor"],
                config=config, method_version=row["method_version"], created=row["created"],
                last_hit=row["last_hit"], hits=int(row["hits"] or 0), frames=int(row["n_frames"] or 0),
                rows=int(row["n_rows"] or 0), bytes=int(row["bytes"] or 0),
                result=bool(row["has_result"]), run_id=row["run_id"],
            ))
        return out
    except sqlite3.Error as exc:
        logger.warning(f"derived entries unreadable: {exc}")
        return []
    finally:
        conn.close()


def totals() -> Dict[str, Any]:
    """Size of the file and what is in it — the numbers a purge decision is made on."""
    cfg = load_derived_config()
    conn = connect(cfg)
    out: Dict[str, Any] = {"enabled": cfg.enabled, "path": str(cfg.path),
                           "file_bytes": cfg.path.stat().st_size if cfg.path.exists() else 0,
                           "identities": 0, "frames": 0, "results": 0}
    if conn is None:
        return out
    try:
        out["identities"] = conn.execute("SELECT COUNT(*) FROM inputs").fetchone()[0]
        out["frames"] = conn.execute("SELECT COUNT(*) FROM frames").fetchone()[0]
        out["results"] = conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]
        return out
    except sqlite3.Error:
        return out
    finally:
        conn.close()


def purge(identities: Iterable[str]) -> Dict[str, Any]:
    """
    Remove stored identities for good, and say so in the history record first.

    The order is deliberate: the purge is written into ``history.sqlite3`` before anything
    is dropped, so the one thing that could be lost — knowledge that it existed — is not.
    Returns what went, which the caller puts on screen.
    """
    wanted = [str(i) for i in identities if _SAFE_NAME.match(str(i))]
    result: Dict[str, Any] = {"removed": [], "frames": 0, "reported": ""}
    if not wanted:
        return result
    conn = connect()
    if conn is None:
        result["reported"] = "the derived store is unavailable, so nothing was removed"
        return result

    from pipeline.insights import _records  # noqa: PLC0415 - audit line before deletion

    try:
        for identity in wanted:
            rows = conn.execute("SELECT table_name, name FROM frames WHERE identity = ?",
                                (identity,)).fetchall()
            for row in rows:
                if _SAFE_NAME.match(row["table_name"]):
                    conn.execute(f"DROP TABLE IF EXISTS {row['table_name']}")
            screens = [str(r["identity"]) for r in conn.execute(
                "SELECT identity FROM results WHERE source = ?", (identity,)).fetchall()]
            for screen in screens:
                _records.record_purge(kind="result", ref=screen,
                                      detail={"removed_with": identity}, actor="purge")
            conn.execute("DELETE FROM frames WHERE identity = ?", (identity,))
            conn.execute("DELETE FROM results WHERE identity = ? OR source = ?",
                         (identity, identity))
            conn.execute("DELETE FROM scalars WHERE identity = ?", (identity,))
            conn.execute("DELETE FROM files WHERE identity = ?", (identity,))
            gone = conn.execute("SELECT * FROM inputs WHERE identity = ?", (identity,)).fetchone()
            conn.execute("DELETE FROM inputs WHERE identity = ?", (identity,))
            _PURGED.add(identity)
            if gone is not None:
                result["removed"].append(identity)
                result["frames"] += len(rows)
                _records.record_purge(
                    kind=str(gone["kind"]), ref=identity,
                    detail={"bundle_dir": gone["bundle_dir"], "fingerprint": gone["fingerprint"],
                            "scope": gone["scope"], "factor": gone["factor"],
                            "created": gone["created"], "frames": len(rows),
                            "bytes": int(gone["bytes"] or 0), "hits": int(gone["hits"] or 0)},
                )
        conn.commit()
        try:
            conn.execute("VACUUM")
        except sqlite3.Error:
            pass
        result["reported"] = f"{len(result['removed'])} stored working{'s' if len(result['removed']) != 1 else ''} removed"
        return result
    except (sqlite3.Error, OSError) as exc:
        logger.warning(f"derived purge failed: {exc}")
        result["reported"] = f"the purge could not be completed: {exc}"
        return result
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def _config_json(config: Any) -> str:
    try:
        from dataclasses import asdict, is_dataclass

        if config is not None and is_dataclass(config):
            return json.dumps(asdict(config), sort_keys=True, default=str)
    except Exception:  # noqa: BLE001
        pass
    return "{}"


def _note_files(conn: sqlite3.Connection, identity: str, bundle_dir: Any) -> None:
    for name, size, mtime_ns in file_rows(bundle_dir):
        conn.execute("INSERT OR REPLACE INTO files (identity, name, size, mtime_ns) VALUES (?,?,?,?)",
                     (identity, name, size, mtime_ns))


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def describe(identity: str) -> str:
    """One line about an identity, for a caption or a confirmation prompt."""
    for entry in entries():
        if entry.identity == identity:
            return f"{entry.kind} · {entry.label} · {entry.size} · stored {entry.created}"
    return f"identity {identity} is not in the store"
