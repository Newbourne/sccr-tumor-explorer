"""Stateful investigation workflow using the existing analysis services."""

from copy import deepcopy

import numpy as np
import pandas as pd
import streamlit as st

from sccr.analysis.exports import export_config
from sccr.analysis.methods import CORRECTIONS, DESCRIPTIVE, LIMITATION, MODELS, NUMERIC_TYPES, TYPES, design_matrix, prepare
from sccr.analysis.runner import MATRIX, MEMBERSHIP, calculate_analysis, derive_outcomes
from sccr.data.cohorts import ANCHORS, FIELDS, UNITS, list_cohorts
from sccr.data.registry import DATABASE
from sccr.data.investigations import save_investigation
from sccr.views.cohort_builder import fresh_definition, restore_cohort
from sccr.views.context import dataset_fingerprint, edit_filters
from sccr.views.navigation import WIZARD, advanced_mode, nav_button
from sccr.views.statistics import METHOD_HELP, show_results
from sccr.views.study import association_methods, design_messages, model_methods, sample_messages, show_study_context, study_population
from sccr.views.templates import OBJECTIVES, start_investigation

STEPS = ("Objective", "Population", "Variables", "Method and validation", "Review and execute", "Results")
ASSOCIATION = "Investigate an association"
REGRESSION = "Perform regression analysis"
COMPARISON = "Compare two populations"


def step_to(state, step):
    state["step"] = step
    st.rerun()


def field_select(label, options, value, key, container=st):
    return container.selectbox(label, options, index=options.index(value) if value in options else 0, key=key)


def choose_population(state, metadata, key):
    saved = list_cohorts()
    saved_labels = {f"{item['name']} · {item['id'][:6]}": item for item in saved}
    sources = ["Entire eligible registry", "Global exploration filters", "Saved cohorts"]
    if state.get("template_definition"):
        sources.insert(0, "Template eligibility")
    if state.get("captured") or state.get("cohorts"):
        sources.insert(0, "Captured study definition")
    kind = field_select("Population source", sources, state.get("population_kind"), f"{key}-source")
    state["population_kind"] = kind
    nav_button("Create a new cohort", "Cohort Builder", wizard_return=True)
    entire = {**metadata, "search": "", "filters": {}, "diagnosis_years": None, "age_years": None,
              "include_unknown_age": False, "site_code_prefix": ""}
    if kind == "Saved cohorts":
        previous = set(state.get("saved_ids", []))
        chosen = st.multiselect("Saved cohorts", saved_labels, default=[k for k, v in saved_labels.items() if v["id"] in previous],
                                max_selections=8, key=f"{key}-saved")
        definitions = [saved_labels[label] for label in chosen]
        state["saved_ids"] = [item["id"] for item in definitions]
    elif kind == "Captured study definition":
        definitions = state.get("captured") or state["cohorts"]
    elif kind == "Template eligibility":
        definitions = [{**state["template_definition"], "global_filters": entire}]
        st.caption("The preset uses its own eligibility rules. To change its rules, open it in Cohort Builder.")
        st.button("Edit template eligibility in Cohort Builder", on_click=edit_template_cohort,
                  args=(definitions[0],))
    else:
        definitions = [{**fresh_definition(), "name": kind,
                        "global_filters": entire if kind == "Entire eligible registry" else metadata}]
        if kind == "Global exploration filters":
            st.button("Edit global filters", on_click=edit_filters)
    if not definitions:
        st.info("Select saved cohorts or use the registry to preview a population.")
        return [], kind
    st.caption("Tumour record counts each qualifying record. Individual dog selects one qualifying dated index record per identified dog.")
    unit = field_select("Unit of analysis", list(UNITS), state.get("unit", definitions[0]["unit"]), f"{key}-unit")
    anchor = ANCHORS[0]
    if unit == UNITS[1]:
        anchor = field_select("Index diagnosis", list(ANCHORS), state.get("anchor", definitions[0]["anchor"]), f"{key}-anchor")
        st.caption("Source row breaks same-day ties. The index is the first or last qualifying recorded diagnosis under the selected rule.")
    state.update(unit=unit, anchor=anchor)
    return [{**item, "unit": unit, "anchor": anchor} for item in definitions], kind


