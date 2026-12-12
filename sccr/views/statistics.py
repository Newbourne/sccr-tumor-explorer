"""Analysis controls, results and publication exports."""

import hashlib
import json

import numpy as np
import pandas as pd
import streamlit as st
import vl_convert

from sccr.analysis.runner import MATRIX, MEMBERSHIP, TARGET_OUTCOME, YOUNG_OUTCOME, calculate_analysis, derive_outcomes
from sccr.views.cohort_builder import fresh_definition
from sccr.data.cohorts import ANCHORS, FIELDS, QUALIFYING, STAT_VIEW, UNITS, list_cohorts
from sccr.data.investigations import save_investigation
from sccr.analysis.charts import chart_options, make_chart
from sccr.analysis.exports import csv_results, excel_results, export_config, image_metadata, replay_bundle, summary_text
from sccr.analysis.methods import CORRECTIONS, DESCRIPTIVE, LIMITATION, MODELS, NUMERIC_TYPES, TYPES, prepare
from sccr.data.registry import DATABASE
from sccr.views.context import dataset_fingerprint
from sccr.views.navigation import advanced_mode
from sccr.views.study import association_methods, design_messages, model_methods, sample_messages, show_study_context, study_population

METHOD_HELP = {
    "Chi-square": "Tests independence of categorical variables. Expected counts must support the approximation.",
    "Fisher exact": "Tests 2 × 2 association without the chi-square approximation. Observations must be independent.",
    "Welch t-test": "Compares two means without assuming equal variances. Review outliers and normality, especially in small groups.",
    "Independent t-test": "Compares two means under independent observations and equal variances.",
    "Mann–Whitney U": "Compares ranks in two independent groups. A location-shift interpretation requires similar distribution shapes.",
    "One-way ANOVA": "Compares means in independent groups under approximately normal errors and equal variances.",
    "Kruskal–Wallis": "Compares ranks across independent groups. Different shapes or spreads can affect the result.",
    "Pearson correlation": "Measures linear association. Inference requires independent pairs and an appropriate joint distribution.",
    "Spearman correlation": "Measures monotonic association using ranks. Small samples and ties can affect approximate p-values.",
    MODELS[0]: "Models the odds of the event relative to the reference outcome. The model reports crude and adjusted odds ratios.",
    MODELS[1]: "Models the conditional mean using a linear functional form. Review residual patterns and influential observations.",
    MODELS[2]: "Models category odds relative to a reference outcome. Review sparse levels and independence of irrelevant alternatives.",
    MODELS[3]: "Models non-negative counts. Review dispersion. Effects compare expected counts at equal unspecified exposure.",
    MODELS[4]: "Models overdispersed non-negative counts using an estimated dispersion parameter.",
}


def choose_populations(metadata):
    st.markdown("#### 1. Which population are you studying?")
    handoff = st.session_state.get("analysis_handoff")
    saved = list_cohorts()
    options = {f"{c['name']} · r{c['revision']} · {c['id'][:6]}": c for c in saved}
    sources = ["Current global cohort", "Saved cohorts"]
    if handoff:
        sources.insert(0, "Cohort from Builder")
    source = st.radio("Study population", sources, horizontal=True, key=f"analysis-source-{bool(handoff)}")
    if source == "Saved cohorts":
        choices = st.multiselect("Cohorts", options, max_selections=8, key="stat-config-cohorts")
        definitions = [options[name] for name in choices]
    elif source == "Cohort from Builder":
        definitions = [handoff]
    else:
        definitions = [{**fresh_definition(), "name": "Current global cohort", "global_filters": metadata}]
    if not definitions:
        st.info("Select at least one saved cohort.")
        return []
    unit = st.selectbox("Unit of analysis", UNITS, index=UNITS.index(definitions[0]["unit"]), key=f"stat-config-unit-{source}")
    rule = st.selectbox(
        "Dog index diagnosis", ANCHORS, index=ANCHORS.index(definitions[0]["anchor"]), key=f"stat-config-anchor-{source}",
    ) if unit == UNITS[1] else ANCHORS[0]
    if source != "Current global cohort":
        st.caption("Saved or transferred filters are used. Unit and index diagnosis may be overridden here for this analysis.")
    return [{**definition, "unit": unit, "anchor": rule} for definition in definitions], source == "Current global cohort"


