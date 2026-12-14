"""Shared page routing and interaction mode."""

import streamlit as st

HOME, OVERVIEW, RECORDS = "Home", "Registry Overview", "Browse Records"
WIZARD, TEMPLATES = "New Investigation", "Research Templates"
SAVED_COHORTS, SAVED_ANALYSES, HISTORY = "Saved Cohorts", "Saved Analyses", "Revision History"
HELP_SECTIONS = ("Getting Started", "Research Workflows", "Statistical Glossary", "Dataset Documentation", "About & Citation")

GROUPS = {
    "Explore Data": (OVERVIEW, RECORDS, "Compare Variables", "Dog Timeline"),
    "Research Studio": (WIZARD, "Cohort Builder", "Statistical Analysis", TEMPLATES),
    "My Research": (SAVED_COHORTS, SAVED_ANALYSES, HISTORY),
    "Help & Documentation": HELP_SECTIONS,
}
TEMPLATE_PAGES = {"Young-onset Tumour Profile", "Breed Comparison", "Diagnostic Method Comparison", "Temporal Trends"}
LEGACY_PAGES = {
    "Overview": OVERVIEW, "Records": RECORDS, "Compare variables": "Compare Variables",
    "Breed comparison": "Breed Comparison", "Diagnostic method comparison": "Diagnostic Method Comparison",
    "Young-onset tumour profile": "Young-onset Tumour Profile", "Dog timeline": "Dog Timeline",
    "Help & User Guide": HELP_SECTIONS[0],
}


def navigate(page, **settings):
    st.session_state.update(research_view=page, **settings)


def nav_button(label, page, *, container=st, primary=False, nav_key=None, **settings):
    return container.button(
        label, on_click=navigate, args=(page,), kwargs=settings,
        type="primary" if primary else "secondary", width="stretch", key=nav_key,
    )


def advanced_mode():
    return st.session_state.get("interface_mode", "Guided") == "Advanced"


def sidebar_navigation():
    if "research_view" not in st.session_state:
        requested = st.query_params.get("view", HOME)
        allowed = {HOME, *TEMPLATE_PAGES, *(page for pages in GROUPS.values() for page in pages)}
        if requested in allowed:
            navigate(requested)
    selection = st.session_state.get("research_view", HOME)
    page = LEGACY_PAGES.get(selection, selection)
    active = TEMPLATES if page in TEMPLATE_PAGES else page
    retained = {
        "Compare Variables": ("compare_rows", "compare_columns", "compare_age_bands", "compare_measure"),
        "Dog Timeline": ("timeline_dog_id", "timeline_selected_dog"),
    }
    # Streamlit discards widget state when the widget is absent. Keep these selections while visiting another page.
    for destination, keys in retained.items():
        if destination != page:
            for key in keys:
                if key in st.session_state:
                    st.session_state[key] = st.session_state[key]
    if page != "Statistical Analysis":
        for key in list(st.session_state):
            if key.startswith(("stat-config-", "analysis-source-")):
                st.session_state[key] = st.session_state[key]
    with st.sidebar:
        if st.query_params.get("workspace") != "true":
            st.header("SCCR Tumor Explorer")
            nav_button(HOME, HOME, primary=page == HOME, nav_key=f"nav-{HOME}")
            for group, pages in GROUPS.items():
                with st.expander(group, expanded=active in pages):
                    for target in pages:
                        nav_button(target, target, primary=active == target, nav_key=f"nav-{target}")
        st.radio(
            "Interface mode", ("Guided", "Advanced"), horizontal=True, key="interface_mode",
            help="Advanced mode reveals technical settings. The selected design and scientific safeguards stay in effect in both modes.",
        )
    return page
