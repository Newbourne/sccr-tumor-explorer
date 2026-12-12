"""Statistical calculations independent of Streamlit and registry storage."""

from itertools import combinations
import warnings

import numpy as np
import pandas as pd
from scipy import stats
from scipy.stats.contingency import odds_ratio
import statsmodels.api as sm
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.outliers_influence import variance_inflation_factor

from sccr.data.cohorts import DOG_KEY

TYPES = ("Continuous", "Binary", "Nominal categorical", "Ordinal categorical", "Temporal")
NUMERIC_TYPES = {"Continuous", "Temporal"}
CORRECTIONS = {"Bonferroni": "bonferroni", "Holm": "holm", "Benjamini–Hochberg": "fdr_bh"}
MODELS = ("Binary logistic regression", "Linear regression", "Multinomial logistic regression",
          "Poisson regression", "Negative binomial regression")
DESCRIPTIVE = "Descriptive statistics / Table 1"
LIMITATION = (
    "These analyses describe registered tumour records or dogs represented in those records. "
    "Population incidence, prevalence, relative risk and age-standardised rates require defined populations at risk "
    "and appropriate observation time. Associations can reflect selection, confounding or diagnostic practice."
)


def clean_series(series, kind):
    if kind in NUMERIC_TYPES:
        return pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan)
    return series.astype("string").str.strip().replace("", pd.NA)


def prepare(frame, types):
    return pd.DataFrame({name: clean_series(frame[name], kind) for name, kind in types.items()}, index=frame.index)


def recommend(x_type, y_type, groups, sparse=False):
    numeric = (x_type in NUMERIC_TYPES, y_type in NUMERIC_TYPES)
    if all(numeric):
        return ["Pearson correlation", "Spearman correlation"]
    if not any(numeric):
        if sparse:
            return ["Fisher exact"] if groups == (2, 2) else []
        return ["Chi-square", "Fisher exact"] if groups == (2, 2) else ["Chi-square"]
    count = groups[1] if numeric[0] else groups[0]
    if count == 2:
        return ["Welch t-test", "Independent t-test", "Mann–Whitney U"]
    return ["One-way ANOVA", "Kruskal–Wallis"] if count > 2 else []


def adjust(rows, correction, alpha):
    if rows:
        adjusted = multipletests([r["P-value"] for r in rows], alpha=alpha, method=CORRECTIONS[correction])[1]
        for row, value in zip(rows, adjusted):
            row["Adjusted p-value"] = float(value)
    return rows


def descriptive(frame, types, strata, confidence):
    labels = strata[0] if len(strata) == 1 else strata
    sections = frame.groupby(labels, dropna=False, sort=False) if strata else [("Overall", frame)]
    rows = []
    for group, segment in sections:
        if strata:
            keys = group if isinstance(group, tuple) else (group,)
            group = " / ".join("Missing" if pd.isna(v) else str(v) for v in keys)
        for name, kind in types.items():
            if name in strata:
                continue
            values = segment[name].dropna()
            n, missing = len(values), len(segment) - len(values)
            base = {"Stratum": group, "Variable": name, "Valid N": n, "Missing": missing, "Total N": len(segment)}
            if kind in NUMERIC_TYPES:
                row = base.copy()
                if n:
                    q1, q3 = values.quantile([0.25, 0.75])
                    mean, sd = float(values.mean()), float(values.std()) if n > 1 else None
                    margin = stats.t.ppf((1 + confidence) / 2, n - 1) * sd / np.sqrt(n) if sd is not None else None
                    row.update({"Mean": mean, "Median": values.median(), "SD": sd, "Minimum": values.min(),
                                "Maximum": values.max(), "Q1": q1, "Q3": q3, "IQR": q3 - q1,
                                "Mean CI lower": mean - margin if margin is not None else None,
                                "Mean CI upper": mean + margin if margin is not None else None})
                rows.append(row)
            else:
                for level, count in values.value_counts().items():
                    ci = stats.binomtest(int(count), n).proportion_ci(confidence, method="wilson")
                    rows.append({**base, "Category": str(level), "Count": count, "Percent of valid": 100 * count / n,
                                 "Proportion CI lower": ci.low, "Proportion CI upper": ci.high})
                if missing:
                    rows.append({**base, "Category": "Missing", "Count": missing})
    return pd.DataFrame(rows)


