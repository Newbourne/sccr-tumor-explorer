"""Import the SCCR workbook and query its local SQLite snapshot."""

from contextlib import closing
from datetime import date
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]
WORKBOOK = ROOT / "Dataset SCCR, 2008-2020.xlsx"
DATABASE = ROOT / "tumors.sqlite3"
SHEET = "Tumor data"
SITE = "Tumor topography site and subsite"
SITE_CODE = "Tumor topography code"
MORPHOLOGY = "Tumor morphology type term"
MORPHOLOGY_CODE = "Tumor morphology type code"
BREED = "Dog breed grouped"
DIAGNOSIS = "Date of diagnosis"
BEHAVIOR = "Tumor biological behavior"
ANATOMY = "Tumor topography part grouped"
MORPH_CATEGORY = "Tumor morphology category"
PRECISE_BREED = "Dog breed precise"
AGE = "Age (years)"
DOG = "Dog unique identifier"
FILTERS = (
    BREED, PRECISE_BREED, "Breed group", ANATOMY, SITE, MORPH_CATEGORY, MORPHOLOGY,
    BEHAVIOR, "Sex", "Analysis", "Sample origin", "Age group",
)
SEARCH_FIELDS = (SITE, SITE_CODE, MORPHOLOGY, MORPHOLOGY_CODE, BREED, PRECISE_BREED)
DISPLAY_FIELDS = (DIAGNOSIS, SITE, SITE_CODE, MORPHOLOGY, BREED, "Sex", BEHAVIOR)


def identifier(name):
    return '"' + name.replace('"', '""') + '"'


SORTS = {
    "Workbook order": "id",
    "Diagnosis date · newest first": f"{identifier(DIAGNOSIS)} DESC NULLS LAST, id",
    "Diagnosis date · oldest first": f"{identifier(DIAGNOSIS)} ASC NULLS LAST, id",
    "Tumor site · A to Z": f"{identifier(SITE)} COLLATE NOCASE NULLS LAST, id",
}


def import_workbook(source=WORKBOOK, destination=DATABASE):
    source = Path(source)
    destination = Path(destination)
    with NamedTemporaryFile(dir=destination.parent, prefix=".tumors-", delete=False) as file:
        temporary = Path(file.name)
    try:
        workbook = load_workbook(source, read_only=True, data_only=True)
        try:
            sheet = workbook[SHEET]
            headers = next(sheet.values)
            columns = [header for header in headers if header is not None]
            if not set((*DISPLAY_FIELDS, *FILTERS, *SEARCH_FIELDS, AGE, DOG)).issubset(columns):
                raise ValueError("The workbook is missing required Tumor data columns.")
            if tuple(columns) != headers[:len(columns)] or len(set(columns)) != len(columns):
                raise ValueError("Expected unique, contiguous headers in Tumor data.")

            def records():
                for row_number, values in enumerate(
                    sheet.iter_rows(min_row=2, max_col=len(columns), values_only=True), start=2
                ):
                    if any(value is not None for value in values):
                        yield (row_number, *(value.isoformat() if isinstance(value, date) else value for value in values))

            with closing(sqlite3.connect(temporary)) as connection, connection:
                definitions = [
                    f"{identifier(name)}{' TEXT' if name.endswith(' code') else ''}"
                    for name in columns
                ]
                connection.execute(f"CREATE TABLE tumors (id INTEGER PRIMARY KEY, {', '.join(definitions)})")
                placeholders = ", ".join("?" for _ in range(len(columns) + 1))
                cursor = connection.executemany(f"INSERT INTO tumors VALUES ({placeholders})", records())
                count = cursor.rowcount
                if not count:
                    raise ValueError("No tumor records were found.")
                for index, field in enumerate((*FILTERS, DIAGNOSIS)):
                    connection.execute(f"CREATE INDEX tumor_filter_{index} ON tumors ({identifier(field)})")
                connection.execute("CREATE TABLE source (filename TEXT, imported_at TEXT)")
                connection.execute("INSERT INTO source VALUES (?, CURRENT_TIMESTAMP)", (source.name,))
        finally:
            workbook.close()
        temporary.replace(destination)
        return count
    finally:
        temporary.unlink(missing_ok=True)


def connect(path=DATABASE):
    connection = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.create_function("casefold", 1, lambda value: str(value).casefold() if value is not None else "", deterministic=True)
    return connection


def filter_options(connection):
    return {
        field: [
            row[0] for row in connection.execute(
                f"SELECT DISTINCT {identifier(field)} FROM tumors "
                f"WHERE {identifier(field)} IS NOT NULL ORDER BY {identifier(field)} COLLATE NOCASE"
            )
        ]
        for field in FILTERS
    }


def cohort_where(query, filters, years=None, ages=None, include_unknown_age=False, site_code_prefix=""):
    clauses, parameters = [], []
    for term in query.casefold().split():
        checks = [f"instr(casefold({identifier(field)}), ?) > 0" for field in SEARCH_FIELDS]
        clauses.append(f"({' OR '.join(checks)})")
        parameters.extend([term] * len(checks))
    for field in FILTERS:
        selected = filters.get(field, [])
        if selected:
            placeholders = ", ".join("?" for _ in selected)
            clauses.append(f"{identifier(field)} IN ({placeholders})")
            parameters.extend(selected)
    if prefix := site_code_prefix.strip().casefold():
        clauses.append(f"instr(casefold({identifier(SITE_CODE)}), ?) = 1")
        parameters.append(prefix)
    if years is not None:
        clauses.append(f"({identifier(DIAGNOSIS)} >= ? AND {identifier(DIAGNOSIS)} < ?)")
        parameters.extend((str(years[0]), str(years[1] + 1)))
    if ages is not None:
        age = identifier(AGE)
        numeric = f"typeof({age}) IN ('real', 'integer')"
        clause = f"({numeric} AND {age} BETWEEN ? AND ?)"
        if include_unknown_age:
            clause = f"({clause} OR NOT ({numeric}))"
        clauses.append(clause)
        parameters.extend(ages)
    return (f"WHERE {' AND '.join(clauses)}" if clauses else ""), parameters


def search(connection, query, filters, sort, page, page_size, where=None):
    where, parameters = cohort_where(query, filters) if where is None else where
    count = connection.execute(f"SELECT COUNT(*) FROM tumors {where}", parameters).fetchone()[0]
    page = min(page, max(0, (count - 1) // page_size))
    columns = ", ".join(map(identifier, DISPLAY_FIELDS))
    rows = connection.execute(
        f"SELECT id, {columns} FROM tumors {where} ORDER BY {SORTS[sort]} LIMIT ? OFFSET ?",
        (*parameters, page_size, page * page_size),
    ).fetchall()
    return count, page, rows
