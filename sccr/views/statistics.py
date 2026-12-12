"""Analysis controls, results and publication exports."""

import hashlib
import json

import numpy as np
import pandas as pd
from scipy import stats
import streamlit as st
import vl_convert

from sccr.analysis.runner import MATRIX, MEMBERSHIP, TARGET_OUTCOME, YOUNG_OUTCOME, analysis_population, calculate_analysis, derive_outcomes
from sccr.views.cohort_builder import fresh_definition
from sccr.data.cohorts import ANCHORS, DOG_KEY, FIELDS, QUALIFYING, STAT_VIEW, UNITS, list_cohorts
from sccr.analysis.charts import chart_options, make_chart
from sccr.analysis.exports import csv_results, excel_results, export_config, image_metadata, replay_bundle, summary_text
from sccr.analysis.methods import CORRECTIONS, DESCRIPTIVE, LIMITATION, MODELS, NUMERIC_TYPES, TYPES, prepare, recommend
from sccr.data.registry import DATABASE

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
    handoff = st.session_state.get("analysis_handoff")
    saved = list_cohorts()
    options = {f"{c['name']} · r{c['revision']} · {c['id'][:6]}": c for c in saved}
    sources = ["Current global cohort", "Saved cohorts"]
    if handoff:
        sources.insert(0, "Cohort from Builder")
    source = st.radio("Study population", sources, horizontal=True, key=f"analysis-source-{bool(handoff)}")
    if source == "Saved cohorts":
        choices = st.multiselect("Cohorts", options, max_selections=8)
        definitions = [options[name] for name in choices]
    elif source == "Cohort from Builder":
        definitions = [handoff]
    else:
        definitions = [{**fresh_definition(), "name": "Current global cohort", "global_filters": metadata}]
    if not definitions:
        st.info("Select at least one saved cohort.")
        return []
    unit = st.selectbox("Unit of analysis", UNITS, index=UNITS.index(definitions[0]["unit"]))
    rule = st.selectbox("Dog index diagnosis", ANCHORS, index=ANCHORS.index(definitions[0]["anchor"])) if unit == UNITS[1] else ANCHORS[0]
    if source != "Current global cohort":
        st.caption("Saved or transferred filters are used. Unit and index diagnosis may be overridden here for this analysis.")
    return [{**definition, "unit": unit, "anchor": rule} for definition in definitions]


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
    question = st.text_input("Research question", placeholder="Example: Is age associated with malignant classification?")
    intent = st.radio("Analysis intent", ("Exploratory", "Confirmatory"), horizontal=True)
    mode = st.selectbox("Analysis objective", ("Describe the population", "Test an association", "Correlation matrix", "Regression"))
    strata, controls, predictors, outcome = [], [], [], None
    if mode == "Describe the population":
        fields = st.multiselect("Variables for Table 1", defaults, default=[n for n in ("Age at diagnosis", "Sex", "Malignancy") if n in defaults])
        strata = st.multiselect("Stratify by", [n for n in defaults if defaults[n] not in NUMERIC_TYPES and n not in fields], max_selections=3)
    elif mode == "Correlation matrix":
        fields = st.multiselect("Variables", defaults, default=[v for v in ("Age at diagnosis", "Diagnosis year") if v in defaults], max_selections=12)
    else:
        outcome = st.selectbox("Outcome", defaults, index=list(defaults).index("Malignancy") if "Malignancy" in defaults else 0)
        candidates = [name for name in defaults if name != outcome and name != "Animal ID"]
        if mode == "Regression":
            predictors = st.multiselect("Explanatory variables", candidates, default=[n for n in ("Age at diagnosis",) if n in candidates], max_selections=12)
            controls = st.multiselect("Control variables", [n for n in candidates if n not in predictors], max_selections=12)
        else:
            predictors = [st.selectbox("Explanatory variable", candidates)]
        fields = [outcome, *predictors, *controls]
    if not fields or (mode == "Regression" and not predictors):
        st.info("Choose variables to configure the analysis.")
        return None
    types = {}
    with st.expander("Variable definitions and classification", expanded=False):
        for name in [*fields, *strata]:
            default = defaults[name]
            choices = [kind for kind in TYPES if name not in strata or kind not in NUMERIC_TYPES]
            types[name] = st.selectbox(name, choices, index=choices.index(default), key=f"type-{name}",
                                       help=f"Default: {default}. Source: {FIELDS.get(name, (None,))[0] or 'derived variable'}.")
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
    if mode == "Describe the population":
        method = DESCRIPTIVE
    elif mode == "Correlation matrix":
        method = MATRIX
    elif mode == "Regression":
        count = prepared[outcome].nunique()
        if types[outcome] not in NUMERIC_TYPES:
            methods = [MODELS[0]] if count == 2 else [MODELS[2]] if 3 <= count <= 10 else []
        else:
            vals = prepared[outcome].dropna()
            methods = [MODELS[1], *MODELS[3:]] if len(vals) and (vals.ge(0) & vals.mod(1).eq(0)).all() else [MODELS[1]]
        if not methods:
            st.warning("Regression currently supports binary outcomes or nominal outcomes with 3–10 observed categories.")
            return None
        method = st.selectbox("Model", methods)
    else:
        x = predictors[0]
        paired = prepared.dropna()
        groups = (paired[x].nunique(), paired[outcome].nunique())
        categorical = all(types[n] not in NUMERIC_TYPES for n in (x, outcome))
        sparse = False
        if categorical and min(groups) > 1:
            expected = stats.contingency.expected_freq(pd.crosstab(paired[x], paired[outcome]))
            sparse = (expected < 1).any() or (expected < 5).mean() > 0.2
        methods = recommend(types[x], types[outcome], groups, sparse)
        if not methods or min(groups) < 2:
            st.warning("No suitable test for these observed categories or sample sizes. Review the cohort or use a descriptive table.")
            return None
        method = st.selectbox("Recommended tests", methods)
    if method in METHOD_HELP:
        st.caption(METHOD_HELP[method])
    blocked = False
    if method != DESCRIPTIVE:
        complete = prepared.dropna()
        used = frame.loc[complete.index]
        identifiers = used[DOG_KEY] if DOG_KEY in used else pd.Series(pd.NA, index=used.index)
        if used["Source row"].duplicated().any():
            st.warning("The selected cohorts share source rows. Use descriptive comparisons or choose disjoint cohorts for inference.")
            blocked = True
        elif identifiers.isna().any():
            st.warning("Some complete observations lack a dog identifier, so dependence cannot be assessed for this sample.")
            blocked = True
        elif identifiers.duplicated().any():
            if method in MODELS:
                st.info(f"Repeated dogs detected. This model uses cluster-robust standard errors across {identifiers.nunique():,} dogs.")
                if identifiers.nunique() < 20:
                    st.warning("Cluster-robust inference requires at least 20 identified dogs in this application.")
                    blocked = True
            else:
                st.warning("These tests require independent observations. Select the individual-dog unit or use an appropriate regression model.")
                blocked = True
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
    first, second, third = st.columns(3)
    alpha = first.number_input("Significance level", 0.001, 0.20, 0.05, step=0.005, format="%.3f")
    confidence = second.number_input("Confidence level (%)", 80.0, 99.9, 95.0, step=0.5) / 100
    correction = third.selectbox("Correction method", CORRECTIONS)
    st.caption("Correction applies separately to the post-hoc contrasts or the pairwise matrix tests within this run. Model terms retain raw p-values.")
    confirm = method == DESCRIPTIVE or st.checkbox("I reviewed the design, dependence, missing values and test assumptions.")
    with st.expander("Applied populations and criteria"):
        st.json(definitions)
    return {
        **config, "question": question, "intent": intent, "source": metadata["source"], "cohorts": definitions,
        "unit": definitions[0]["unit"], "method": method, "alpha": alpha, "confidence": confidence,
        "correction": correction, "references": references, "outcome": outcome, "predictors": predictors,
        "controls": controls, "strata": strata, "matrix_method": matrix_method, "confirm_design": confirm and not blocked,
        "variable_definitions": {name: FIELDS.get(name, (None,))[0] or "Derived in SCCR Tumor Explorer" for name in types},
    }


