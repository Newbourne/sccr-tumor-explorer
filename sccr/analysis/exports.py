"""Self-contained exports with a script that replays the saved configuration."""

from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
from io import BytesIO
import json
from pathlib import Path
import platform
import re
import sqlite3
from struct import pack
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile
from zlib import crc32

import pandas as pd
from openpyxl.styles import Font, PatternFill

from sccr.analysis.methods import LIMITATION
from sccr.data.registry import ROOT

SOFTWARE_VERSION = "0.2.0"
LIBRARIES = ("pandas", "numpy", "scipy", "statsmodels", "altair", "streamlit", "openpyxl", "vl-convert-python")
REPLAY_SCRIPT = '''"""Run with: python reproduce.py path/to/tumors.sqlite3."""
import hashlib
import json
from contextlib import closing
from pathlib import Path
import sys

from sccr.analysis.runner import run_analysis
from sccr.data.registry import connect

config = json.loads(Path(__file__).with_name("analysis.json").read_text(encoding="utf-8"))
dataset = Path(sys.argv[1])
with dataset.open("rb") as source:
    digest = hashlib.sha256()
    for block in iter(lambda: source.read(1024 * 1024), b""):
        digest.update(block)
if digest.hexdigest() != config["dataset_sha256"]:
    raise SystemExit("The SQLite snapshot does not match the original analysis.")
with closing(connect(dataset)) as db, db:
    db.execute("BEGIN")
    analysis = run_analysis(db, config)
output = Path("reproduced-results")
output.mkdir(exist_ok=True)
for name, table in analysis["tables"].items():
    table.to_csv(output / (name + ".csv"), index=True, encoding="utf-8-sig")
print(json.dumps(analysis["counts"], indent=2))
'''


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def export_config(config, result, path):
    return {
        **config, "analysis_date_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_sha256": sha256(path), "software_version": SOFTWARE_VERSION,
        "versions": {"Python": platform.python_version(), "SQLite": sqlite3.sqlite_version,
                     **{name: version(name) for name in LIBRARIES}},
        "missing_data": "Variable-specific valid denominators for Table 1. Complete cases for inference; no imputation.",
        "counts": result["counts"], "assumptions": result["assumptions"], "limitations": LIMITATION,
    }


def summary_text(config):
    return (
        f"Research question: {config['question'] or 'Unspecified'}\n"
        f"Design: {config['intent']} · {config['unit']}\n"
        f"Method: {config['method']} · alpha {config['alpha']} · confidence {config['confidence']:.1%}\n"
        f"Date: {config['analysis_date_utc']}\n"
        f"Snapshot SHA-256: {config['dataset_sha256']}\n"
        f"Population and exclusions: {config['counts']}\n"
        f"Variables: {config['types']}\nReferences: {config['references']}\n"
        f"Missing data: {config['missing_data']}\n"
        f"Correction: {config['correction']} within the post-hoc or correlation family.\n"
        f"Assumptions: {' '.join(config['assumptions'])}\n"
        f"Limitations: {config['limitations']}\n"
        "The JSON records complete filters, cohort definitions, software versions and settings. "
        "Install the recorded dependencies and run the bundled script against the exact SQLite snapshot.\n"
    )


def csv_results(result, config=None):
    tables = [
        table.reset_index().assign(Table=name) for name, table in result["tables"].items()
    ]
    if config:
        tables.append(pd.DataFrame([
            {"Table": "Methods", "Setting": key, "Value": json.dumps(value, ensure_ascii=False)}
            for key, value in config.items()
        ]))
    return pd.concat(tables, ignore_index=True).to_csv(index=False).encode("utf-8-sig")


def image_metadata(png, svg, config):
    metadata = json.dumps(config, ensure_ascii=False)
    chunk = b"iTXt" + b"SCCR analysis\0\0\0\0\0" + metadata.encode("utf-8")
    # The PNG signature and mandatory IHDR occupy the first 33 bytes.
    png = png[:33] + pack(">I", len(chunk) - 4) + chunk + pack(">I", crc32(chunk)) + png[33:]
    svg = re.sub(r"(<svg\b[^>]*>)", lambda match: f"{match[0]}<metadata>{escape(metadata)}</metadata>", svg, count=1)
    return png, svg


def excel_results(result, config):
    output = BytesIO()
    config_rows = [{"Setting": key, "Value": json.dumps(value, ensure_ascii=False)} for key, value in config.items()]
    with pd.ExcelWriter(output, engine="openpyxl") as book:
        pd.DataFrame(config_rows).to_excel(book, sheet_name="Methods", index=False, freeze_panes=(1, 0))
        for name, table in result["tables"].items():
            table.to_excel(book, sheet_name=name[:31], index=not isinstance(table.index, pd.RangeIndex), freeze_panes=(1, 1))
        for sheet in book.sheets.values():
            sheet.auto_filter.ref = sheet.dimensions
            for cell in sheet[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="285A48")
            for column in sheet.columns:
                width = min(46, max(12, max(len(str(cell.value or "")) for cell in column) + 2))
                sheet.column_dimensions[column[0].column_letter].width = width
    return output.getvalue()


def replay_bundle(result, config, chart_spec=None):
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as bundle:
        bundle.writestr("analysis.json", json.dumps(config, ensure_ascii=False, indent=2))
        bundle.writestr("methods.txt", summary_text(config))
        bundle.writestr("results.csv", csv_results(result, config))
        bundle.writestr("summary.xlsx", excel_results(result, config))
        bundle.writestr("reproduce.py", REPLAY_SCRIPT)
        bundle.writestr("requirements.txt", "\n".join(f"{n}=={config['versions'][n]}" for n in LIBRARIES) + "\n")
        for name in (
            "sccr/__init__.py",
            "sccr/analysis/__init__.py", "sccr/analysis/runner.py", "sccr/analysis/methods.py",
            "sccr/data/__init__.py", "sccr/data/cohorts.py", "sccr/data/registry.py",
        ):
            bundle.write(ROOT / name, name)
        if chart_spec is not None:
            bundle.writestr("chart.vl.json", json.dumps(chart_spec, ensure_ascii=False))
    return output.getvalue()