def edit_template_cohort(definition):
    st.session_state["wizard_return"] = True
    restore_cohort(definition)


def choose_variables(state, frame, key):
    types = {name: FIELDS[name][1] for name in FIELDS if name in frame and name != "Animal ID"}
    if len(state["cohorts"]) > 1:
        types[MEMBERSHIP] = "Nominal categorical"
    if "Qualifying records per dog" in frame:
        types["Qualifying records per dog"] = "Continuous"
    for name in ("Sex", "Diagnostic method"):
        if name in types and frame[name].nunique() == 2:
            types[name] = "Binary"
    # Reopened analyses may contain derived outcomes and classifications configured in Advanced mode.
    prior = state.get("types", {})
    types.update({name: kind for name, kind in prior.items() if name in types or name in
                  ("Young-onset indicator", "Selected morphology indicator")})
    names = list(types)
    objective = state["objective"]
    if objective in (ASSOCIATION, REGRESSION):
        outcome = field_select("What would you like to investigate?", names, state.get("outcome") or "Malignancy", f"{key}-outcome")
        candidates = [name for name in names if name != outcome]
        former = [name for name in state.get("predictors", ["Age at diagnosis"]) if name in candidates]
        if objective == REGRESSION:
            predictors = st.multiselect("Which characteristic would you like to compare it with?", candidates, default=former, key=f"{key}-predictors")
            controls = st.multiselect("Which additional variables should be considered?", [n for n in candidates if n not in predictors],
                                      default=[n for n in state.get("controls", []) if n in candidates and n not in predictors],
                                      key=f"{key}-controls")
        else:
            predictors = [field_select("Which characteristic would you like to compare it with?", candidates,
                                       former[0] if former else "Age at diagnosis", f"{key}-predictor")]
            controls = []
        state.update(outcome=outcome, predictors=predictors, controls=controls, strata=[])
        fields = [outcome, *predictors, *controls]
        valid = bool(predictors)
        if outcome == "Malignancy" and "Tumour behaviour" in [*predictors, *controls]:
            st.warning("Tumour behaviour defines the malignancy outcome. Remove it from the predictors and controls.")
            valid = False
        if any(outcome == derived and source in [*predictors, *controls] for derived, source in (
            ("Young-onset indicator", "Age at diagnosis"), ("Selected morphology indicator", "Tumour morphology"),
        )):
            st.warning("Remove the source variable used to define the derived outcome.")
            valid = False
    else:
        defaults = state.get("fields", ["Age at diagnosis", "Sex", "Malignancy"])
        fields = st.multiselect("What would you like to investigate?", names, default=[f for f in defaults if f in names], key=f"{key}-fields")
        candidates = [n for n, kind in types.items() if kind not in NUMERIC_TYPES and n not in fields]
        default_strata = [MEMBERSHIP] if objective == COMPARISON else []
        strata = st.multiselect("Which characteristic would you like to compare it with?", candidates,
                                default=[n for n in state.get("strata", default_strata) if n in candidates],
                                max_selections=3, key=f"{key}-strata") if objective != MATRIX else []
        state.update(fields=fields, strata=strata)
        valid = bool(fields)
    selected = {name: types[name] for name in [*fields, *state.get("strata", [])]}
    if advanced_mode():
        with st.expander("Advanced variable classification"):
            for name, default in list(selected.items()):
                options = [kind for kind in TYPES if name not in state.get("strata", []) or kind not in NUMERIC_TYPES]
                selected[name] = field_select(name, options, default, f"{key}-type-{name}")
    state["types"] = selected
    if selected:
        prepared = prepare(derive_outcomes(frame, state), selected)
        st.dataframe(pd.DataFrame({
            "Variable": list(selected), "Valid observations": list(prepared.notna().sum()),
            "Missing or invalid": list(prepared.isna().sum()),
        }), hide_index=True, width="stretch")
    return valid