def chart_controls(result, config):
    types = config["types"]
    options = chart_options(result, types)
    if any("suppressed" in item for item in result["assumptions"]):
        options = [kind for kind in options if kind != "Confidence interval plot"]
    if not options or result["plot_data"].empty:
        return None
    st.subheader("Visualisation")
    kind = st.selectbox("Chart type", options)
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
    with st.expander("Chart formatting"):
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


def show_results(result, exported):
    st.subheader("Results")
    st.write(exported["question"] or exported["method"])
    st.caption(f"{exported['method']} · {exported['unit']} · {exported['intent']} · {exported['confidence']:.1%} confidence")
    st.dataframe([{"Population measure": k, "N": v} for k, v in result["counts"].items()], hide_index=True, width="stretch")
    for caption, table in result["tables"].items():
        st.markdown(f"#### {caption}")
        st.dataframe(table, hide_index=isinstance(table.index, pd.RangeIndex), width="stretch")
    for note in result["assumptions"]:
        st.caption(note)
    main = result["tables"].get("Result")
    if main is not None and not main.empty:
        p = float(main["P-value"].iloc[0])
        alpha = exported["alpha"]
        st.write(
            f"The primary p-value ({p:.4g}) {'is below' if p < alpha else 'is at or above'} the specified alpha ({alpha:g}). "
            "Interpret the effect magnitude and uncertainty in context. Statistical evidence and clinical importance are separate questions."
        )
    if "Adjusted model" in result["tables"]:
        st.caption({
            MODELS[0]: "Effect is the odds ratio for the selected outcome versus its reference. Numeric predictors use a one-unit change.",
            MODELS[1]: "Effect is the expected outcome difference for a one-unit change or a contrast with the predictor reference.",
            MODELS[2]: "Effect is a relative category odds ratio for the displayed outcome contrast.",
            MODELS[3]: "Effect is the ratio of expected counts for the displayed predictor contrast.",
            MODELS[4]: "Effect is the ratio of expected counts. Alpha is the estimated dispersion parameter.",
        }[exported["method"]])
    st.caption("A large p-value leaves uncertainty about the association. Clinical importance requires domain review.")
    chart = chart_controls(result, exported)
    config = {**exported, **({"chart": chart[1]} if chart else {})}
    a, b, c = st.columns(3)
    a.download_button("Results CSV", csv_results(result, config), "sccr-statistical-results.csv")
    b.download_button("Summary Excel", excel_results(result, config), "sccr-statistical-summary.xlsx")
    c.download_button("Analysis JSON", json.dumps(config, ensure_ascii=False, indent=2), "sccr-analysis.json")
    st.download_button("Methodological summary", summary_text(config), "sccr-methods.txt")
    st.download_button("Reproducibility bundle", replay_bundle(result, config, chart[0] if chart else None), "sccr-analysis.zip")
    if chart and st.button("Prepare publication images"):
        try:
            png = vl_convert.vegalite_to_png(chart[0], scale=3)
            svg = vl_convert.vegalite_to_svg(chart[0])
            png, svg = image_metadata(png, svg, config)
            left, right = st.columns(2)
            left.download_button("Download PNG (3×)", png, "sccr-chart.png", "image/png", on_click="ignore")
            right.download_button("Download SVG", svg, "sccr-chart.svg", "image/svg+xml", on_click="ignore")
        except (ValueError, RuntimeError) as exc:
            st.info(f"Image export unavailable: {exc}")


def show_statistical_analysis(connection, metadata):
    st.subheader(STAT_VIEW)
    st.caption(LIMITATION)
    definitions = choose_populations(metadata)
    if not definitions:
        return
    info = DATABASE.stat()
    snapshot = (info.st_size, info.st_mtime_ns)
    population_key = hashlib.sha256(json.dumps([snapshot, definitions], sort_keys=True).encode("utf-8")).hexdigest()
    cached = st.session_state.get("analysis_population_cache")
    if cached is None or cached[0] != population_key:
        with st.spinner("Loading study population…"):
            cached = (population_key, *analysis_population(connection, definitions))
        st.session_state["analysis_population_cache"] = cached
    _, frame, candidates, index_excluded = cached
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
