"""Shared population preview and method checks for analysis interfaces."""

import pandas as pd
from scipy import stats
import streamlit as st

from sccr.analysis.methods import DESCRIPTIVE, MODELS, NUMERIC_TYPES, recommend
from sccr.analysis.runner import analysis_population
from sccr.data.cohorts import DOG_KEY
from sccr.views.context import criteria_items, research_context, rule_text


@st.cache_data(max_entries=8, show_spinner=False)
def study_population(fingerprint, definitions, _connection):
    return analysis_population(_connection, definitions, context=True)


def show_study_context(definitions, metadata, counts, *, live=False):
    _, candidates, exclusions, records, dogs = counts
    single = len(definitions) == 1
    criteria = []
    for definition in definitions:
        criteria += [
            f"{definition['name']}: inclusion {rule_text(definition['include'])}",
            f"{definition['name']}: exclusion {rule_text(definition['exclude'])}",
        ]
        if not single:
            criteria += [f"{definition['name']} · {label}: {value}"
                         for _, label, value in criteria_items(definition["global_filters"])]
        if definition["unit"] == "Individual dog":
            criteria.append(f"Index date: {definition['anchor']}")
    notes = [] if live else ["This analysis uses its captured population criteria. Global exploration filters do not change it."]
    if not single:
        notes.append(f"Unique source records are counted once here. Cohort membership contributes {candidates:,} matching observations before index selection.")
    research_context(
        {**(definitions[0]["global_filters"] if single else {}), "source": metadata["source"]},
        records, dogs, population=definitions[0]["name"] if single else f"{len(definitions)} study cohorts",
        unit=definitions[0]["unit"], source="Live exploration filters" if live else "Captured study definition",
        notes=notes, criteria=[*criteria, f"Excluded by index selection: {exclusions:,}"], editable=live,
    )


def association_methods(prepared, types, x, y):
    paired = prepared[[x, y]].dropna()
    groups = (paired[x].nunique(), paired[y].nunique())
    if min(groups) < 2:
        return []
    sparse = False
    if all(types[name] not in NUMERIC_TYPES for name in (x, y)):
        expected = stats.contingency.expected_freq(pd.crosstab(paired[x], paired[y]))
        sparse = bool((expected < 1).any() or (expected < 5).mean() > 0.2)
    return recommend(types[x], types[y], groups, sparse)


def model_methods(prepared, types, outcome):
    if types[outcome] not in NUMERIC_TYPES:
        count = prepared[outcome].nunique()
        return [MODELS[0]] if count == 2 else [MODELS[2]] if 3 <= count <= 10 else []
    values = prepared[outcome].dropna()
    return [MODELS[1], *MODELS[3:]] if len(values) and (values.ge(0) & values.mod(1).eq(0)).all() else [MODELS[1]]


def sample_messages(prepared, types, outcome, predictors, method):
    if not outcome or not predictors:
        return []
    complete = prepared.dropna()
    if complete.empty:
        return []
    if method in (MODELS[0], MODELS[2]):
        sizes = complete[outcome].value_counts()
        required = len(sizes) == 2 if method == MODELS[0] else 3 <= len(sizes) <= 10
        if not required or sizes.min() < 5:
            return ["The complete cases need the selected number of outcome classes and at least five observations in each class."]
    elif method in ("Welch t-test", "Independent t-test", "Mann–Whitney U", "One-way ANOVA", "Kruskal–Wallis"):
        group = predictors[0] if types[outcome] in NUMERIC_TYPES else outcome
        sizes = complete[group].value_counts()
        if len(sizes) < 2 or sizes.min() < 2:
            return ["At least two groups with two complete observations each are required. Review the cohort or describe the groups."]
    return []


def design_messages(frame, prepared, method):
    complete = prepared.dropna()
    used = frame.loc[complete.index]
    ids = used[DOG_KEY] if DOG_KEY in used else pd.Series(pd.NA, index=used.index)
    if method == DESCRIPTIVE:
        return [], [], len(frame)
    issues, notes = [], []
    if len(complete) < 3:
        issues.append("Fewer than three complete observations. Broaden the cohort or choose variables with fewer missing values.")
    if used["Source row"].duplicated().any():
        issues.append("The selected cohorts share source rows. Use descriptive comparisons or choose disjoint cohorts.")
    if ids.isna().any():
        issues.append("Some complete observations lack a dog identifier. Use a cohort with identified dogs to assess dependence.")
    if ids.dropna().duplicated().any():
        if method in MODELS:
            notes.append(f"Repeated animals detected. Regression uses cluster-robust errors across {ids.nunique():,} identified dogs.")
            if ids.nunique() < 20:
                issues.append("Clustered regression requires at least 20 dogs. Broaden the cohort or consider individual-dog analysis.")
        else:
            issues.append("These tests require independent observations. Select the individual-dog unit or use an appropriate clustered regression.")
    return issues, notes, len(complete)
