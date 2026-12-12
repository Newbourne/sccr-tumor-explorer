"""Local browser interface for the SCCR tumor dataset."""

from contextlib import closing
from html import escape
import math
import sqlite3

import streamlit as st

from sccr.views.cohort_builder import show_cohort_builder, show_revision_history, show_saved_cohorts
from sccr.data.cohorts import COHORT_VIEW, STAT_VIEW
from sccr.views.compare_variables import COMPARE_VIEW, show_compare_variables
from sccr.views.dog_timeline import TIMELINE_VIEW, open_dog_timeline, show_dog_timeline
from sccr.views.research import DIAGNOSTIC_VIEW, cohort_summary, csv_download, show_comparison, show_diagnostic_comparison, show_overview
from sccr.views.statistics import show_statistical_analysis
from sccr.data.registry import (
    AGE, BEHAVIOR, DATABASE, DIAGNOSIS, DISPLAY_FIELDS, DOG, FILTERS, ROOT,
    MORPHOLOGY, SITE, SORTS, cohort_where, connect, search,
)
from sccr.views.young_onset import YOUNG_VIEW, show_young_onset
from sccr.views.guide import show_user_guide, tutorial_controls
from sccr.views.context import (
    FIELD_HELP, FILTER_GROUPS, FILTER_LABELS, dataset_fingerprint, display_value,
    registry_controls, research_context, reset_filters,
)
from sccr.views.navigation import HELP_SECTIONS, HISTORY, HOME, OVERVIEW, RECORDS, SAVED_ANALYSES, SAVED_COHORTS, TEMPLATES, WIZARD, sidebar_navigation
from sccr.views.templates import show_templates
from sccr.views.wizard import show_wizard
from sccr.views.workspace import show_home, show_saved_analyses

PAGE_SIZE = 25
COLUMN_LABELS = ("Diagnosis", "Tumour site", "Topography code", "Morphology", "Breed", "Sex", "Behaviour")
FIELD_LABELS = {
    **dict(zip(DISPLAY_FIELDS, COLUMN_LABELS)),
    **FILTER_LABELS,
    "Date of birth": "Date of birth",
    "Breed section": "Breed section",
    "Neutering status": "Neutering status",
    "Dog unique identifier": "Dog identifier",
    "Tumor morphology type code": "Morphology code",
    "Tumor topography site": "Tumour topography site",
    AGE: "Age in years",
}
SORT_LABELS = (
    "Workbook order", "Newest diagnosis first", "Oldest diagnosis first", "Tumour site A to Z",
)


st.set_page_config(page_title="SCCR Tumor Explorer", page_icon="🔎", layout="wide")
st.html(ROOT / "sccr" / "views" / "theme.css")


def change_page(offset):
    st.session_state["page"] += offset


def cohort_controls(connection):
    options, bounds, source = registry_controls(dataset_fingerprint(), connection)
    years = ages = None
    include_unknown_age = False
    revision = st.session_state.get("filters_panel_revision", 0)
    with st.sidebar.container(key=f"global-filter-panel-{revision}"), st.expander(
        "Global exploration filters", expanded=st.session_state.get("filters_open", False),
    ):
        st.button("Reset global filters", on_click=reset_filters)
        query = st.text_input(
            "Search the cohort", placeholder="E.g. mammary, C50.9 or lipoma", key="query", max_chars=200,
            help="Search by tumour site, morphology, code or breed. Every word must appear in a searchable field.",
        )
        for group, fields in FILTER_GROUPS.items():
            st.markdown(f"**{group}**")
            for field, label in fields.items():
                st.multiselect(
                    label, options[field], key=field, placeholder="All values", help=FIELD_HELP.get(field),
                    format_func=lambda value, column=field: display_value(value, column),
                )
        site_code_prefix = st.text_input(
            "Topography code prefix", key="site_code_prefix", placeholder="C50.", max_chars=30,
            help="Matches the start of the topography code.",
        ).strip()
        st.markdown("**Diagnosis year and age**")
        if bounds[0] is not None and st.checkbox("Limit diagnosis year", key="limit_year"):
            year_min, year_max = int(bounds[0]), int(bounds[1])
            years = (
                st.slider("Diagnosis years", year_min, year_max, (year_min, year_max), key="years")
                if year_min < year_max else (year_min, year_max)
            )
        if bounds[2] is not None and st.checkbox("Limit age at diagnosis", key="limit_age"):
            age_min, age_max = math.floor(bounds[2]), math.ceil(bounds[3])
            ages = (
                st.slider("Age in years", float(age_min), float(age_max), (float(age_min), float(age_max)), step=0.5, key="ages")
                if age_min < age_max else (age_min, age_max)
            )
            include_unknown_age = st.checkbox("Include records without a numeric age", key="include_unknown_age")
    filters = {field: st.session_state[field] for field in FILTERS if st.session_state[field]}
    metadata = dict(
        source=source, search=query, filters=filters, diagnosis_years=years, age_years=ages,
        include_unknown_age=include_unknown_age, site_code_prefix=site_code_prefix,
    )
    return cohort_where(query, filters, years, ages, include_unknown_age, site_code_prefix), metadata


