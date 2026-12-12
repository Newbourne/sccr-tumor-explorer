"""Editable investigation presets and links to specialised registry views."""

from copy import deepcopy

import streamlit as st

from sccr.analysis.methods import DESCRIPTIVE, MODELS
from sccr.analysis.runner import MATRIX
from sccr.data.cohorts import COUNT_KEY
from sccr.views.cohort_builder import fresh_definition, rule
from sccr.views.navigation import WIZARD, navigate, nav_button

OBJECTIVES = {
    "Describe a population": "What are the typical ages, breeds and recorded behaviours in my cohort?",
    "Compare tumour distributions": "How do recorded tumour morphologies vary across diagnostic methods?",
    "Compare two populations": "How do the characteristics of two saved cohorts differ?",
    "Investigate an association": "How is age at diagnosis associated with the recorded malignant classification?",
    "Investigate temporal trends": "How did the mix of submitted diagnoses change by year?",
    "Explore repeated tumour records": "What characterises dogs with multiple registry records?",
    "Perform regression analysis": "How does an association change after considering other variables?",
}
PRESETS = {
    "Descriptive population analysis": ("Describe a population", ("Age at diagnosis", "Sex", "Malignancy"), (), None),
    "Young-onset canine tumours": ("Compare tumour distributions", ("Tumour morphology",), ("Diagnostic method",), "Young-onset tumours"),
    "Breed-specific tumour distributions": ("Compare tumour distributions", ("Tumour morphology",), ("Breed",), "Breed-specific profiles"),
    "Diagnostic method comparisons": ("Compare tumour distributions", ("Tumour behaviour",), ("Diagnostic method",), "Diagnostic methods"),
    "Temporal trends": ("Investigate temporal trends", ("Diagnosis year", "Tumour behaviour"), (), "Temporal trends"),
    "Multiple recorded tumours per dog": ("Explore repeated tumour records", (COUNT_KEY, "Age at diagnosis"), (), "Dogs with multiple records"),
    "Age and tumour malignancy": ("Perform regression analysis", ("Malignancy", "Age at diagnosis"), (), None),
    "Sex and tumour distributions": ("Compare tumour distributions", ("Tumour morphology",), ("Sex",), "Sex-related distributions"),
}


def template_seed(name):
    objective, fields, strata, template = PRESETS[name]
    question = OBJECTIVES[objective]
    draft = fresh_definition(template or "Blank")
    draft["name"] = name
    if name == "Age and tumour malignancy":
        # The derived malignancy field includes only original behaviour codes /0 and /3.
        draft["include"]["children"].append(rule("Malignancy", "Is not missing", None))
    return {
        "name": name, "question": question, "objective": objective, "fields": list(fields),
        "strata": list(strata), "template_definition": draft, "population_kind": "Template eligibility",
        "outcome": fields[0], "predictors": list(fields[1:]), "controls": [], "notes": "",
    }


def start_investigation(template=None, existing=None):
    old = st.session_state.get("wizard", {})
    revision = old.get("revision", 0) + 1
    if existing:
        config = deepcopy(existing["config"])
        method = config["method"]
        objective = ("Describe a population" if method == DESCRIPTIVE else
                     "Perform regression analysis" if method in MODELS else
                     "Correlation matrix" if method == MATRIX else "Investigate an association")
        state = {
            **config, "objective": config.get("wizard_objective", objective),
            "fields": [name for name in config["types"] if name not in config.get("strata", [])],
            "name": existing["name"], "notes": existing["notes"], "population_kind": "Captured study definition",
            "saved_snapshot": existing["dataset_sha256"],
            "investigation_id": existing["id"], "step": 5,
        }
    else:
        state = template_seed(template) if template else {"objective": next(iter(OBJECTIVES)), "name": "", "notes": ""}
        state["step"] = 1
    navigate(WIZARD, wizard={**state, "revision": revision}, wizard_return=False)


def preset_button(label, template, *, container=st, primary=False):
    return container.button(label, on_click=start_investigation, args=(template,),
                            type="primary" if primary else "secondary", width="stretch")


def show_templates():
    st.subheader("Research Templates")
    st.caption("Each preset provides an editable starting point. Review the study population and assumptions before running an analysis.")
    for name, (objective, _, _, _) in PRESETS.items():
        with st.container(border=True):
            left, right = st.columns([3, 1], vertical_alignment="center")
            left.markdown(f"**{name}**")
            left.caption(OBJECTIVES[objective])
            preset_button(f"Use {name.lower()} template", name, container=right)
    st.markdown("#### Specialised explorations")
    for view in ("Young-onset Tumour Profile", "Breed Comparison", "Diagnostic Method Comparison", "Temporal Trends", "Dog Timeline"):
        nav_button(view, view)
    preset_button("Multiple Tumours per Dog", "Multiple recorded tumours per dog")
