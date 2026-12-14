from contextlib import closing
import csv
from io import BytesIO, StringIO
import json
import sqlite3
from zipfile import ZipFile

import numpy as np
from openpyxl import load_workbook
import pandas as pd
import pytest
from scipy import stats
import statsmodels.api as sm

from sccr.analysis.runner import MATRIX, TARGET_OUTCOME, calculate_analysis, derive_outcomes, run_analysis
from sccr.data.cohorts import (
    ANCHORS, DOG_KEY, EMPTY, UNITS, archive_cohort, compile_rule, field_expressions,
    list_cohorts, load_cohort, overlap, save_cohort,
)
from sccr.analysis.charts import make_chart
from sccr.analysis.exports import csv_results, excel_results, export_config, image_metadata, replay_bundle
from sccr.analysis.methods import DESCRIPTIVE, MODELS, adjust, bivariate, descriptive, recommend, regression
from sccr.data.registry import DATABASE, connect
from sccr.data.reference_cohorts import install_reference_cohorts


def test_reference_cohorts_install_once_and_preserve_edits(tmp_path):
    if not DATABASE.is_file():
        pytest.skip("Local SCCR snapshot is required for reference cohort checks")
    store = tmp_path / "cohorts.sqlite3"
    with closing(connect()) as registry:
        installed = install_reference_cohorts(registry, store)
        assert [(counts["records"], counts["dogs"]) for _, counts in installed] == [
            (140, 137), (1149, 1116), (7792, 5101), (7459, 4820),
        ]
        cohort = next(entry for entry in list_cohorts(store) if entry["id"].endswith("young-malignant"))
        save_cohort({**cohort, "description": "Edited locally"}, cohort["id"], store)
        archive_cohort("sccr-reference-mammary-histopathology", store)
        install_reference_cohorts(registry, store)
    active = list_cohorts(store)
    assert len(active) == 3
    edited = next(entry for entry in active if entry["id"] == cohort["id"])
    assert edited["description"] == "Edited locally" and edited["revision"] == 2
    assert len(list_cohorts(store, history=True)) == 5


@pytest.fixture
def db():
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.create_function("casefold", 1, lambda value: str(value).casefold())
        connection.executescript("""
            CREATE TABLE tumors (id INTEGER PRIMARY KEY, "Dog unique identifier", "Age (years)",
                "Date of diagnosis", "Sex", "Tumor biological behavior", "Analysis", "Dog breed grouped");
            INSERT INTO tumors VALUES
                (1, 'a', 1.8, '2008-01-01', 'female', 3, 'Cytology', 'Labrador Retriever'),
                (2, 'a', 3, '2009-01-01', 'female', 0, 'Histopathology', 'Labrador Retriever'),
                (3, 'b', 2.2, '2009-01-01', 'male', 3, 'Histopathology', 'Golden Retriever'),
                (4, 'c', -1, '2009-01-01', NULL, 3, 'Histopathology', 'Golden Retriever'),
                (5, 'd', '2', NULL, 'male', 1, 'Cytology', 'Mixed'),
                (6, NULL, 1.5, '2009-01-01', 'female', 3, 'Cytology', 'Mixed');
        """)
        yield connection


def group(join, *children):
    return {"join": join, "children": list(children)}


def condition(field, op, value=None):
    return {"field": field, "op": op, "value": value}


def definition(**values):
    return {"name": "Test", "unit": UNITS[0], "anchor": ANCHORS[0], "include": EMPTY,
            "exclude": EMPTY, "global_filters": dict(search="", filters={}, diagnosis_years=None, age_years=None,
                                                      include_unknown_age=False, site_code_prefix=""), **values}


def test_nested_rules_exclusion_and_qualified_counts(db):
    cohort = definition(
        include=group("AND", condition("Age at diagnosis", "At most", 3),
                      group("OR", condition("Breed", "Contains", "retriever"), condition("Tumour behaviour", "Equals", "3"))),
        exclude=group("NOT", condition("Sex", "Is not missing")),
    )
    matched, records = load_cohort(db, ("", []), cohort)
    assert sorted(records["Source row"]) == [1, 2, 3, 6]
    assert matched[DOG_KEY].nunique() == 2
    assert records.set_index("Source row").loc[2, "Qualifying records per dog"] == 2
    _, dogs = load_cohort(db, ("", []), {**cohort, "unit": UNITS[1], "anchor": ANCHORS[1]})
    assert sorted(dogs["Source row"]) == [2, 3]
    _, malignant = load_cohort(db, ("", []), {**cohort, "unit": UNITS[1], "anchor": ANCHORS[2]})
    assert sorted(malignant["Source row"]) == [1, 3]