def outcome_row(name, result, effect=None, **extra):
    if not np.isfinite([result.statistic, result.pvalue]).all():
        raise ValueError("The statistic is undefined for these observations.")
    return {"Method": name, "Statistic": float(result.statistic), "P-value": float(result.pvalue),
            "Effect": effect, **extra}


def bivariate(data, x, y, types, method, confidence, correction, alpha):
    x_num, y_num = (types[name] in NUMERIC_TYPES for name in (x, y))
    extras = {}
    if x_num and y_num:
        if len(data) < 3 or min(data[x].nunique(), data[y].nunique()) < 2:
            raise ValueError("Correlation needs at least three observations and variation on both axes.")
        function = stats.pearsonr if method == "Pearson correlation" else stats.spearmanr
        result = function(data[x], data[y])
        row = outcome_row(method, result, float(result.statistic))
        if method == "Pearson correlation" and len(data) >= 4:
            ci = result.confidence_interval(confidence)
            row.update({"CI lower": ci.low, "CI upper": ci.high})
        return pd.DataFrame([row]), extras
    if not x_num and not y_num:
        observed = pd.crosstab(data[x], data[y])
        if min(observed.shape) < 2:
            raise ValueError("Each categorical variable needs at least two observed categories.")
        test = stats.chi2_contingency(observed, correction=False)
        sparse = (test.expected_freq < 1).any() or (test.expected_freq < 5).mean() > 0.2
        if method == "Chi-square" and sparse:
            raise ValueError("Expected counts are too sparse for chi-square. Use Fisher exact for a 2 × 2 table or revise categories.")
        if method == "Fisher exact" and observed.shape != (2, 2):
            raise ValueError("Fisher exact is available for 2 × 2 tables.")
        result = stats.fisher_exact(observed) if method == "Fisher exact" else test
        effect = np.sqrt(test.statistic / (observed.values.sum() * (min(observed.shape) - 1)))
        residuals = (observed - test.expected_freq) / np.sqrt(
            test.expected_freq * (1 - observed.sum(axis=1).to_numpy()[:, None] / len(data))
            * (1 - observed.sum(axis=0).to_numpy()[None, :] / len(data))
        )
        extras.update(Observed=observed, Expected=pd.DataFrame(test.expected_freq, index=observed.index, columns=observed.columns),
                      **{"Standardised residuals": residuals})
        if method == "Fisher exact" and not np.isfinite(result.statistic):
            row = {"Method": method, "Statistic": float(result.statistic), "P-value": float(result.pvalue), "Effect": effect}
        else:
            row = outcome_row(method, result, float(effect))
        row["Effect measure"] = "Cramér's V"
        if observed.shape == (2, 2):
            estimate = odds_ratio(observed.to_numpy(), kind="conditional")
            ci = estimate.confidence_interval(confidence)
            row.update({"Odds ratio": estimate.statistic, "OR CI lower": ci.low, "OR CI upper": ci.high,
                        "OR orientation": f"Rows {list(observed.index)} · columns {list(observed.columns)}"})
        return pd.DataFrame([row]), extras
    value, factor = (x, y) if x_num else (y, x)
    grouped = list(data.groupby(factor, sort=True)[value])
    samples = [part.to_numpy(dtype=float) for _, part in grouped]
    if len(samples) < 2 or any(len(a) < 2 for a in samples):
        raise ValueError("At least two groups with two complete observations each are required.")
    if data[value].nunique() < 2:
        raise ValueError("The numeric variable has no variation.")
    checks = [{"Group": str(label), "N": len(a), "Shapiro–Wilk p": stats.shapiro(a).pvalue
               if 3 <= len(a) <= 5000 and np.ptp(a) > 0 else None} for (label, _), a in zip(grouped, samples)]
    levene = stats.levene(*samples, center="median").pvalue
    extras["Assumption checks"] = pd.DataFrame(checks).assign(**{"Levene p": levene})
    if method in ("Independent t-test", "One-way ANOVA") and np.isfinite(levene) and levene < alpha:
        raise ValueError("Levene flags unequal spread. Consider Welch for two groups or a rank test with its own assumptions.")
    if method in ("Independent t-test", "Welch t-test", "One-way ANOVA") and any(
        item["N"] < 30 and item["Shapiro–Wilk p"] is not None and item["Shapiro–Wilk p"] < alpha
        for item in checks
    ):
        raise ValueError("Normality is questionable in a small group. Inspect the Q-Q plot or consider a rank test.")
    if method in ("Independent t-test", "Welch t-test", "Mann–Whitney U") and len(samples) != 2:
        raise ValueError("This test requires exactly two observed groups.")
    if method in ("Independent t-test", "Welch t-test"):
        test = stats.ttest_ind(*samples, equal_var=method == "Independent t-test")
        ci = test.confidence_interval(confidence)
        row = outcome_row(method, test, float(samples[0].mean() - samples[1].mean()),
                          **{"Effect measure": "Mean difference", "CI lower": ci.low, "CI upper": ci.high})
    elif method == "Mann–Whitney U":
        test = stats.mannwhitneyu(*samples, alternative="two-sided")
        row = outcome_row(method, test, 2 * test.statistic / (len(samples[0]) * len(samples[1])) - 1,
                          **{"Effect measure": "Rank biserial correlation"})
    else:
        test = (stats.f_oneway if method == "One-way ANOVA" else stats.kruskal)(*samples)
        n, k = len(data), len(samples)
        effect = ((k - 1) * test.statistic / ((k - 1) * test.statistic + n - k)
                  if method == "One-way ANOVA" else max(0, (test.statistic - k + 1) / (n - k)))
        row = outcome_row(method, test, effect, **{"Effect measure": "Eta squared" if method == "One-way ANOVA" else "Rank epsilon squared"})
        if k > 25:
            raise ValueError("Limit the analysis to 25 groups for interpretable pairwise comparisons.")
        pairs = []
        for (i, a), (j, b) in combinations(enumerate(samples), 2):
            post_method = "Welch t-test" if method == "One-way ANOVA" else "Mann–Whitney U"
            post = stats.ttest_ind(a, b, equal_var=False) if method == "One-way ANOVA" else stats.mannwhitneyu(a, b)
            pairs.append(outcome_row(post_method, post, **{"Contrast": f"{grouped[i][0]} vs {grouped[j][0]}"}))
        extras["Post-hoc family"] = pd.DataFrame(adjust(pairs, correction, alpha))
    if len(samples) == 2:
        row["Contrast"] = f"{grouped[0][0]} vs {grouped[1][0]}"
    return pd.DataFrame([row]), extras


