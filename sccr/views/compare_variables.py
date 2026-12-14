"""Cohort cross-tabulation with record denominators and distinct-dog counts."""

import json

import altair as alt
import pandas as pd
import streamlit as st

from sccr.data.morphology_families import VERSION
from sccr.data.variable_comparison import (
    AGE_BANDS, AGE_CATEGORIES, AGE_LABEL, METHOD_LABEL, MORPHOLOGY_LABEL, VARIABLES,
    comparison_data, display_categories,
)
from sccr.views.context import research_context

COMPARE_VIEW = "Compare Variables"
MEASURES = ("Records", "Row %", "Column %", "Distinct dogs")
DISPLAY_LIMIT = 15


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
    age_bands = st.multiselect("Limit to age bands", AGE_CATEGORIES, placeholder="All ages", key="compare_age_bands")
    measure = st.radio("Measure", MEASURES, horizontal=True, key="compare_measure")
    st.caption(
        "All global cohort filters apply. Select /3 Malignant in the sidebar for malignant records only. "
        "Select <1 year and 1–<2 years for ages 0 to <2."
    )
    data, record_total, dog_total = comparison_data(connection, cohort, rows, columns, age_bands)
    research_context(metadata, record_total, dog_total,
                     criteria=[f"Analysis age bands: {', '.join(age_bands)}"] if age_bands else [])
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