def determine_method(state, frame, key):
    types, objective = state["types"], state["objective"]
    prepared = prepare(derive_outcomes(frame, state), types)
    outcome = state.get("outcome")
    if objective == REGRESSION:
        methods = model_methods(prepared, types, outcome)
    elif objective == ASSOCIATION:
        methods = association_methods(prepared, types, state["predictors"][0], outcome)
    elif objective == MATRIX:
        methods = [MATRIX]
    else:
        methods = [DESCRIPTIVE]
    if not methods:
        st.warning("No supported method fits the observed categories. Use a descriptive comparison or review sparse categories and eligibility.")
        return False
    method = field_select("Recommended statistical approach", methods, state.get("method"), f"{key}-method")
    state["method"] = method
    st.caption(METHOD_HELP.get(method, "Summarises the selected population and reports variable-specific denominators."))
    issues, notes, n = design_messages(frame, prepared, method)
    issues += sample_messages(prepared, types, outcome, state.get("predictors", []), method)
    if method == MATRIX and (not 2 <= len(types) <= 12 or any(kind not in NUMERIC_TYPES for kind in types.values())):
        issues.append("A correlation matrix requires two to twelve numeric variables.")
    st.caption(f"{n:,} observations available for this method. {len(frame) - n:,} incomplete observations excluded.")
    references = {}
    if method in MODELS:
        complete = prepared.dropna()
        terms = [*state["predictors"], *state["controls"]]
        for name in [*terms, *([outcome] if method in (MODELS[0], MODELS[2]) else [])]:
            if types[name] not in NUMERIC_TYPES:
                levels = sorted(complete[name].unique().tolist())
                if not levels:
                    issues.append(f"{name} has no complete categories for a reference.")
                    continue
                references[name] = field_select(f"Reference category · {name}", levels, state.get("references", {}).get(name),
                                                f"{key}-ref-{name}")
        if not complete.empty:
            try:
                design_matrix(complete, terms, types, references)
            except (ValueError, np.linalg.LinAlgError) as exc:
                issues.append(str(exc))
    state["references"] = references
    for note in notes:
        st.info(note)
    for warning in issues:
        st.warning(warning)
    if advanced_mode():
        with st.expander("Advanced method settings"):
            state["alpha"] = st.number_input("Significance level", 0.001, .20, float(state.get("alpha", .05)), key=f"{key}-alpha")
            state["confidence"] = st.number_input("Confidence level (%)", 80.0, 99.9, float(state.get("confidence", .95)) * 100, key=f"{key}-confidence") / 100
            state["correction"] = field_select("Multiple comparison correction", list(CORRECTIONS), state.get("correction", "Holm"), f"{key}-correction")
    st.caption(f"Alpha {state.get('alpha', .05):g} · {state.get('confidence', .95):.1%} confidence · {state.get('correction', 'Holm')} correction where applicable.")
    return not issues


def wizard_config(state, source):
    required = ("cohorts", "types", "method", "unit", "question", "outcome", "predictors", "controls", "strata",
                "references", "alpha", "confidence", "correction", "matrix_method", "intent", "age_threshold", "target_morphology")
    config = {name: state[name] for name in required if name in state}
    return deepcopy({
        "alpha": .05, "confidence": .95, "correction": "Holm", "matrix_method": "Pearson",
        "outcome": None, "predictors": [], "controls": [], "strata": [], "references": {}, "intent": "Exploratory",
        **config, "source": source, "wizard_objective": state["objective"],
        "variable_definitions": {name: FIELDS.get(name, (None,))[0] or "Derived variable" for name in state["types"]},
    })


