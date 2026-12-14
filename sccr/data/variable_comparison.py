"""Shared registry cross-tabulation and cohort denominators."""

import pandas as pd

from sccr.data.morphology_families import FAMILY_CODES
from sccr.data.registry import AGE, ANATOMY, BEHAVIOR, DIAGNOSIS, DOG, MORPHOLOGY, MORPHOLOGY_CODE, identifier

AGE_LABEL = "Age at diagnosis"
MORPHOLOGY_LABEL = "Tumour morphology"
METHOD_LABEL = "Diagnostic method"
AGE_BANDS = (
    ("<1 year", 0, 1), ("1–<2 years", 1, 2), ("2–<3 years", 2, 3),
    ("3–<6 years", 3, 6), ("6–<10 years", 6, 10), ("≥10 years", 10, None),
)
INVALID_AGE = "Missing or invalid age"
AGE_CATEGORIES = [band[0] for band in AGE_BANDS] + [INVALID_AGE]
MISSING = "Missing"


def sql_label(text):
    return "'" + text.replace("'", "''") + "'"


age = identifier(AGE)
age_cases = " ".join(
    f"WHEN {age} >= {lower} AND {age} < {upper if upper is not None else '1e999'} THEN {sql_label(label)}"
    for label, lower, upper in AGE_BANDS
)
code = identifier(MORPHOLOGY_CODE)
family_cases = " ".join(
    f"WHEN {code} IN ({', '.join(map(sql_label, codes))}) THEN {sql_label(family)}"
    for family, codes in FAMILY_CODES.items()
)
VARIABLES = {
    AGE_LABEL: f"CASE WHEN typeof({age}) IN ('integer', 'real') THEN CASE {age_cases} END END",
    MORPHOLOGY_LABEL: identifier(MORPHOLOGY),
    "Tumour family": f"CASE {family_cases} ELSE 'Unmapped' END",
    "Tumour behaviour": (
        f"CASE CAST({identifier(BEHAVIOR)} AS TEXT) "
        "WHEN '0' THEN '/0 Benign' WHEN '1' THEN '/1 Uncertain' "
        "WHEN '2' THEN '/2 In situ' WHEN '3' THEN '/3 Malignant' "
        f"ELSE CAST({identifier(BEHAVIOR)} AS TEXT) END"
    ),
    METHOD_LABEL: identifier("Analysis"),
    "Anatomical region": identifier(ANATOMY),
    "Breed group": identifier("Breed group"),
    "Sex": identifier("Sex"),
    "Diagnosis year": f"strftime('%Y', {identifier(DIAGNOSIS)})",
    "Sample origin": identifier("Sample origin"),
}


def comparison_data(connection, cohort, rows, columns, age_bands=()):
    if rows == columns:
        raise ValueError("Choose different variables for rows and columns.")
    where, parameters = cohort
    row_expr, col_expr = VARIABLES[rows], VARIABLES[columns]
    fallback_row = INVALID_AGE if rows == AGE_LABEL else MISSING
    fallback_col = INVALID_AGE if columns == AGE_LABEL else MISSING
    placeholders = ", ".join("?" for _ in age_bands)
    age_filter = f"WHERE age_band IN ({placeholders})" if age_bands else ""
    result = pd.read_sql_query(
        f"""WITH base AS (
            SELECT CASE WHEN trim(CAST(({row_expr}) AS TEXT)) <> '' THEN CAST(({row_expr}) AS TEXT) ELSE ? END AS row_category,
                   CASE WHEN trim(CAST(({col_expr}) AS TEXT)) <> '' THEN CAST(({col_expr}) AS TEXT) ELSE ? END AS column_category,
                   NULLIF(trim(CAST({identifier(DOG)} AS TEXT)), '') AS dog,
                   COALESCE(({VARIABLES[AGE_LABEL]}), ?) AS age_band
            FROM tumors {where}
        ), selected AS (
            SELECT row_category, column_category, dog FROM base {age_filter}
        )
        SELECT 'Cell' AS scope, row_category, column_category, COUNT(*) AS records,
               COUNT(DISTINCT dog) AS dogs FROM selected GROUP BY row_category, column_category
        UNION ALL
        SELECT 'Row', row_category, NULL, COUNT(*), COUNT(DISTINCT dog) FROM selected GROUP BY row_category
        UNION ALL
        SELECT 'Column', NULL, column_category, COUNT(*), COUNT(DISTINCT dog) FROM selected GROUP BY column_category
        UNION ALL
        SELECT 'Total', NULL, NULL, COUNT(*), COUNT(DISTINCT dog) FROM selected""",
        connection, params=(fallback_row, fallback_col, INVALID_AGE, *parameters, *age_bands),
    )
    total = result[result.scope.eq("Total")].iloc[0]
    row_totals = result[result.scope.eq("Row")].set_index("row_category")
    col_totals = result[result.scope.eq("Column")].set_index("column_category")
    cells = result[result.scope.eq("Cell")].drop(columns="scope")
    row_categories = AGE_CATEGORIES if rows == AGE_LABEL and not cells.empty else row_totals.index
    col_categories = AGE_CATEGORIES if columns == AGE_LABEL and not cells.empty else col_totals.index
    grid = pd.MultiIndex.from_product(
        [row_categories, col_categories], names=["row_category", "column_category"],
    ).to_frame(index=False).merge(cells, how="left", on=["row_category", "column_category"])
    grid[["records", "dogs"]] = grid[["records", "dogs"]].fillna(0).astype(int)
    for label, axis in (("Row", row_totals), ("Column", col_totals)):
        categories = grid[f"{label.lower()}_category"]
        denominator = categories.map(axis.records).fillna(0).astype(int)
        grid[f"{label} records"] = denominator
        grid[f"{label} distinct dogs"] = categories.map(axis.dogs).fillna(0).astype(int)
        grid[f"{label} %"] = 100 * grid.records / denominator.where(denominator.gt(0))
    return grid.rename(columns={
        "row_category": "Row category", "column_category": "Column category",
        "records": "Records", "dogs": "Distinct dogs",
    }), int(total.records), int(total.dogs)


def display_categories(data, axis, variable):
    totals = data.drop_duplicates(f"{axis} category")
    if variable == AGE_LABEL:
        return [label for label in AGE_CATEGORIES if label in set(totals[f"{axis} category"])]
    return totals.sort_values(
        [f"{axis} records", f"{axis} category"], ascending=[False, True],
    )[f"{axis} category"].tolist()