def render_records(connection, cohort):
    st.subheader("Matching records")
    sort = st.selectbox("Sort results", tuple(SORTS), format_func=dict(zip(SORTS, SORT_LABELS)).__getitem__)
    criteria = (cohort, sort)
    if st.session_state.get("criteria") != criteria:
        st.session_state.update(criteria=criteria, page=0)

    count, page, rows = search(connection, "", {}, sort, st.session_state["page"], PAGE_SIZE, where=cohort)
    st.session_state["page"] = page
    first, last = page * PAGE_SIZE + 1, page * PAGE_SIZE + len(rows)
    st.caption(f"Showing {first:,}–{last:,} of {count:,} records")
    table = [
        {"Source row": row["id"], **{
            label: (
                str(row[field])[:10] if field == DIAGNOSIS else display_value(row[field], field)
            ) if row[field] is not None else None
            for field, label in zip(DISPLAY_FIELDS, COLUMN_LABELS)
        }}
        for row in rows
    ]
    st.dataframe(table, hide_index=True, height=388, width="stretch")
    st.download_button(
        "Download all matching records", csv_download(connection, cohort),
        "sccr-cohort-records.csv", "text/csv",
    )
    previous, following, indicator = st.columns([1, 1, 4], vertical_alignment="center")
    previous.button("Previous page", disabled=page == 0, on_click=change_page, args=(-1,))
    following.button("Next page", disabled=last >= count, on_click=change_page, args=(1,))
    indicator.caption(f"Page {page + 1:,} of {(count + PAGE_SIZE - 1) // PAGE_SIZE:,}")

    st.subheader("Record details")
    by_id = {row["id"]: row for row in rows}
    selected = st.selectbox(
        "Choose a record from this page",
        list(by_id),
        index=None,
        placeholder="Select a record",
        format_func=lambda record_id: (
            f"Row {record_id:,} · {by_id[record_id][MORPHOLOGY] or by_id[record_id][SITE] or 'Tumour record'}"
        ),
    )
    if selected is not None:
        record = connection.execute("SELECT * FROM tumors WHERE id = ?", (selected,)).fetchone()
        dog_id = record[DOG]
        has_dog_id = dog_id is not None and bool(str(dog_id).strip())
        st.button(
            "Open dog timeline", disabled=not has_dog_id, on_click=open_dog_timeline, args=(dog_id,),
            help="This record has no dog identifier." if not has_dog_id else None,
        )
        fields = "".join(
            f"<div><dt>{escape(FIELD_LABELS.get(field, field))}</dt><dd>"
            f"{escape(display_value(record[field], field)) if record[field] is not None else '—'}</dd></div>"
            for field in record.keys() if field != "id"
        )
        st.markdown(f'<dl class="record-fields">{fields}</dl>', unsafe_allow_html=True)


def render_explorer(connection):
    view = sidebar_navigation()
    cohort, metadata = cohort_controls(connection)
    tutorial_controls()
    pages = {
        HOME: (show_home, connection, metadata),
        WIZARD: (show_wizard, connection, metadata),
        TEMPLATES: (show_templates,),
        COHORT_VIEW: (show_cohort_builder, connection, cohort, metadata),
        SAVED_COHORTS: (show_saved_cohorts, connection),
        SAVED_ANALYSES: (show_saved_analyses,),
        HISTORY: (show_revision_history,),
        STAT_VIEW: (show_statistical_analysis, connection, metadata),
        COMPARE_VIEW: (show_compare_variables, connection, cohort, metadata),
        YOUNG_VIEW: (show_young_onset, connection, metadata),
        TIMELINE_VIEW: (show_dog_timeline, connection, metadata),
        DIAGNOSTIC_VIEW: (show_diagnostic_comparison, connection, metadata),
    }
    if view in HELP_SECTIONS:
        show_user_guide(connection, metadata, view)
        return
    if view in pages:
        render, *args = pages[view]
        render(*args)
        return

    summary = cohort_summary(connection, cohort)
    st.subheader(view)
    research_context(metadata, summary["records"], summary["dogs"])
    if not summary["records"]:
        st.info("No records match. Clear a filter or broaden the search.")
        return

    if view in (OVERVIEW, "Temporal Trends"):
        show_overview(connection, cohort, summary, temporal_only=view == "Temporal Trends")
    elif view == "Breed Comparison":
        show_comparison(connection, cohort, metadata)
    elif view == RECORDS:
        render_records(connection, cohort)


if not DATABASE.is_file():
    st.info("Import the workbook to create the local database, then reload this page.")
    st.code("python import_data.py", language="powershell")
else:
    try:
        with closing(connect()) as database, database:
            database.execute("BEGIN")
            render_explorer(database)
    except sqlite3.Error:
        st.error("The local database could not be read. Re-run the import and reload this page.")
