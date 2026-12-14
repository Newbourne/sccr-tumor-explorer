"""Validated cohort definitions, registry queries and local revision storage."""

from contextlib import closing
from datetime import datetime, timezone
import json
import math
import sqlite3
from uuid import uuid4

import pandas as pd

from sccr.data.registry import AGE, ANATOMY, BEHAVIOR, BREED, DIAGNOSIS, DOG, MORPHOLOGY, ROOT, SITE, SITE_CODE, cohort_where, identifier

COHORT_VIEW = "Cohort Builder"
STAT_VIEW = "Statistical Analysis"
STORE = ROOT / "cohorts.sqlite3"
DOG_KEY = "Animal ID"
COUNT_KEY = "Registry records per dog"
QUALIFYING = "Qualifying records per dog"
FIELDS = {
    "Age at diagnosis": (AGE, "Continuous"), "Age category": ("Age group", "Ordinal categorical"),
    "Breed": (BREED, "Nominal categorical"), "Sex": ("Sex", "Nominal categorical"),
    "Neutering status": ("Neutering status", "Nominal categorical"),
    "Tumour morphology": (MORPHOLOGY, "Nominal categorical"), "Topography code": (SITE_CODE, "Nominal categorical"),
    "Tumour topography": (SITE, "Nominal categorical"), "Anatomical region": (ANATOMY, "Nominal categorical"),
    "Tumour behaviour": (BEHAVIOR, "Ordinal categorical"), "Malignancy": (None, "Binary"),
    "Diagnostic method": ("Analysis", "Nominal categorical"), "Diagnosis year": (DIAGNOSIS, "Temporal"),
    "Sample origin": ("Sample origin", "Nominal categorical"), DOG_KEY: (DOG, "Nominal categorical"),
    COUNT_KEY: (None, "Continuous"),
}
NUMERIC = {"Age at diagnosis", "Diagnosis year", COUNT_KEY, "Tumour behaviour"}
OPERATORS = ("Equals", "Does not equal", "Greater than", "Less than", "At least", "At most", "Between",
             "Contains", "Does not contain", "Is one of", "Is not one of", "Is missing", "Is not missing")
UNITS = ("Tumour record", "Individual dog")
ANCHORS = ("First qualifying diagnosis", "Last qualifying diagnosis", "First qualifying malignant diagnosis")
EMPTY = {"join": "AND", "children": []}


def global_query(metadata):
    return cohort_where(
        metadata["search"], metadata["filters"], metadata["diagnosis_years"], metadata["age_years"],
        metadata["include_unknown_age"], metadata["site_code_prefix"],
    )


def field_expressions(connection):
    columns = {row[1] for row in connection.execute("PRAGMA table_info(tumors)")}
    fields = {label: identifier(raw) for label, (raw, _) in FIELDS.items() if raw in columns}
    if AGE in columns:
        age = identifier(AGE)
        fields["Age at diagnosis"] = f"CASE WHEN typeof({age}) IN ('integer','real') AND {age} >= 0 AND {age} < 1e999 THEN {age} END"
    if DIAGNOSIS in columns:
        fields["Diagnosis year"] = f"CAST(strftime('%Y', {identifier(DIAGNOSIS)}) AS INTEGER)"
    if "Age group" in columns:
        fields["Age category"] = f"CAST({identifier('Age group')} AS TEXT)"
    if BEHAVIOR in columns:
        fields["Malignancy"] = f"CASE CAST({identifier(BEHAVIOR)} AS TEXT) WHEN '3' THEN 'Malignant' WHEN '0' THEN 'Benign' END"
    if DOG in columns:
        dog = identifier(DOG)
        fields[DOG_KEY] = f"NULLIF(trim(CAST({dog} AS TEXT)), '')"
        fields[COUNT_KEY] = f"CASE WHEN ({fields[DOG_KEY]}) IS NOT NULL THEN COUNT(*) OVER (PARTITION BY {fields[DOG_KEY]}) END"
    return fields


