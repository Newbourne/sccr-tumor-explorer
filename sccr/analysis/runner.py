"""Reproducible data selection and analysis orchestration."""

from itertools import combinations

import numpy as np
import pandas as pd
from scipy import stats

from sccr.data.cohorts import DOG_KEY, global_query, load_cohort
from sccr.analysis.methods import DESCRIPTIVE, MODELS, NUMERIC_TYPES, adjust, bivariate, descriptive, prepare, regression

MATRIX = "Correlation matrix"
MEMBERSHIP = "Cohort membership"
YOUNG_OUTCOME = "Young-onset indicator"
TARGET_OUTCOME = "Selected morphology indicator"
QUALIFYING_TERMS = "_qualifying_morphology_terms"


def derive_outcomes(population, config):
    if YOUNG_OUTCOME in config["types"]:
        age = population["Age at diagnosis"]
        population = population.assign(**{YOUNG_OUTCOME: pd.Series(
            np.where(age.lt(config["age_threshold"]), "Young", "Later"), index=age.index,
        ).where(age.notna())})
    if TARGET_OUTCOME in config["types"]:
        term = population["Tumour morphology"]
        target = config["target_morphology"]
        if QUALIFYING_TERMS in population:
            result = population[QUALIFYING_TERMS].map(
                lambda values: ("Present" if target in values else "Absent") if isinstance(values, frozenset) and values else None,
            )
        else:
            result = pd.Series(np.where(term.eq(target), "Present", "Absent"), index=term.index).where(term.notna())
        population = population.assign(**{TARGET_OUTCOME: result})
    return population


def analysis_population(connection, definitions, *, context=False):
    parts, records, exclusions = [], 0, 0
    source_rows, source_dogs = set(), set()
    for index, definition in enumerate(definitions):
        matching, selected = load_cohort(connection, global_query(definition["global_filters"]), definition)
        if context:
            source_rows.update(matching["Source row"])
            if DOG_KEY in matching:
                source_dogs.update(matching[DOG_KEY].dropna())
        if definition["unit"] == "Individual dog" and "Tumour morphology" in matching:
            terms = matching.dropna(subset=["Tumour morphology"]).groupby(DOG_KEY)["Tumour morphology"].agg(frozenset)
            selected = selected.assign(**{QUALIFYING_TERMS: selected[DOG_KEY].map(terms)})
        records += len(matching)
        exclusions += len(matching) - len(selected)
        label = f"{index + 1}. {definition['name'] or 'Current cohort'}"
        parts.append(selected.assign(**{MEMBERSHIP: label}))
    result = pd.concat(parts, ignore_index=True), records, exclusions
    return (*result, len(source_rows), len(source_dogs)) if context else result


def run_analysis(connection, config):
    population, candidate_records, index_excluded = analysis_population(connection, config["cohorts"])
    return calculate_analysis(population, config, candidate_records, index_excluded)


