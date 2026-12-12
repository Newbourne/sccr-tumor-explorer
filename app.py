"""Local browser interface for the SCCR tumor dataset."""

from contextlib import closing
from html import escape
import math
import sqlite3

import streamlit as st

from sccr.views.cohort_builder import show_cohort_builder
from sccr.data.cohorts import COHORT_VIEW, STAT_VIEW
from sccr.views.compare_variables import COMPARE_VIEW, show_compare_variables
from sccr.views.dog_timeline import TIMELINE_VIEW, open_dog_timeline, show_dog_timeline
from sccr.views.research import DIAGNOSTIC_VIEW, cohort_summary, csv_download, show_comparison, show_diagnostic_comparison, show_overview
from sccr.views.statistics import show_statistical_analysis
from sccr.data.registry import (
    AGE, ANATOMY, BEHAVIOR, BREED, DATABASE, DIAGNOSIS, DISPLAY_FIELDS, DOG, FILTERS, ROOT,
    MORPH_CATEGORY, MORPHOLOGY, PRECISE_BREED, SITE, SORTS, cohort_where, connect,
    filter_options, identifier, search,
)
from sccr.views.young_onset import YOUNG_VIEW, show_young_onset
from sccr.views.guide import GUIDE_VIEW, show_user_guide, tutorial_controls

PAGE_SIZE = 25
FILTER_GROUPS = {
    "Breed and demographics": {
        BREED: "Grouped breed", PRECISE_BREED: "Specific breed", "Breed group": "Breed group",
        "Sex": "Sex", "Age group": "Registry age group",
    },
    "Tumour characteristics": {
        ANATOMY: "Anatomical region", SITE: "Site and subsite", MORPH_CATEGORY: "Morphology category",
        MORPHOLOGY: "Morphology term", BEHAVIOR: "Tumour behaviour",
    },
    "Sample and analysis": {"Sample origin": "Sample origin", "Analysis": "Diagnostic method"},
}
COLUMN_LABELS = ("Diagnosis", "Tumour site", "Topography code", "Morphology", "Breed", "Sex", "Behaviour")
FIELD_LABELS = {
    **dict(zip(DISPLAY_FIELDS, COLUMN_LABELS)),
    **{field: label for fields in FILTER_GROUPS.values() for field, label in fields.items()},
    "Date of birth": "Date of birth",
    "Breed section": "Breed section",
    "Neutering status": "Neutering status",
    "Dog unique identifier": "Dog identifier",
    "Tumor morphology type code": "Morphology code",
    "Tumor topography site": "Tumour topography site",
    AGE: "Age in years",
}
VALUE_LABELS = {
    "female": "Female", "male": "Male", "Cytology": "Cytology",
    "Histopathology": "Histopathology", "Clinic": "Clinic", "Necropsy": "Necropsy",
}
SORT_LABELS = (
    "Workbook order", "Newest diagnosis first", "Oldest diagnosis first", "Tumour site A to Z",
)


def display_value(value):
    return VALUE_LABELS.get(value, str(value))

st.set_page_config(page_title="SCCR Tumor Explorer", page_icon="🔎", layout="wide")
st.html(ROOT / "sccr" / "views" / "theme.css")
st.html(
    """
    <header class="explorer-banner">
        <h1>SCCR Tumor Explorer</h1>
        <p>Swiss Canine Cancer Registry · Cohort research</p>
        <p class="explorer-credit">Developed by Mateus Nascimento Villela</p>
    </header>
    """
)


def clear_filters():
    st.session_state["query"] = ""
    st.session_state["site_code_prefix"] = ""
    for field in FILTERS:
        st.session_state[field] = []
    for key in ("limit_year", "limit_age", "include_unknown_age", "years", "ages"):
        st.session_state.pop(key, None)


def change_page(offset):
    st.session_state["page"] += offset