def compile_rule(node, fields, depth=0, budget=None):
    if budget is None:
        budget = [100]
    budget[0] -= 1
    if not isinstance(node, dict) or depth > 5 or budget[0] < 0:
        raise ValueError("Rules must have at most 100 nodes and five nested levels.")
    if "children" in node:
        join, children = node.get("join"), node["children"]
        if join not in ("AND", "OR", "NOT") or not isinstance(children, list):
            raise ValueError("Invalid condition group.")
        if not children:
            if depth:
                raise ValueError("Add a condition to each nested group.")
            return "1", []
        parts = [compile_rule(child, fields, depth + 1, budget) for child in children]
        expression = "(" + (" AND " if join == "NOT" else f" {join} ").join(sql for sql, _ in parts) + ")"
        return ("NOT " + expression if join == "NOT" else expression), [v for _, values in parts for v in values]
    field, op, value = node.get("field"), node.get("op"), node.get("value")
    if not isinstance(field, str) or field not in fields or op not in OPERATORS:
        raise ValueError("Choose an available field and operator.")
    col = f"NULLIF(trim(CAST({identifier(field)} AS TEXT)), '')"
    if op in ("Is missing", "Is not missing"):
        return f"{col} IS {'NOT ' if op == 'Is not missing' else ''}NULL", []
    if op in ("Contains", "Does not contain"):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Enter text to match.")
        return f"COALESCE(instr(casefold({col}), ?) {'=' if op == 'Does not contain' else '>'} 0, 0)", [value.casefold()]
    values = value if op in ("Between", "Is one of", "Is not one of") else [value]
    if not isinstance(values, list) or not values or len(values) > 100:
        raise ValueError("Enter one or more values, up to 100 per condition.")
    if field in NUMERIC:
        try:
            values = [float(v) for v in values]
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(f"{field} requires numeric values.") from exc
        if not all(math.isfinite(v) for v in values):
            raise ValueError("Enter finite numbers.")
        col = f"CAST({col} AS REAL)"
    elif not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError("Enter non-empty text values.")
    if op == "Between":
        if len(values) != 2 or values[0] > values[1]:
            raise ValueError("Between needs an ordered lower and upper bound.")
        return f"COALESCE({col} BETWEEN ? AND ?, 0)", values
    if op in ("Is one of", "Is not one of"):
        placeholders = ",".join("?" for _ in values)
        return f"COALESCE({col} {'NOT ' if op == 'Is not one of' else ''}IN ({placeholders}), 0)", values
    operator = {"Equals": "=", "Does not equal": "<>", "Greater than": ">", "Less than": "<",
                "At least": ">=", "At most": "<="}[op]
    return f"COALESCE({col} {operator} ?, 0)", values


def validate_definition(definition, fields):
    if not isinstance(definition, dict) or definition.get("unit") not in UNITS or definition.get("anchor") not in ANCHORS:
        raise ValueError("Invalid cohort unit or index diagnosis rule.")
    if definition["unit"] == UNITS[1] and (DOG_KEY not in fields or "Diagnosis year" not in fields):
        raise ValueError("Dog-level cohorts require an animal identifier and diagnosis date.")
    if definition["unit"] == UNITS[1] and definition["anchor"] == ANCHORS[2] and "Malignancy" not in fields:
        raise ValueError("A malignant index diagnosis requires a behaviour field.")
    for key in ("include", "exclude"):
        if key not in definition:
            raise ValueError(f"Missing {key} group.")
        compile_rule(definition[key], fields)


