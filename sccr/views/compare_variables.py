"""Cohort cross-tabulation with record denominators and distinct-dog counts."""

import json

import altair as alt
import pandas as pd
import streamlit as st

from sccr.data.morphology_families import FAMILY_CODES, VERSION
from sccr.data.registry import AGE, ANATOMY, BEHAVIOR, DIAGNOSIS, DOG, MORPHOLOGY, MORPHOLOGY_CODE, identifier

COMPARE_VIEW = "Compare variables"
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
MEASURES = ("Records", "Row %", "Column %", "Distinct dogs")
DISPLAY_LIMIT = 15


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


def set_axes(rows, columns):
    st.session_state.update(compare_rows=rows, compare_columns=columns)


def show_cross_tab(data, rows, columns, measure, dog_total):
    all_rows = display_categories(data, "Row", rows)
    all_columns = display_categories(data, "Column", columns)
    row_order, column_order = all_rows[:DISPLAY_LIMIT], all_columns[:DISPLAY_LIMIT]
    shown = data[data["Row category"].isin(row_order) & data["Column category"].isin(column_order)].copy()
    if len(row_order) < len(all_rows) or len(column_order) < len(all_columns):
        st.caption(
            f"Showing {len(row_order)} of {len(all_rows)} rows and {len(column_order)} of {len(all_columns)} columns. "
            "The most frequent categories appear first. Percentages and CSV use the full selected cohort."
        )
    table = shown.pivot(index="Row category", columns="Column category", values=measure).reindex(
        index=row_order, columns=column_order,
    )
    if measure.endswith("%"):
        st.dataframe(table.apply(lambda series: series.map(
            lambda value: "Not available" if pd.isna(value) else f"{value:.2f}%",
        )), width="stretch")
    else:
        st.dataframe(table, width="stretch")
    tooltips = [alt.Tooltip("Row category:N", title=rows), alt.Tooltip("Column category:N", title=columns)]
    if measure.endswith("%"):
        axis = measure.split()[0]
        shown["n / N"] = shown["Records"].astype(str) + " / " + shown[f"{axis} records"].astype(str)
        shown["Percentage"] = shown[measure].map(lambda v: "Not available" if pd.isna(v) else f"{v:.2f}%")
        tooltips.extend(["n / N:N", "Percentage:N"])
    else:
        tooltips.append(alt.Tooltip(field=measure, type="quantitative"))
    chart = alt.Chart(shown).mark_rect(stroke="#111A1E", invalid=None).encode(
        x=alt.X("Column category:N", sort=column_order, title=columns, axis=alt.Axis(labelAngle=-35, labelLimit=150)),
        y=alt.Y("Row category:N", sort=row_order, title=rows, axis=alt.Axis(labelLimit=240)),
        color=alt.condition(
            alt.FieldValidPredicate(field=measure, valid=True),
            alt.Color(field=measure, type="quantitative", scale=alt.Scale(
                range=["#24383D", "#237D73", "#63E0C4"], domain=[0, 100] if measure.endswith("%") else alt.Undefined,
            )),
            alt.value("#4C5159"),
        ), tooltip=tooltips,
    ).properties(height=alt.Step(29))
    st.altair_chart(chart, width="stretch")
    if measure == "Distinct dogs":
        st.caption(
            f"{dog_total:,} distinct dogs in the full cohort. A dog can appear in several cells. "
            "The CSV row, column and cohort dog totals count unique identifiers directly."
        )


def show_compare_variables(connection, cohort, metadata):
    st.subheader(COMPARE_VIEW)
    if "compare_rows" not in st.session_state:
        set_axes(AGE_LABEL, MORPHOLOGY_LABEL)
    first, second, third = st.columns(3)
    first.button("Age × Tumour morphology", on_click=set_axes, args=(AGE_LABEL, MORPHOLOGY_LABEL))
    second.button("Tumour morphology × Diagnostic method", on_click=set_axes, args=(MORPHOLOGY_LABEL, METHOD_LABEL))
    third.button("Swap variables", on_click=set_axes, args=(st.session_state.compare_columns, st.session_state.compare_rows))
    left, right = st.columns(2)
    rows = left.selectbox("Rows", [v for v in VARIABLES if v != st.session_state.compare_columns], key="compare_rows")
    columns = right.selectbox("Columns", [v for v in VARIABLES if v != rows], key="compare_columns")
    age_bands = st.multiselect("Limit to age bands", AGE_CATEGORIES, placeholder="All ages")
    measure = st.radio("Measure", MEASURES, horizontal=True)
    st.caption(
        "All global cohort filters apply. Select behaviour code /3 (value 3) in the sidebar for malignant records only. "
        "Select <1 year and 1–<2 years for ages 0 to <2."
    )
    with st.expander("Applied cohort filters", expanded=True):
        st.json({**{key: metadata[key] for key in (
            "filters", "search", "diagnosis_years", "age_years", "include_unknown_age", "site_code_prefix",
        )}, "comparison_age_bands": age_bands})
    data, record_total, dog_total = comparison_data(connection, cohort, rows, columns, age_bands)
    st.caption(
        f"{record_total:,} records · {dog_total:,} distinct dogs. "
        "This table describes the selected cohort. Associations do not imply causality, population risk or diagnostic accuracy."
    )
    if data.empty:
        st.info("No records match the selected filters.")
    else:
        show_cross_tab(data, rows, columns, measure, dog_total)
    export = data.assign(
        **{"Row variable": rows, "Column variable": columns, "Cohort records": record_total, "Cohort distinct dogs": dog_total},
    )
    left, right = st.columns(2)
    left.download_button(
        "Download complete CSV", export.to_csv(index=False, na_rep="Not available").encode("utf-8-sig"),
        "sccr-variable-comparison.csv", "text/csv",
    )
    right.download_button(
        "Download analysis settings",
        json.dumps({
            **metadata, "rows": rows, "columns": columns, "measure": measure,
            "age_bands": AGE_BANDS, "selected_age_bands": age_bands, "upper_age_bound_exclusive": True,
            "morphology_mapping_version": VERSION, "display_limit_per_axis": DISPLAY_LIMIT,
        }, ensure_ascii=False, indent=2),
        "sccr-variable-comparison.json", "application/json",
    )
