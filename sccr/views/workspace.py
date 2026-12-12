"""Home and saved investigation views."""

import json

import streamlit as st

from sccr.data.cohorts import COHORT_VIEW, list_cohorts
from sccr.data.investigations import list_investigations, save_investigation
from sccr.views.context import dataset_fingerprint, registry_counts
from sccr.views.navigation import OVERVIEW, SAVED_ANALYSES, SAVED_COHORTS, TEMPLATES, nav_button
from sccr.views.templates import preset_button, start_investigation


def show_home(connection, metadata):
    st.title("SCCR Tumor Explorer")
    st.write("Explore canine tumour records, define a reproducible study population and run statistical investigations using the Swiss Canine Cancer Registry.")
    a, b, c = st.columns(3)
    a.button("Start New Investigation", type="primary", on_click=start_investigation, width="stretch")
    nav_button("Explore Registry Data", OVERVIEW, container=b)
    nav_button("Create Research Cohort", COHORT_VIEW, container=c)
    records, dogs = registry_counts(dataset_fingerprint(), ("", []), connection)
    first, second, third = st.columns(3)
    first.metric("Registry tumour records", f"{records:,}")
    second.metric("Unique dogs in registry", f"{dogs:,}")
    third.write("**Registry snapshot**")
    third.caption(metadata["source"]["filename"])
    st.subheader("Continue previous research")
    previous = list_investigations()
    saved = list_cohorts()
    if previous:
        item = previous[0]
        st.button(f"Reopen {item['name']}", on_click=start_investigation, kwargs={"existing": item})
    if saved:
        nav_button(f"Browse saved cohorts ({len(saved)})", SAVED_COHORTS)
    if not previous and not saved:
        st.caption("Saved cohorts and investigations appear here when you save your first project.")
    st.subheader("Featured research templates")
    left, right = st.columns(2)
    preset_button("Young-onset canine tumours", "Young-onset canine tumours", container=left)
    preset_button("Age and tumour malignancy", "Age and tumour malignancy", container=right)
    nav_button("View all research templates", TEMPLATES)
    with st.expander("Getting started"):
        st.write("1. Choose a question. 2. Review which records qualify. 3. Run a descriptive analysis and export the result.")
        preset_button("Start First Investigation", "Descriptive population analysis", primary=True)
        nav_button("Open the user guide", "Getting Started")


def show_saved_analyses():
    st.subheader(SAVED_ANALYSES)
    st.caption("Configurations and notes are saved on this device. Reopening a configuration lets you rerun it against the current snapshot.")
    saved = list_investigations()
    if not saved:
        st.info("No saved investigations yet. Run an analysis and use Export and save.")
        st.button("Start New Investigation", on_click=start_investigation, type="primary")
        return
    choices = {f"{row['name']} · {row['id'][:6]}": row for row in saved}
    item = choices[st.selectbox("Saved investigation", choices)]
    st.write(item["config"].get("question") or item["name"])
    st.caption(f"{item['config']['method']} · {item['config']['unit']} · saved {item['updated_at']}")
    if item["notes"]:
        st.write(item["notes"])
    if item["dataset_sha256"] != dataset_fingerprint():
        st.warning("Registry snapshot has changed. Rerun this investigation before using it with the current data.")
    left, right = st.columns(2)
    left.button("Reopen investigation", type="primary", on_click=start_investigation, kwargs={"existing": item})
    if right.button("Duplicate investigation"):
        save_investigation(f"{item['name']} copy", item["notes"], item["config"], item["dataset_sha256"])
        st.rerun()
    st.download_button("Export saved investigation", json.dumps(item, ensure_ascii=False, indent=2), "sccr-investigation.json")
