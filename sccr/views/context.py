"""Readable study criteria and shared registry metadata cache."""

import streamlit as st

from sccr.analysis.exports import sha256
from sccr.data.registry import AGE, ANATOMY, BEHAVIOR, BREED, DATABASE, DIAGNOSIS, FILTERS, MORPH_CATEGORY, MORPHOLOGY, PRECISE_BREED, SITE, filter_options, identifier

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
FILTER_LABELS = {field: title for group in FILTER_GROUPS.values() for field, title in group.items()}
BEHAVIOUR = {"0": "/0 Benign", "1": "/1 Uncertain", "2": "/2 In situ", "3": "/3 Malignant"}
FIELD_HELP = {
    BREED: "The broader breed label used for grouping individual registry records.",
    PRECISE_BREED: "The more specific breed recorded for the dog.",
    "Breed group": "The registry grouping of related breeds. This is broader than grouped breed.",
    ANATOMY: "A broad anatomical grouping used for summaries.",
    SITE: "The original site and subsite of the tumour.",
    MORPH_CATEGORY: "The morphology category recorded in the source.",
    MORPHOLOGY: "The original diagnostic morphology term. The app-derived morphology family is a separate variable.",
}


def display_value(value, field=None):
    coded = BEHAVIOUR if field == BEHAVIOR or field == "Tumour behaviour" else {}
    return coded.get(str(value), {"female": "Female", "male": "Male"}.get(value, str(value)))


def reset_filters(field=None):
    fields = [field] if field else [*FILTERS, "query", "site_code_prefix", "age_years", "diagnosis_years"]
    for name in fields:
        if name in FILTERS:
            st.session_state[name] = []
        elif name == "age_years":
            st.session_state.update(limit_age=False, include_unknown_age=False)
            st.session_state.pop("ages", None)
        elif name == "diagnosis_years":
            st.session_state["limit_year"] = False
            st.session_state.pop("years", None)
        else:
            st.session_state[name] = ""


def edit_filters():
    st.session_state["filters_open"] = True
    st.session_state["filters_panel_revision"] = st.session_state.get("filters_panel_revision", 0) + 1


@st.cache_data(max_entries=4, show_spinner=False)
def snapshot_hash(path, file_identity):
    return sha256(path)


def dataset_fingerprint(path=DATABASE):
    stat = path.stat()
    return snapshot_hash(str(path), (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino))


@st.cache_data(max_entries=4, show_spinner=False)
def registry_controls(fingerprint, _connection):
    age, date = map(identifier, (AGE, DIAGNOSIS))
    bounds = _connection.execute(
        f"""SELECT MIN(substr({date}, 1, 4)), MAX(substr({date}, 1, 4)),
        MIN(CASE WHEN typeof({age}) IN ('integer','real') THEN {age} END),
        MAX(CASE WHEN typeof({age}) IN ('integer','real') THEN {age} END) FROM tumors"""
    ).fetchone()
    source = dict(_connection.execute("SELECT filename, imported_at FROM source").fetchone())
    return filter_options(_connection), tuple(bounds), source


@st.cache_data(max_entries=24, show_spinner=False)
def registry_counts(fingerprint, cohort, _connection):
    where, parameters = cohort
    return tuple(_connection.execute(
        f'SELECT COUNT(*), COUNT(DISTINCT NULLIF(trim(CAST("Dog unique identifier" AS TEXT)), \'\')) FROM tumors {where}',
        parameters,
    ).fetchone())


def without_filters(metadata, fields):
    return {
        **metadata, "filters": {name: values for name, values in metadata["filters"].items() if name not in fields},
        **({"age_years": None, "include_unknown_age": False} if AGE in fields else {}),
    }


def criteria_items(metadata):
    items = [
        (field, FILTER_LABELS.get(field, field), ", ".join(display_value(value, field) for value in values))
        for field, values in metadata.get("filters", {}).items() if values
    ]
    for key, title in (("query", "Search"), ("site_code_prefix", "Topography code prefix"),
                       ("diagnosis_years", "Diagnosis years"), ("age_years", "Age in years")):
        value = metadata.get("search" if key == "query" else key)
        if value:
            label = " to ".join(map(str, value)) if isinstance(value, (list, tuple)) else value
            if key == "age_years" and metadata.get("include_unknown_age"):
                label += " · includes records without a numeric age"
            items.append((key, title, label))
    return items


def rule_text(rule):
    if "children" in rule:
        children = [rule_text(child) for child in rule["children"]]
        if not children:
            return "None"
        join = rule["join"]
        return ("NOT " if join == "NOT" else "") + "(" + (" AND " if join == "NOT" else f" {join} ").join(children) + ")"
    field, operator = rule["field"], rule["op"]
    value = rule.get("value")
    if isinstance(value, list):
        value = ", ".join(display_value(item, field) for item in value)
    elif value is not None:
        value = display_value(value, field)
    return " ".join(part for part in (field, operator.lower(), value) if part is not None)


def research_context(metadata, records, dogs, *, population="Current cohort", unit="Tumour record",
                     source="Global exploration filters", notes=(), criteria=(), editable=True):
    source_info = metadata.get("source", {})
    with st.container(border=True, key="research_context"):
        st.markdown("**Research context**")
        st.write(f"{population} · {unit}")
        st.caption(
            f"{records:,} matching tumour records · {dogs:,} unique dogs · {source}"
            if records is not None and dogs is not None else source
        )
        if source_info:
            version = "SCCR 2008–2020, v1 · " if source_info["filename"] == "Dataset SCCR, 2008-2020.xlsx" else ""
            st.caption(f"Dataset snapshot: {version}{source_info['filename']} · imported {source_info['imported_at']} UTC")
        items = criteria_items(metadata)
        if items:
            st.caption(" · ".join(f"{label}: {value}" for _, label, value in items))
        for note in notes:
            st.info(note)
        if editable:
            left, right = st.columns(2)
            left.button("Edit filters", on_click=edit_filters, key="context-edit")
            right.button("Reset filters", on_click=reset_filters, key="context-reset")
        with st.expander("Effective criteria"):
            if not items and not criteria:
                st.write("No additional filters applied.")
            for key, label, value in items:
                if editable:
                    left, right = st.columns([4, 1])
                    left.text(f"{label}: {value}")
                    right.button(f"Remove {label}", on_click=reset_filters, args=(key,), key=f"context-remove-{key}")
                else:
                    st.text(f"{label}: {value}")
            for item in criteria:
                st.text(item)