def show_wizard(connection, metadata):
    st.subheader(WIZARD)
    if "wizard" not in st.session_state:
        st.session_state["wizard"] = {"step": 1, "revision": 0, "objective": next(iter(OBJECTIVES)), "name": "", "notes": ""}
    state = st.session_state["wizard"]
    step = state["step"]
    key = f"wizard-{state['revision']}-{step}"
    st.progress(step / len(STEPS), text=f"Step {step} of {len(STEPS)} · {STEPS[step - 1]}")
    valid = True
    if step == 1:
        options = [*OBJECTIVES, *([MATRIX] if state.get("objective") == MATRIX else [])]
        state["objective"] = field_select("What is your research objective?", options, state.get("objective"), f"{key}-objective")
        st.caption(OBJECTIVES.get(state["objective"], "Explore the association between several numeric variables."))
        state["question"] = st.text_input("Research question", state.get("question", ""), key=f"{key}-question")
    elif step in (2, 3, 4, 5):
        fingerprint = dataset_fingerprint()
        if step == 2:
            definitions, kind = choose_population(state, metadata, key)
        else:
            definitions, kind = state["cohorts"], state.get("population_kind")
        if definitions:
            with st.spinner("Preparing the study population…"):
                snapshot = study_population(fingerprint, definitions, connection)
            frame, candidates, excluded, _, _ = snapshot
            if step in (2, 5):
                show_study_context(definitions, metadata, snapshot, live=step == 2 and kind == "Global exploration filters")
            if step == 2:
                state["cohorts"] = deepcopy(definitions)
                valid = not frame.empty and (state["objective"] != COMPARISON or len(definitions) >= 2)
                st.caption(f"{len(frame):,} analysis observations after index selection.")
                if not valid:
                    st.warning("The study needs matching observations and at least two cohorts for a population comparison.")
            elif step == 3:
                valid = choose_variables(state, frame, key)
            elif step == 4:
                valid = determine_method(state, frame, key)
            else:
                config = wizard_config(state, metadata["source"])
                st.markdown("#### Review")
                st.write(config["question"] or config["wizard_objective"])
                st.write(f"Method: {config['method']} · Unit: {config['unit']}")
                st.caption("Variables: " + ", ".join(config["types"]))
                if config["predictors"]:
                    st.caption("Outcome: " + str(config["outcome"]) + " · Predictors: " + ", ".join(config["predictors"]))
                if config["references"]:
                    st.caption("Reference categories: " + " · ".join(f"{name} = {value}" for name, value in config["references"].items()))
                if state.get("saved_snapshot") and state["saved_snapshot"] != fingerprint:
                    st.warning("The registry snapshot has changed since this configuration was saved. Running it will use the current snapshot.")
                prepared = prepare(derive_outcomes(frame, config), config["types"])
                issues, notes, n = design_messages(frame, prepared, config["method"])
                issues += sample_messages(prepared, config["types"], config["outcome"], config["predictors"], config["method"])
                st.caption(f"{n:,} eligible analysis observations · {len(frame) - n:,} incomplete observations excluded")
                st.caption(LIMITATION)
                for note in notes:
                    st.info(note)
                for warning in issues:
                    st.warning(warning)
                confirm = config["method"] == DESCRIPTIVE or st.checkbox("I reviewed the design, dependence and assumptions.", key=f"{key}-confirm")
                if st.button("Run Investigation", type="primary", disabled=not confirm or bool(issues)):
                    try:
                        config["confirm_design"] = confirm
                        with st.spinner("Calculating results…"):
                            result = calculate_analysis(frame, config, candidates, excluded)
                            exported = export_config(config, result, DATABASE)
                        state.update(result=result, exported=exported, result_fingerprint=fingerprint)
                        step_to(state, 6)
                    except (ValueError, ArithmeticError, np.linalg.LinAlgError) as exc:
                        st.warning(f"{exc} Return to the population or method step to revise the investigation.")
                with st.expander("Save configuration for later"):
                    with st.form(f"{key}-save"):
                        name = st.text_input("Investigation name", state.get("name") or config["question"] or config["method"])
                        notes = st.text_area("Research notes", state.get("notes", ""))
                        if st.form_submit_button("Save configuration"):
                            try:
                                identity = save_investigation(name, notes, config, fingerprint,
                                                              investigation_id=state.get("investigation_id"))
                                state.update(investigation_id=identity, name=name, notes=notes)
                                st.success("Configuration saved in My Research.")
                            except ValueError as exc:
                                st.warning(str(exc))
        else:
            valid = False
    else:
        if state["result_fingerprint"] != dataset_fingerprint():
            st.warning("The registry has changed. Return to review and rerun before using these results.")
        else:
            show_results(state["result"], state["exported"], investigation=state)
    left, right, last = st.columns(3)
    if left.button("Previous step", disabled=step == 1):
        if step == 6:
            state.pop("result", None)
        step_to(state, step - 1)
    if step < 5 and right.button("Next step", type="primary", disabled=not valid):
        step_to(state, step + 1)
    last.button("Start over", on_click=start_investigation)