def configure(frame, definitions, metadata):
    defaults = {field: FIELDS[field][1] for field in FIELDS if field in frame}
    for field in ("Sex", "Diagnostic method"):
        if field in defaults and frame[field].nunique() == 2:
            defaults[field] = "Binary"
    if QUALIFYING in frame:
        defaults[QUALIFYING] = "Continuous"
    if len(definitions) > 1:
        defaults[MEMBERSHIP] = "Nominal categorical"
    if "Age at diagnosis" in defaults:
        defaults[YOUNG_OUTCOME] = "Binary"
    if "Tumour morphology" in defaults:
        defaults[TARGET_OUTCOME] = "Binary"
    st.markdown("#### 2. What is your research objective?")
    question = st.text_input("Research question", placeholder="Example: Is age associated with malignant classification?", key="stat-config-question")
    intent = st.radio("Analysis intent", ("Exploratory", "Confirmatory"), horizontal=True, key="stat-config-intent")
    mode = st.selectbox("Analysis objective", ("Describe the population", "Test an association", "Correlation matrix", "Regression"),
                        key="stat-config-objective")
    st.markdown("#### 3. Which variables are relevant?")
    strata, controls, predictors, outcome = [], [], [], None
    if mode == "Describe the population":
        fields = st.multiselect("Variables for Table 1", defaults,
                                default=[n for n in ("Age at diagnosis", "Sex", "Malignancy") if n in defaults], key="stat-config-table-fields")
        strata = st.multiselect("Stratify by", [n for n in defaults if defaults[n] not in NUMERIC_TYPES and n not in fields],
                                max_selections=3, key="stat-config-strata")
    elif mode == "Correlation matrix":
        fields = st.multiselect("Variables", defaults, default=[v for v in ("Age at diagnosis", "Diagnosis year") if v in defaults],
                                max_selections=12, key="stat-config-matrix-fields")
    else:
        outcome = st.selectbox("Outcome", defaults, index=list(defaults).index("Malignancy") if "Malignancy" in defaults else 0,
                               key=f"stat-config-outcome-{mode}")
        candidates = [name for name in defaults if name != outcome and name != "Animal ID"]
        if mode == "Regression":
            predictors = st.multiselect("Explanatory variables", candidates, default=[n for n in ("Age at diagnosis",) if n in candidates],
                                        max_selections=12, key="stat-config-predictors")
            controls = st.multiselect("Control variables", [n for n in candidates if n not in predictors], max_selections=12,
                                      key="stat-config-controls")
        else:
            predictors = [st.selectbox("Explanatory variable", candidates, key="stat-config-predictor")]
        fields = [outcome, *predictors, *controls]
    if not fields or (mode == "Regression" and not predictors):
        st.info("Choose variables to configure the analysis.")
        return None
    types = {name: defaults[name] for name in [*fields, *strata]}
    if advanced_mode():
        with st.expander("Advanced variable classification"):
            for name, default in list(types.items()):
                choices = [kind for kind in TYPES if name not in strata or kind not in NUMERIC_TYPES]
                prior = st.session_state.get("analysis_type_choices", {}).get(name)
                types[name] = st.selectbox(name, choices, index=choices.index(prior if prior in choices else default), key=f"type-{name}",
                                           help=f"Default: {default}. Source: {FIELDS.get(name, (None,))[0] or 'derived variable'}.")
    elif saved_types := st.session_state.get("analysis_type_choices"):
        types.update({name: saved_types[name] for name in types if name in saved_types
                      and (name not in strata or saved_types[name] not in NUMERIC_TYPES)})
        if any(kind != defaults[name] for name, kind in types.items()):
            st.caption("Previously selected classifications remain active. Use Advanced mode to edit them.")
    st.session_state["analysis_type_choices"] = {**st.session_state.get("analysis_type_choices", {}), **types}
    config = {"types": types}
    if YOUNG_OUTCOME in types:
        config["age_threshold"] = st.number_input("Young-onset threshold (exclusive, years)", 0.1, 30.0, 2.0)
    if TARGET_OUTCOME in types:
        terms = sorted(frame["Tumour morphology"].dropna().unique().tolist())
        if not terms:
            st.info("No valid morphology terms are available.")
            return None
        config["target_morphology"] = st.selectbox("Morphology counted as present", terms)
    if outcome in (YOUNG_OUTCOME, TARGET_OUTCOME) and (
        (outcome == YOUNG_OUTCOME and "Age at diagnosis" in [*predictors, *controls])
        or (outcome == TARGET_OUTCOME and "Tumour morphology" in [*predictors, *controls])
    ):
        st.warning("Remove the variable used to define the outcome from the explanatory and control variables.")
        return None
    if outcome == "Malignancy" and "Tumour behaviour" in [*predictors, *controls]:
        st.warning("Tumour behaviour defines malignancy. Remove it from the explanatory and control variables.")
        return None
    prepared = prepare(derive_outcomes(frame, config), types)
    with st.expander("Available categories and sample sizes"):
        rows = []
        for name, series in prepared.items():
            levels = series.value_counts().head(12) if types[name] not in NUMERIC_TYPES else {}
            rows.append({"Variable": name, "Valid": int(series.notna().sum()), "Missing or invalid": int(series.isna().sum()),
                         "Distinct values": series.nunique(), "Most frequent categories": ", ".join(f"{v} ({n})" for v, n in levels.items())})
        st.dataframe(rows, hide_index=True, width="stretch")
    st.markdown("#### 4. Which statistical approach is appropriate?")
    if mode == "Describe the population":
        method = DESCRIPTIVE
    elif mode == "Correlation matrix":
        method = MATRIX
    elif mode == "Regression":
        methods = model_methods(prepared, types, outcome)
        if not methods:
            st.warning("Regression currently supports binary outcomes or nominal outcomes with 3–10 observed categories.")
            return None
        method = st.selectbox("Model", methods, key="stat-config-model")
    else:
        methods = association_methods(prepared, types, predictors[0], outcome)
        if not methods:
            st.warning("No suitable test for these observed categories or sample sizes. Review the cohort or use a descriptive table.")
            return None
        method = st.selectbox("Recommended tests", methods, key="stat-config-test")
    if method in METHOD_HELP:
        st.caption(METHOD_HELP[method])
    issues, notes, complete_n = design_messages(frame, prepared, method)
    issues += sample_messages(prepared, types, outcome, predictors, method)
    for message in notes:
        st.info(message)
    for message in issues:
        st.warning(message)
    st.caption(f"{complete_n:,} analysis observations · {len(frame) - complete_n:,} incomplete observations excluded")
    references = {}
    if method in MODELS:
        for name in [*predictors, *controls, *([outcome] if method in (MODELS[0], MODELS[2]) else [])]:
            if types[name] not in NUMERIC_TYPES:
                options = sorted(prepared[name].dropna().unique().tolist())
                if not options:
                    st.warning(f"{name} has no eligible reference category.")
                    return None
                references[name] = st.selectbox(f"Reference category · {name}", options)
    matrix_method = st.radio("Correlation coefficient", ("Pearson", "Spearman"), horizontal=True) if method == MATRIX else "Pearson"
    alpha, confidence, correction = st.session_state.get("analysis_method_settings", (.05, .95, "Bonferroni"))
    if advanced_mode():
        with st.expander("Advanced settings"):
            first, second, third = st.columns(3)
            alpha = first.number_input("Significance level", 0.001, 0.20, alpha, step=0.005, format="%.3f")
            confidence = second.number_input("Confidence level (%)", 80.0, 99.9, confidence * 100, step=0.5) / 100
            correction = third.selectbox("Correction method", CORRECTIONS, index=list(CORRECTIONS).index(correction))
        st.session_state["analysis_method_settings"] = (alpha, confidence, correction)
    st.caption(f"Alpha {alpha:g} · {confidence:.1%} confidence · {correction} correction where applicable.")
    st.caption("Correction applies separately to the post-hoc contrasts or the pairwise matrix tests within this run. Model terms retain raw p-values.")
    review = hashlib.sha256(json.dumps([
        dataset_fingerprint(), definitions, types, method, outcome, predictors, controls, references, config,
    ], sort_keys=True).encode()).hexdigest()
    confirm = method == DESCRIPTIVE or st.checkbox("I reviewed the design, dependence, missing values and test assumptions.",
                                                  key=f"analysis-confirm-{review}")
    return {
        **config, "question": question, "intent": intent, "source": metadata["source"], "cohorts": definitions,
        "unit": definitions[0]["unit"], "method": method, "alpha": alpha, "confidence": confidence,
        "correction": correction, "references": references, "outcome": outcome, "predictors": predictors,
        "controls": controls, "strata": strata, "matrix_method": matrix_method, "confirm_design": confirm and not issues,
        "variable_definitions": {name: FIELDS.get(name, (None,))[0] or "Derived in SCCR Tumor Explorer" for name in types},
    }