def design_matrix(data, predictors, types, references):
    columns = {}
    blocks = {}
    levels = {}
    for i, field in enumerate(predictors):
        name = f"x{i}"
        series = data[field]
        if types[field] in NUMERIC_TYPES:
            columns[name] = series.astype(float)
            levels[name] = field
            blocks[field] = [name]
            continue
        counts = series.value_counts()
        if not 2 <= len(counts) <= 25 or counts.min() < 5:
            raise ValueError(f"{field} needs 2–25 levels and at least five complete observations per level.")
        reference = references.get(field, str(sorted(counts.index)[0]))
        if reference not in counts.index:
            raise ValueError(f"The reference for {field} is absent after complete-case selection.")
        blocks[field] = []
        for j, level in enumerate(sorted(counts.index)):
            if level != reference:
                key = f"{name}_{j}"
                columns[key] = series.eq(level).astype(float)
                levels[key] = f"{field}: {level} vs {reference}"
                blocks[field].append(key)
    matrix = sm.add_constant(pd.DataFrame(columns, index=data.index), has_constant="add")
    levels["const"] = "Intercept"
    if len(matrix) <= matrix.shape[1] or np.linalg.matrix_rank(matrix) < matrix.shape[1]:
        raise ValueError("The model design is rank deficient. Remove redundant predictors or combine sparse levels.")
    return matrix, blocks, levels