def test_missing_and_empty(db):
    bad = definition(include=group("AND", condition("Age at diagnosis", "Is missing")))
    frame, _ = load_cohort(db, ("", []), bad)
    assert sorted(frame["Source row"]) == [4, 5]
    assert load_cohort(db, ("WHERE 0", []), bad)[1].empty
    _, records = load_cohort(db, ("WHERE id = ?", [2]), definition())
    assert records["Registry records per dog"].iloc[0] == 2
    assert records["Qualifying records per dog"].iloc[0] == 1


def test_sql_safety(db):
    fields = field_expressions(db)
    malicious = "x'); DROP TABLE tumors;--"
    sql, params = compile_rule(condition("Breed", "Equals", malicious), fields)
    assert malicious not in sql and params == [malicious]
    frame, _ = load_cohort(db, ("", []), definition(include=group("AND", condition("Breed", "Equals", malicious))))
    assert frame.empty and db.execute("SELECT COUNT(*) FROM tumors").fetchone()[0] == 6
    for rule in (condition(malicious, "Equals", "x"), condition("Breed", malicious), condition("Age at diagnosis", "Equals", "NaN")):
        with pytest.raises(ValueError):
            compile_rule(rule, fields)


def test_persistence_and_overlap(db, tmp_path):
    path = tmp_path / "cohorts.sqlite3"
    unique = save_cohort(definition(), path=path)
    save_cohort(definition(name="Updated"), unique, path)
    assert list_cohorts(path)[0]["revision"] == 2
    archive_cohort(unique, path)
    assert list_cohorts(path) == []
    assert [c["revision"] for c in list_cohorts(path, history=True)] == [2, 1]
    one, _ = load_cohort(db, ("WHERE id <= ?", [2]), definition())
    two, _ = load_cohort(db, ("WHERE id IN (?,?)", [2, 3]), definition())
    result = overlap({"A": one, "B": two})
    assert [item["Shared"] for item in result] == [1, 1]
    assert result[0]["Overlap (%)"] == pytest.approx(100 / 3)
    assert result[1]["Overlap (%)"] == 50


def test_descriptive_and_correction():
    numeric = pd.DataFrame({"Age": [1, 2, 3, np.nan], "Group": ["A", "A", "B", None]})
    table = descriptive(numeric, {"Age": "Continuous", "Group": "Nominal categorical"}, [], 0.95)
    assert table.loc[0, "Mean"] == 2
    assert table.loc[0, "Missing"] == 1
    assert table.loc[0, "IQR"] == 1
    expected = {"Holm": [0.03, 0.08, 0.08], "Bonferroni": [0.03, 0.12, 0.15],
                "Benjamini–Hochberg": [0.03, 0.05, 0.05]}
    for method, pvalues in expected.items():
        rows = adjust([{"P-value": p} for p in (0.01, 0.04, 0.05)], method, 0.05)
        assert [r["Adjusted p-value"] for r in rows] == pytest.approx(pvalues)


def test_test_recommendations_and_categorical_results():
    assert recommend("Binary", "Binary", (2, 2), sparse=True) == ["Fisher exact"]
    assert recommend("Nominal categorical", "Binary", (3, 2), sparse=True) == []
    types = {"x": "Binary", "y": "Binary"}
    pairs = [(x, y) for x, y, n in [("A", "No", 1), ("A", "Yes", 9), ("B", "No", 11), ("B", "Yes", 3)] for _ in range(n)]
    frame = pd.DataFrame(pairs, columns=["x", "y"])
    result, tables = bivariate(frame, "x", "y", types, "Fisher exact", 0.95, "Holm", 0.05)
    assert result.loc[0, "P-value"] == pytest.approx(stats.fisher_exact([[1, 9], [11, 3]]).pvalue)
    assert tables["Observed"].values.sum() == 24
    sparse = frame.iloc[[0, 1, 2, 10]]
    with pytest.raises(ValueError, match="sparse"):
        bivariate(sparse, "x", "y", types, "Chi-square", 0.95, "Holm", 0.05)


@pytest.mark.parametrize("method,library", [
    ("Independent t-test", lambda a, b: stats.ttest_ind(a, b, equal_var=True)),
    ("Welch t-test", lambda a, b: stats.ttest_ind(a, b, equal_var=False)),
    ("Mann–Whitney U", stats.mannwhitneyu),
])
def test_group_tests(method, library):
    a, b = np.arange(50), np.arange(50) + 4
    frame = pd.DataFrame({"Group": ["first"] * 50 + ["second"] * 50, "Age": np.r_[a, b]})
    result, checks = bivariate(frame, "Group", "Age", {"Group": "Binary", "Age": "Continuous"}, method, 0.95, "Holm", 0.05)
    assert result.loc[0, "P-value"] == pytest.approx(library(a, b).pvalue)
    assert len(checks["Assumption checks"]) == 2