def chart_controls(result, config):
    types = config["types"]
    options = chart_options(result, types)
    if any("suppressed" in item for item in result["assumptions"]):
        options = [kind for kind in options if kind != "Confidence interval plot"]
    if not options or result["plot_data"].empty:
        return None
    preferred = ("Temporal trend" if config.get("wizard_objective") == "Investigate temporal trends" else
                 "Contingency heatmap" if "Observed" in result["tables"] else
                 "Box plot" if "Assumption checks" in result["tables"] else
                 "Scatter plot" if "correlation" in config["method"].lower() else options[0])
    with st.expander("Choose a visualisation"):
        kind = st.selectbox("Chart type", options, index=options.index(preferred) if preferred in options else 0)
    numeric = [n for n in types if types[n] in NUMERIC_TYPES]
    categorical = [n for n in types if n not in numeric]
    x, y = None, None
    if kind in ("Histogram", "Q-Q plot", "Scatter plot", "Regression plot"):
        x = st.selectbox("Horizontal variable", numeric)
        if kind in ("Scatter plot", "Regression plot"):
            y = st.selectbox("Vertical variable", [f for f in numeric if f != x])
    elif kind == "Temporal trend":
        x = "Diagnosis year"
        y = st.selectbox("Compare yearly proportions by", categorical, index=None, placeholder="Yearly counts")
    elif kind in ("Box plot", "Violin plot", "Confidence interval plot"):
        x = st.selectbox("Group variable", categorical)
        y = st.selectbox("Numeric variable", numeric)
    elif kind in ("Frequency bars", "Stacked bars", "Proportional bars", "Contingency heatmap"):
        x = st.selectbox("Category variable", categorical)
        if kind != "Frequency bars":
            y = st.selectbox("Second category variable", [f for f in categorical if f != x])
    with st.expander("Advanced chart formatting"):
        title = st.text_input("Chart title", kind, key=f"analysis-title-{kind}")
        a, b = st.columns(2)
        xlabel, ylabel = a.text_input("Horizontal axis label"), b.text_input("Vertical axis label")
        palette = a.selectbox("Colour palette", ("tealblues", "tableau10", "viridis", "plasma"))
        order = b.selectbox("Category order", ("ascending", "descending"))
        width = a.slider("Export width", 320, 1600, 760)
        height = b.slider("Chart height", 180, 1000, 360)
    settings = dict(kind=kind, x=x, y=y, title=title, xlabel=xlabel, ylabel=ylabel, palette=palette, order=order, width=width, height=height)
    try:
        chart = make_chart(result, types, settings, config["confidence"])
        st.altair_chart(chart, width="stretch")
        st.caption("Dense plots can use an explicit 5,000-point sample or the most frequent categories. Result tables retain the analysis sample.")
        return chart.to_dict(), settings
    except (ValueError, TypeError) as exc:
        st.info(f"Chart unavailable: {exc}")
        return None