def cohort_controls(connection):
    options = filter_options(connection)
    diagnosis = identifier(DIAGNOSIS)
    age = identifier(AGE)
    bounds = connection.execute(
        f"""SELECT MIN(substr({diagnosis}, 1, 4)), MAX(substr({diagnosis}, 1, 4)),
        MIN(CASE WHEN typeof({age}) IN ('integer', 'real') THEN {age} END),
        MAX(CASE WHEN typeof({age}) IN ('integer', 'real') THEN {age} END)
        FROM tumors"""
    ).fetchone()
    source = dict(connection.execute("SELECT filename, imported_at FROM source").fetchone())
    years = ages = None
    include_unknown_age = False
    with st.sidebar:
        st.header("Cohort filters")
        st.button("Clear search and filters", on_click=clear_filters)
        for group, fields in FILTER_GROUPS.items():
            with st.expander(group, expanded=group == "Breed and demographics"):
                for field, label in fields.items():
                    st.multiselect(
                        label, options[field], key=field, placeholder="All values", format_func=display_value,
                    )
                if group == "Tumour characteristics":
                    site_code_prefix = st.text_input(
                        "Topography code prefix", key="site_code_prefix", placeholder="C50.", max_chars=30,
                        help="Matches the start of the topography code.",
                    ).strip()
        with st.expander("Diagnosis year and age"):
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
        st.divider()
        st.caption(f"Source workbook\n\n{source['filename']}\n\nImported at {source['imported_at']} UTC")

    query = st.text_input(
        "Search the cohort", placeholder="E.g. mammary, C50.9 or lipoma",
        key="query", max_chars=200,
        help="Search by tumour site, morphology, code or breed. Every word must appear in a searchable field.",
    )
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
                str(row[field])[:10] if field == DIAGNOSIS else display_value(row[field])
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
            f"{escape(display_value(record[field])) if record[field] is not None else '—'}</dd></div>"
            for field in record.keys() if field != "id"
        )
        st.markdown(f'<dl class="record-fields">{fields}</dl>', unsafe_allow_html=True)


def render_explorer(connection):
    cohort, metadata = cohort_controls(connection)
    tutorial_controls()
    view = st.radio(
        "Research view",
        ("Overview", "Breed comparison", DIAGNOSTIC_VIEW, "Records", YOUNG_VIEW, TIMELINE_VIEW, COMPARE_VIEW,
         COHORT_VIEW, STAT_VIEW, GUIDE_VIEW),
        horizontal=True, key="research_view",
    )
    if view == COHORT_VIEW:
        show_cohort_builder(connection, cohort, metadata)
        return
    if view == STAT_VIEW:
        show_statistical_analysis(connection, metadata)
        return
    if view == GUIDE_VIEW:
        show_user_guide(connection, metadata)
        return
    if view == COMPARE_VIEW:
        show_compare_variables(connection, cohort, metadata)
        return
    if view == YOUNG_VIEW:
        show_young_onset(connection, metadata)
        return
    if view == TIMELINE_VIEW:
        show_dog_timeline(connection)
        return
    if view == DIAGNOSTIC_VIEW:
        show_diagnostic_comparison(connection, metadata, FIELD_LABELS, display_value)
        return

    summary = cohort_summary(connection, cohort)
    records, dogs, breeds = st.columns(3)
    records.metric("Tumour records", f"{summary['records']:,}", border=True)
    dogs.metric("Distinct dogs", f"{summary['dogs']:,}", border=True)
    breeds.metric("Grouped breeds", f"{summary['breeds']:,}", border=True)
    st.caption(
        "Totals describe tumour records and dogs with recorded tumours. "
        "Population incidence and breed risk require a population-at-risk denominator."
    )
    if not summary["records"]:
        st.info("No records match. Clear a filter or broaden the search.")
        return

    if view == "Overview":
        show_overview(connection, cohort, summary)
    elif view == "Breed comparison":
        show_comparison(connection, cohort, metadata)
    else:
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
