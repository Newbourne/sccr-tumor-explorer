"""Local saved analysis configurations, kept apart from registry records."""

from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3
from uuid import uuid4

from sccr.data.registry import ROOT

STORE = ROOT / "investigations.sqlite3"


def storage(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS investigations (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, notes TEXT NOT NULL, updated_at TEXT NOT NULL,
        dataset_sha256 TEXT NOT NULL, config TEXT NOT NULL
    )""")
    return db


def save_investigation(name, notes, config, dataset_sha256, *, investigation_id=None, path=None):
    if not name.strip():
        raise ValueError("Enter an investigation name.")
    identity = investigation_id or uuid4().hex
    with closing(storage(path or STORE)) as db, db:
        db.execute("""INSERT INTO investigations VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET name=excluded.name, notes=excluded.notes,
                updated_at=excluded.updated_at, dataset_sha256=excluded.dataset_sha256, config=excluded.config""",
            (identity, name.strip(), notes, datetime.now(timezone.utc).isoformat(),
             dataset_sha256, json.dumps(config, ensure_ascii=False)))
    return identity


def list_investigations(path=None):
    with closing(storage(path or STORE)) as db:
        return [{**dict(row), "config": json.loads(row["config"])} for row in db.execute(
            "SELECT * FROM investigations ORDER BY updated_at DESC, id",
        )]