def result_exports(result, config, chart):
    a, b, c = st.columns(3)
    a.download_button("Results CSV", csv_results(result, config), "sccr-statistical-results.csv")
    b.download_button("Analysis JSON", json.dumps(config, ensure_ascii=False, indent=2), "sccr-analysis.json")
    c.download_button("Methodological summary", summary_text(config), "sccr-methods.txt")
    key = hashlib.sha256(json.dumps(config, sort_keys=True).encode("utf-8")).hexdigest()
    if st.button("Prepare Excel and reproducibility bundle"):
        with st.spinner("Preparing exports…"):
            st.session_state["prepared_analysis_bundle"] = (
                key, excel_results(result, config), replay_bundle(result, config, chart[0] if chart else None),
            )
    bundle = st.session_state.get("prepared_analysis_bundle")
    if bundle and bundle[0] == key:
        left, right = st.columns(2)
        left.download_button("Summary Excel", bundle[1], "sccr-statistical-summary.xlsx", on_click="ignore")
        right.download_button("Reproducibility bundle", bundle[2], "sccr-analysis.zip", on_click="ignore")
    if chart and st.button("Prepare publication images"):
        try:
            with st.spinner("Rendering publication images…"):
                png = vl_convert.vegalite_to_png(chart[0], scale=3)
                svg = vl_convert.vegalite_to_svg(chart[0])
                st.session_state["prepared_analysis_images"] = (key, *image_metadata(png, svg, config))
        except (ValueError, RuntimeError) as exc:
            st.info(f"Image export unavailable: {exc}")
    images = st.session_state.get("prepared_analysis_images")
    if images and images[0] == key:
        left, right = st.columns(2)
        left.download_button("Download PNG (3×)", images[1], "sccr-chart.png", "image/png", on_click="ignore")
        right.download_button("Download SVG", images[2], "sccr-chart.svg", "image/svg+xml", on_click="ignore")


