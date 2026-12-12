"""Refresh the SQLite snapshot from the workbook."""

import argparse
from pathlib import Path

from sccr.data.registry import DATABASE, WORKBOOK, import_workbook


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path, nargs="?", default=WORKBOOK)
    args = parser.parse_args()
    print(f"Importing {args.workbook.name}...")
    count = import_workbook(args.workbook)
    print(f"Imported {count:,} records into {DATABASE.name}.")