def load_cohort(connection, cohort, definition):
    fields = field_expressions(connection)
    validate_definition(definition, fields)
    where, parameters = cohort
    include, a = compile_rule(definition["include"], fields)
    exclude, b = compile_rule(definition["exclude"], fields)
    if not definition["exclude"].get("children") and "children" in definition["exclude"]:
        exclude = "0"
    date = identifier(DIAGNOSIS) if "Diagnosis year" in fields else "NULL"
    projections = ", ".join(f"{expr} AS {identifier(label)}" for label, expr in fields.items())
    # Calculate registry counts before the global and builder filters.
    frame = pd.read_sql_query(
        f"""WITH eligible AS (SELECT id FROM tumors {where}),
        registry AS (SELECT id AS "Source row", date({date}) AS "Index date", {projections} FROM tumors),
        selected AS (SELECT registry.* FROM registry JOIN eligible ON eligible.id = registry."Source row"
                     WHERE ({include}) AND NOT ({exclude}))
        SELECT * FROM selected""", connection, params=(*parameters, *a, *b),
    )
    matching = frame
    if DOG_KEY in fields:
        frame = frame.assign(**{QUALIFYING: frame[DOG_KEY].map(frame[DOG_KEY].value_counts())})
    if definition["unit"] == UNITS[1]:
        frame = frame.dropna(subset=[DOG_KEY, "Index date"])
        if definition["anchor"] == ANCHORS[2]:
            frame = frame[frame["Malignancy"].eq("Malignant")]
        last = definition["anchor"] == ANCHORS[1]
        frame = frame.sort_values(["Index date", "Source row"], ascending=[not last, True]).drop_duplicates(DOG_KEY)
    return matching, frame


def overlap(frames):
    return [
        {"Cohort A": label, "Cohort B": other, "Unit": unit, "Shared": len(left & right),
         "Only A": len(left - right), "Only B": len(right - left),
         "Overlap (%)": 100 * len(left & right) / len(left | right) if left | right else None}
        for index, (label, frame) in enumerate(frames.items())
        for other, second in list(frames.items())[index + 1:]
        for unit, field in (("Tumour record", "Source row"), ("Individual dog", DOG_KEY))
        if field in frame and field in second
        for left, right in [(set(frame[field].dropna()), set(second[field].dropna()))]
    ]


def store_connection(path=None):
    db = sqlite3.connect(path or STORE)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS cohorts (
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, deleted_at TEXT
        );
        CREATE TABLE IF NOT EXISTS cohort_revisions (
            cohort_id TEXT NOT NULL REFERENCES cohorts(id), revision INTEGER NOT NULL,
            saved_at TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY (cohort_id, revision)
        );
    """)
    db.execute("PRAGMA foreign_keys = ON")
    return db


def save_cohort(payload, cohort_id=None, path=None, *, initial_id=None):
    if cohort_id is not None and initial_id is not None:
        raise ValueError("Choose either an existing cohort or an initial cohort ID.")
    now = datetime.now(timezone.utc).isoformat()
    with closing(store_connection(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if cohort_id is None:
            cohort_id = initial_id if initial_id is not None else uuid4().hex
            created = db.execute(
                "INSERT INTO cohorts VALUES (?, ?, NULL) ON CONFLICT(id) DO NOTHING",
                (cohort_id, now),
            )
            if not created.rowcount:
                return cohort_id
        elif not db.execute("SELECT 1 FROM cohorts WHERE id=? AND deleted_at IS NULL", (cohort_id,)).fetchone():
            raise ValueError("This cohort is no longer available.")
        # Leave previous definitions intact so a saved analysis can identify its original revision.
        db.execute("""INSERT INTO cohort_revisions
            SELECT ?, COALESCE(MAX(revision),0)+1, ?, ? FROM cohort_revisions WHERE cohort_id=?""",
                   (cohort_id, now, json.dumps(payload, ensure_ascii=False), cohort_id))
    return cohort_id


def list_cohorts(path=None, history=False):
    with closing(store_connection(path)) as db:
        return [
            {**json.loads(row["payload"]), "id": row["id"], "revision": row["revision"],
             "created_at": row["created_at"], "saved_at": row["saved_at"], "deleted_at": row["deleted_at"]}
            for row in db.execute("""SELECT c.id, c.created_at, c.deleted_at, r.revision, r.saved_at, r.payload
                FROM cohorts c JOIN cohort_revisions r ON r.cohort_id=c.id
                WHERE ? OR (c.deleted_at IS NULL AND r.revision =
                    (SELECT MAX(revision) FROM cohort_revisions WHERE cohort_id=c.id))
                ORDER BY r.saved_at DESC""", (history,))
        ]


def archive_cohort(cohort_id, path=None):
    with closing(store_connection(path)) as db, db:
        db.execute("UPDATE cohorts SET deleted_at=? WHERE id=?", (datetime.now(timezone.utc).isoformat(), cohort_id))