def show_results(result, exported, investigation=None):
    st.subheader("Results")
    summary, visual, tables, diagnostics, exports = st.tabs(
        ("Summary", "Visualisations", "Statistical tables", "Methods and diagnostics", "Export and save"),
    )
    with summary:
        show_result_summary(result, exported)
    with visual:
        chart = chart_controls(result, exported)
    diagnostic_keys = {"Missing data", "Assumption checks", "Model diagnostics", "Expected", "Standardised residuals"}
    with tables:
        for title, table in result["tables"].items():
            if title not in diagnostic_keys:
                st.markdown(f"#### {title}")
                st.dataframe(table, hide_index=isinstance(table.index, pd.RangeIndex), width="stretch")
    with diagnostics:
        st.dataframe([{"Population measure": k, "N": v} for k, v in result["counts"].items()], hide_index=True, width="stretch")
        for note in result["assumptions"]:
            st.caption(note)
        if exported["references"]:
            st.write("Reference categories")
            for field, value in exported["references"].items():
                st.text(f"{field}: {value}")
        for title, table in result["tables"].items():
            if title in diagnostic_keys:
                st.markdown(f"#### {title}")
                st.dataframe(table, hide_index=isinstance(table.index, pd.RangeIndex), width="stretch")
    with exports:
        config = {**exported, **({"chart": chart[1]} if chart else {})}
        result_exports(result, config, chart)
        saved = investigation if investigation is not None else {}
        with st.form("save-investigation"):
            name = st.text_input("Investigation name", saved.get("name") or exported["question"] or exported["method"])
            notes = st.text_area("Research notes", saved.get("notes", ""))
            if st.form_submit_button("Save investigation"):
                try:
                    identity = save_investigation(name, notes, config, exported["dataset_sha256"],
                                                  investigation_id=saved.get("investigation_id"))
                    if investigation is not None:
                        investigation.update(name=name, notes=notes, investigation_id=identity)
                    st.success("Saved in My Research.")
                except ValueError as exc:
                    st.warning(str(exc))