@pytest.mark.parametrize("method,library", [("One-way ANOVA", stats.f_oneway), ("Kruskal–Wallis", stats.kruskal)])
def test_posthoc_family(method, library):
    groups = [np.arange(40) + offset for offset in (0, 5, 8)]
    frame = pd.DataFrame({"x": np.repeat(["A", "B", "C"], 40), "y": np.concatenate(groups)})
    result, checks = bivariate(frame, "x", "y", {"x": "Nominal categorical", "y": "Continuous"}, method, 0.95, "Holm", 0.05)
    assert result.loc[0, "P-value"] == pytest.approx(library(*groups).pvalue)
    assert len(checks["Post-hoc family"]) == 3


def test_cluster_logistic_matches_reference():
    rng = np.random.default_rng(84)
    x = rng.normal(size=240)
    p = 1 / (1 + np.exp(-0.7 * x))
    y = rng.binomial(1, p)
    groups = np.repeat(np.arange(80), 3)
    frame = pd.DataFrame({"x": x, "y": np.where(y, "yes", "no")})
    model, diagnostics = regression(frame, "y", ["x"], {"x": "Continuous", "y": "Binary"}, {"y": "no"},
                                    MODELS[0], 0.95, groups)
    baseline = sm.Logit(y, sm.add_constant(x)).fit(disp=False, cov_type="cluster", cov_kwds={"groups": groups})
    assert model["Coefficient"].tolist() == pytest.approx(baseline.params)
    assert model["SE"].tolist() == pytest.approx(baseline.bse)
    assert diagnostics["Clusters"] == 80


@pytest.mark.parametrize("index", [1, 2, 3, 4])
def test_additional_models(index):
    rng = np.random.default_rng(17)
    x = rng.normal(size=500)
    if index == 1:
        y = 2 * x + rng.normal(size=len(x))
    elif index == 2:
        y = np.where(x + rng.normal(size=len(x)) > 0.6, "B", np.where(rng.random(len(x)) > 0.5, "A", "C"))
    elif index == 3:
        y = rng.poisson(np.exp(0.6 + 0.4 * x))
    else:
        y = rng.poisson(rng.gamma(2, np.exp(0.6 + 0.4 * x) / 2))
    frame = pd.DataFrame({"x": x, "y": y})
    model, info = regression(frame, "y", ["x"], {"x": "Continuous", "y": "Nominal categorical" if index == 2 else "Continuous"},
                             {}, MODELS[index], 0.95)
    assert info["Converged"] and np.isfinite(model["Coefficient"]).all()


def config(**values):
    return {"question": "Test", "intent": "Exploratory", "unit": UNITS[0], "method": DESCRIPTIVE,
            "types": {"Age at diagnosis": "Continuous"}, "alpha": 0.05, "confidence": 0.95,
            "correction": "Holm", "strata": [], "confirm_design": True, "references": {},
            "cohorts": [definition()], **values}


def test_dependence_and_exports(db, tmp_path):
    cohort = definition()
    matching, selected = load_cohort(db, ("", []), cohort)
    repeated = config(method="Pearson correlation", types={"Age at diagnosis": "Continuous", "Diagnosis year": "Temporal"},
                      predictors=["Age at diagnosis"], outcome="Diagnosis year")
    with pytest.raises(ValueError, match="Independent"):
        calculate_analysis(selected, repeated, len(matching), 0)
    result = run_analysis(db, config())
    assert result["counts"]["Analysed observations"] == 6
    assert result["tables"]["Table 1"].iloc[0]["Mean CI lower"] is None
    path = tmp_path / "snapshot.sqlite3"
    path.write_bytes(b"fake snapshot")
    exported = export_config(config(), result, path)
    assert exported["counts"]["Distinct analysed dogs"] == 4
    assert any(row["Table"] == "Table 1" for row in csv.DictReader(StringIO(csv_results(result).decode("utf-8-sig"))))
    assert load_workbook(BytesIO(excel_results(result, exported))).sheetnames == ["Methods", "Missing data", "Table 1"]
    with ZipFile(BytesIO(replay_bundle(result, exported))) as bundle:
        assert {"reproduce.py", "summary.xlsx", "methods.txt", "sccr/analysis/runner.py", "sccr/data/registry.py"}.issubset(bundle.namelist())
        assert b"from sccr.analysis.runner import run_analysis" in bundle.read("reproduce.py")
        assert json.loads(bundle.read("analysis.json"))["dataset_sha256"] == exported["dataset_sha256"]