def regression(data, y, predictors, types, references, model, confidence, groups=None, diagnose=True):
    matrix, blocks, levels = design_matrix(data, predictors, types, references)
    response = data[y]
    labels = []
    if model in (MODELS[0], MODELS[2]):
        counts = response.value_counts()
        expected = len(counts) == 2 if model == MODELS[0] else 3 <= len(counts) <= 10
        if not expected or counts.min() < 5:
            raise ValueError("The outcome has too few eligible classes or fewer than five observations in a class.")
        reference = references.get(y, str(sorted(counts.index)[0]))
        if reference not in counts.index:
            raise ValueError("The outcome reference is absent after complete-case selection.")
        labels = [reference, *[str(v) for v in sorted(counts.index) if v != reference]]
        response = response.map({value: i for i, value in enumerate(labels)}).astype(int)
        for field in predictors:
            if types[field] not in NUMERIC_TYPES and (pd.crosstab(data[field], response) == 0).any().any():
                raise ValueError(f"{field} has an empty predictor-by-outcome cell. Check separation before fitting.")
    else:
        response = response.astype(float)
        if response.nunique() < 2:
            raise ValueError("The outcome has no variation.")
        if model in MODELS[3:] and ((response < 0).any() or (response % 1 != 0).any()):
            raise ValueError("Count regression requires non-negative integer outcomes.")
    covariance = {"cov_type": "cluster", "cov_kwds": {"groups": groups}} if groups is not None else {}
    if groups is not None and len(set(groups)) < 20:
        raise ValueError("Cluster-robust inference requires at least 20 dogs in this application.")
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        engine = {
            MODELS[0]: lambda: sm.Logit(response, matrix).fit(disp=False, **covariance),
            MODELS[1]: lambda: sm.OLS(response, matrix).fit(**(covariance or {"cov_type": "HC3"})),
            MODELS[2]: lambda: sm.MNLogit(response, matrix).fit(disp=False, **covariance),
            MODELS[3]: lambda: sm.GLM(response, matrix, family=sm.families.Poisson()).fit(**covariance),
            MODELS[4]: lambda: sm.NegativeBinomial(response, matrix).fit(disp=False, **covariance),
        }[model]
        try:
            fit = engine()
        except (np.linalg.LinAlgError, RuntimeError, ValueError) as exc:
            raise ValueError(f"Model fitting failed. Inspect sparse levels, separation and scale. {exc}") from exc
    converged = getattr(fit, "converged", getattr(fit, "mle_retvals", {}).get("converged", True))
    if any("PerfectSeparation" in item.category.__name__ for item in captured):
        raise ValueError("Perfect separation was detected. Review the outcome and predictors before fitting logistic regression.")
    if not converged or not np.isfinite(np.asarray(fit.params)).all() or not np.isfinite(np.asarray(fit.bse)).all():
        raise ValueError("Model did not converge or has undefined uncertainty. Review separation, sparsity and model specification.")
    if model in (MODELS[0], MODELS[2]) and np.abs(np.asarray(fit.params)).max() > 30 and np.abs(np.asarray(fit.bse)).max() > 10:
        raise ValueError("Very large coefficients and uncertainty suggest separation. Review the predictors.")
    intervals = fit.conf_int(alpha=1 - confidence)
    rows = []
    equations = list(fit.params.columns) if model == MODELS[2] else [None]
    for i, equation in enumerate(equations):
        params = fit.params[equation] if equation is not None else fit.params
        errors = fit.bse[equation] if equation is not None else fit.bse
        pvalues = fit.pvalues[equation] if equation is not None else fit.pvalues
        for name, coefficient in params.items():
            outcome = f"{labels[i + 1]} vs {labels[0]}" if labels else y
            low, high = intervals.loc[(labels[i + 1], name)].tolist() if equation is not None and (labels[i + 1], name) in intervals.index else (
                intervals.iloc[i * len(params) + list(params.index).index(name)].tolist() if equation is not None else intervals.loc[name].tolist()
            )
            transform = model != MODELS[1] and name != "alpha"
            with np.errstate(over="ignore"):
                effect, lower, upper = (np.exp([coefficient, low, high]) if transform else (coefficient, low, high))
            rows.append({"Outcome": outcome, "Term": levels.get(name, name), "Coefficient": coefficient,
                         "SE": errors[name], "P-value": pvalues[name], "Effect": effect,
                         "CI lower": lower, "CI upper": upper})
    diagnostics = {"Converged": bool(converged), "N": int(fit.nobs), "Covariance": fit.cov_type,
                   "Clusters": len(set(groups)) if groups is not None else None,
                   "AIC": float(fit.aic), "Warnings": list(dict.fromkeys(str(w.message) for w in captured))}
    if model == MODELS[3]:
        diagnostics["Pearson dispersion"] = float(fit.pearson_chi2 / fit.df_resid)
        if diagnostics["Pearson dispersion"] > 1.5:
            diagnostics["Warnings"].append("Overdispersion is substantial. Consider negative binomial regression.")
    if model == MODELS[1]:
        diagnostics["R squared"] = float(fit.rsquared)
    if diagnose:
        diagnostics["VIF"] = {
            levels[name]: float(variance_inflation_factor(matrix.to_numpy(), i))
            for i, name in enumerate(matrix) if name != "const"
        }
        if any(v > 5 for v in diagnostics["VIF"].values()):
            diagnostics["Warnings"].append("Some predictors have elevated VIF. Review multicollinearity.")
    return pd.DataFrame(rows), diagnostics