def show_result_summary(result, exported):
    st.write(exported["question"] or exported["method"])
    st.caption(f"{exported['method']} · {exported['unit']} · {exported['intent']} · {exported['confidence']:.1%} confidence")
    a, b, c = st.columns(3)
    a.metric("Analysis observations", f"{result['counts']['Analysed observations']:,}")
    dogs = result["counts"]["Distinct analysed dogs"]
    b.metric("Unique dogs", f"{dogs:,}" if dogs is not None else "Not available")
    c.metric("Incomplete observations excluded", f"{result['counts']['Observations excluded from analysis']:,}")
    main = result["tables"].get("Result")
    if main is not None and not main.empty:
        p = float(main["P-value"].iloc[0])
        alpha = exported["alpha"]
        columns = [name for name in ("Effect measure", "Effect", "CI lower", "CI upper", "Odds ratio", "OR CI lower", "OR CI upper", "P-value") if name in main]
        st.dataframe(main[columns], hide_index=True, width="stretch")
        st.write(
            f"The primary p-value ({p:.4g}) {'is below' if p < alpha else 'is at or above'} the specified alpha ({alpha:g}). "
            "Interpret the effect magnitude and uncertainty in context. Statistical evidence and clinical importance are separate questions."
        )
    if "Adjusted model" in result["tables"]:
        model = result["tables"]["Adjusted model"]
        effects = model[~model.Term.isin(("Intercept", "alpha"))]
        if not effects.empty:
            st.dataframe(effects[["Outcome", "Term", "Effect", "CI lower", "CI upper", "P-value"]].head(5),
                         hide_index=True, width="stretch")
            st.caption("First five model terms. Complete estimates appear under Statistical tables.")
        st.caption({
            MODELS[0]: "Effect is the odds ratio for the selected outcome versus its reference. Numeric predictors use a one-unit change.",
            MODELS[1]: "Effect is the expected outcome difference for a one-unit change or a contrast with the predictor reference.",
            MODELS[2]: "Effect is a relative category odds ratio for the displayed outcome contrast.",
            MODELS[3]: "Effect is the ratio of expected counts for the displayed predictor contrast.",
            MODELS[4]: "Effect is the ratio of expected counts. Alpha is the estimated dispersion parameter.",
        }[exported["method"]])
    st.caption("A large p-value leaves uncertainty about the association. Clinical importance requires domain review.")
    st.caption(LIMITATION)


def show_statistical_analysis(connection, metadata):
    st.subheader(STAT_VIEW)
    st.caption(LIMITATION)
    selected = choose_populations(metadata)
    if not selected:
        return
    definitions, live = selected
    snapshot = dataset_fingerprint()
    with st.spinner("Loading study population…"):
        population = study_population(snapshot, definitions, connection)
    frame, candidates, index_excluded, _, _ = population
    show_study_context(definitions, metadata, population, live=live)
    if frame.empty:
        st.info("No analysis observations match these populations.")
        return
    config = configure(frame, definitions, metadata)
    if not config:
        return
    fingerprint = hashlib.sha256(json.dumps([snapshot, config], sort_keys=True).encode("utf-8")).hexdigest()
    if st.button("Run analysis", type="primary", disabled=not config["confirm_design"]):
        st.session_state.pop("analysis_result", None)
        try:
            with st.spinner("Calculating results…"):
                result = calculate_analysis(frame, config, candidates, index_excluded)
                exported = export_config(config, result, DATABASE)
                st.session_state["analysis_result"] = (fingerprint, result, exported)
        except (KeyError, ValueError, ArithmeticError, np.linalg.LinAlgError) as exc:
            st.warning(str(exc))
    state = st.session_state.get("analysis_result")
    if state and state[0] == fingerprint:
        show_results(state[1], state[2])
    elif state:
        st.info("The analysis settings or dataset changed. Run the analysis again to see updated results.")