def test_correlation_matrix_and_overlap_guard():
    frame = pd.DataFrame({"x": [1, 2, 3, 5, 9], "y": [1, 3, 2, 5, 7],
                          DOG_KEY: ["a", "b", "c", "d", "e"], "Source row": range(5)})
    settings = config(method=MATRIX, types={"x": "Continuous", "y": "Continuous"}, matrix_method="Pearson")
    result = calculate_analysis(frame, settings, 5, 0)
    assert result["tables"]["Correlation matrix"].loc["x", "y"] == pytest.approx(stats.pearsonr(frame.x, frame.y).statistic)
    duplicate = pd.concat([frame, frame.head(1)], ignore_index=True)
    with pytest.raises(ValueError, match="source record"):
        calculate_analysis(duplicate, settings, 6, 0)
    with pytest.raises(ValueError, match="Fewer"):
        calculate_analysis(frame.head(2), settings, 2, 0)


def test_presence_uses_all_qualifying_diagnoses():
    data = pd.DataFrame({"Tumour morphology": ["A", "B", None],
                         "_qualifying_morphology_terms": [frozenset({"A", "B"}), frozenset({"B"}), np.nan]})
    result = derive_outcomes(data, {"types": {TARGET_OUTCOME: "Binary"}, "target_morphology": "A"})
    assert result[TARGET_OUTCOME].iloc[:2].tolist() == ["Present", "Absent"]
    assert pd.isna(result[TARGET_OUTCOME].iloc[2])


@pytest.mark.parametrize("kind,x,y", [
    ("Histogram", "Age", None), ("Q-Q plot", "Age", None), ("Box plot", "Sex", "Age"),
    ("Violin plot", "Sex", "Age"), ("Confidence interval plot", "Sex", "Age"),
    ("Scatter plot", "Age", "Diagnosis year"), ("Regression plot", "Age", "Diagnosis year"),
    ("Frequency bars", "Sex", None), ("Stacked bars", "Sex", "Method"),
    ("Proportional bars", "Sex", "Method"), ("Contingency heatmap", "Sex", "Method"),
    ("Temporal trend", "Diagnosis year", "Method"),
    ("Correlation heatmap", None, None), ("Forest plot", None, None),
])
def test_chart_specifications(kind, x, y):
    data = pd.DataFrame({"Age": range(12), "Diagnosis year": np.repeat([2008, 2009, 2010], 4),
                         "Sex": ["female", "male"] * 6, "Method": ["Histopathology", "Cytology", "Cytology"] * 4})
    result = {"plot_data": data, "tables": {
        "Correlation matrix": data[["Age", "Diagnosis year"]].corr(),
        "Adjusted model": pd.DataFrame({"Outcome": ["y"], "Term": ["Age"], "Effect": [1.1],
                                         "CI lower": [1.01], "CI upper": [1.3]}),
    }}
    settings = dict(kind=kind, x=x, y=y, title="Test", xlabel="", ylabel="", palette="viridis", order="ascending", width=500, height=300)
    spec = make_chart(result, {}, settings, 0.95).to_dict()
    assert spec["title"] == "Test"
    if kind == "Histogram":
        import vl_convert
        from PIL import Image
        png, svg = image_metadata(vl_convert.vegalite_to_png(spec, scale=3), vl_convert.vegalite_to_svg(spec), {"name": "Cohort"})
        assert json.loads(Image.open(BytesIO(png)).info["SCCR analysis"]) == {"name": "Cohort"}
        assert '<metadata>{"name": "Cohort"}</metadata>' in svg


@pytest.mark.skipif(not DATABASE.is_file(), reason="Local registry snapshot is optional")
def test_sccr_reference_counts():
    with closing(connect()) as db:
        matching, _ = load_cohort(db, ("", []), definition())
        assert len(matching) == 54986 and matching[DOG_KEY].nunique() == 42743
        assert matching["Diagnostic method"].value_counts().to_dict() == {"Histopathology": 41363, "Cytology": 13623}
        assert matching["Tumour behaviour"].value_counts().to_dict() == {0: 26219, 1: 10833, 2: 188, 3: 17746}
        assert matching["Age at diagnosis"].count() == 53976
        raw_age = matching["Age at diagnosis"]
        assert raw_age.median() == 9
        young = matching[raw_age.lt(2) & matching["Malignancy"].eq("Malignant")]
        assert young["Diagnostic method"].value_counts().to_dict() == {"Histopathology": 78, "Cytology": 62}