def calculate_analysis(population, config, candidate_records, index_excluded):
    types, method = config["types"], config["method"]
    alpha, confidence, correction = config["alpha"], config["confidence"], config["correction"]
    population = derive_outcomes(population, config)
    data = prepare(population, types)
    for field, kind in types.items():
        if kind == "Binary" and data[field].nunique() > 2:
            raise ValueError(f"{field} has more than two observed levels. Choose a categorical classification or restrict the cohort.")
    assumptions = []
    tables = {"Missing data": data.isna().sum().rename("Missing or invalid").rename_axis("Variable").reset_index()}
    complete = data.dropna()
    if method != DESCRIPTIVE and len(complete) < 3:
        raise ValueError("Fewer than three complete observations. Review the cohort and missing values.")
    records = population.loc[complete.index, "Source row"]
    ids = population.loc[complete.index, DOG_KEY] if DOG_KEY in population else pd.Series(pd.NA, index=complete.index)
    repeated, unknown = bool(ids.dropna().duplicated().any()), bool(ids.isna().any())
    overlapping_records = records.duplicated().any()
    # Clustering handles repeated dogs, but a duplicated source row changes the study sample itself.
    if method != DESCRIPTIVE and overlapping_records:
        raise ValueError("The same source record appears in several selected cohorts. Use descriptive comparisons or define disjoint cohorts.")
    if method != DESCRIPTIVE and not config["confirm_design"]:
        raise ValueError("Confirm the design checks before running inference.")
    if method not in MODELS and method != DESCRIPTIVE and (repeated or unknown):
        raise ValueError("Independent tests require one observation per identified dog. Use a dog-level cohort or clustered regression.")
    if method == DESCRIPTIVE:
        tables["Table 1"] = descriptive(data, types, config["strata"], confidence)
        assumptions.append("Descriptive intervals are unadjusted and assume independent observations. With repeated dogs or overlapping cohorts, treat these intervals as unavailable.")
        dogs = population[DOG_KEY] if DOG_KEY in population else pd.Series(pd.NA, index=population.index)
        if dogs.isna().any() or dogs.dropna().duplicated().any() or population["Source row"].duplicated().any():
            cols = [c for c in tables["Table 1"] if " CI " in c]
            if cols:
                tables["Table 1"][cols] = None
            assumptions.append("Intervals were suppressed because animal independence could not be established.")
        used = population
    elif method == MATRIX:
        names = list(types)
        if len(names) < 2 or len(names) > 12 or any(types[name] not in NUMERIC_TYPES for name in names):
            raise ValueError("Select 2–12 numeric variables for a correlation matrix.")
        if any(complete[name].nunique() < 2 for name in names):
            raise ValueError("Every matrix variable must vary in the complete cases.")
        rank = config["matrix_method"] == "Spearman"
        matrix = complete.corr(method="spearman" if rank else "pearson")
        pairs = []
        for x, y in combinations(names, 2):
            test = (stats.spearmanr if rank else stats.pearsonr)(complete[x], complete[y])
            row = {"Variable A": x, "Variable B": y, "Correlation": float(test.statistic), "P-value": float(test.pvalue)}
            if not rank and len(complete) >= 4:
                ci = test.confidence_interval(confidence)
                row.update({"CI lower": ci.low, "CI upper": ci.high})
            pairs.append(row)
        tables["Correlation matrix"] = matrix
        tables["Pairwise correlation family"] = pd.DataFrame(adjust(pairs, correction, alpha))
        assumptions.append("Pearson assesses linear association. Spearman assesses monotonic association. Matrix uses a common complete-case sample.")
        used = complete
    elif method in MODELS:
        if unknown:
            raise ValueError("Regression requires an animal identifier for every complete observation to check independence.")
        groups = ids.to_numpy() if repeated else None
        regressors = [*config["predictors"], *config["controls"]]
        y = config["outcome"]
        if (method in MODELS[:1] + MODELS[2:3]) == (types[y] in NUMERIC_TYPES):
            raise ValueError("Use a categorical outcome for logistic models and a numeric outcome for linear or count models.")
        result, diagnostics = regression(complete, y, regressors, types, config["references"], method, confidence, groups)
        tables["Adjusted model"] = result
        if method == MODELS[0]:
            crude_tables = []
            for predictor in config["predictors"]:
                try:
                    crude, _ = regression(complete, y, [predictor], types, config["references"], method, confidence, groups, diagnose=False)
                    crude_tables.append(crude.assign(Predictor=predictor))
                except ValueError as exc:
                    assumptions.append(f"Crude fit unavailable for {predictor}: {exc}")
            if crude_tables:
                tables["Crude models"] = pd.concat(crude_tables, ignore_index=True)
        tables["Model diagnostics"] = pd.DataFrame([{"Diagnostic": k, "Value": str(v)} for k, v in diagnostics.items()])
        assumptions.append("Regression requires defensible functional form and adequate variation. Covariate adjustment does not establish causality.")
        if repeated:
            assumptions.append("Standard errors are clustered by animal. Repeated records remain in the model. Cluster covariance does not model within-dog trajectories.")
        if method in MODELS[3:]:
            assumptions.append("Count effects are ratios of expected counts in the selected observations, with no population exposure offset.")
        used = complete
    else:
        x, y = config["predictors"][0], config["outcome"]
        main, extra = bivariate(complete, x, y, types, method, confidence, correction, alpha)
        tables.update(Result=main, **extra)
        assumptions.append("Independent observations are required. Small samples, ties, outliers and sparse categories can limit inference.")
        used = complete
    return {
        "tables": tables, "assumptions": assumptions, "plot_data": data.loc[used.index],
        "counts": {
            "Matching records before index selection": int(candidate_records), "Records removed by index selection": int(index_excluded),
            "Eligible analysis observations": len(population), "Analysed observations": len(used),
            "Observations excluded from analysis": len(population) - len(used),
            "Distinct analysed dogs": int(population.loc[used.index, DOG_KEY].nunique()) if DOG_KEY in population else None,
            "Analysis observations without an animal ID": int(population.loc[used.index, DOG_KEY].isna().sum()) if DOG_KEY in population else len(used),
        },
    }
