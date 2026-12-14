from io import BytesIO
import json
from zipfile import ZipFile

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from sccr.data import cohorts, investigations
from sccr.data.registry import BEHAVIOR, BREED, DATABASE, ROOT
from sccr.views.context import criteria_items, dataset_fingerprint, without_filters
from sccr.views.navigation import GROUPS
from sccr.views.study import design_messages
from sccr.views.templates import PRESETS, template_seed


def button(app, label):
    return next(widget for widget in app.button if widget.label == label)


def visit(app, title):
    app.button(key=f"nav-{title}").click().run()
    assert not app.exception, (title, app.exception)
    assert app.session_state["research_view"] == title


@pytest.fixture
def app(tmp_path, monkeypatch):
    if not DATABASE.is_file():
        pytest.skip("Local SCCR snapshot is required for UI reference checks")
    monkeypatch.setattr(cohorts, "STORE", tmp_path / "cohorts.sqlite3")
    monkeypatch.setattr(investigations, "STORE", tmp_path / "investigations.sqlite3")
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()


def test_sidebar_pages_and_filter_scope(app):
    assert app.title[0].value == "SCCR Tumor Explorer"
    for title in [*sum(GROUPS.values(), ()), "Home"]:
        visit(app, title)
    visit(app, "Compare Variables")
    app.multiselect(key=BEHAVIOR).set_value([3]).run()
    app.multiselect(key="compare_age_bands").set_value(["<1 year", "1–<2 years"]).run()
    assert any("140 matching tumour records" in caption.value for caption in app.caption)
    button(app, "Tumour morphology × Diagnostic method").click().run()
    assert not app.exception
    lymphoma = app.dataframe[0].value.loc["Malignant lymphoma (non-Hodgkin), NOS"]
    assert lymphoma["Histopathology"] == 5
    assert lymphoma["Cytology"] == 37
    visit(app, "Research Templates")
    button(app, "Young-onset Tumour Profile").click().run()
    assert not app.exception
    assert any("1,452 matching tumour records" in caption.value for caption in app.caption)
    assert any("overridden" in message.value for message in app.info)
    visit(app, "Compare Variables")
    assert app.multiselect(key="compare_age_bands").value == ["<1 year", "1–<2 years"]
    button(app, "Remove Tumour behaviour").click().run()
    assert not app.exception and app.multiselect(key=BEHAVIOR).value == []


def test_saved_cohort_and_statistics_handoff(app):
    visit(app, "Cohort Builder")
    next(widget for widget in app.checkbox if widget.label == "Limit age").check()
    button(app, "Apply eligibility filters").click().run()
    assert not app.exception
    assert any("1,452 matching tumour records" in caption.value for caption in app.caption)
    next(widget for widget in app.text_input if widget.label == "Cohort name").set_value("Under two").run()
    button(app, "Save cohort").click().run()
    assert not app.exception
    visit(app, "Saved Cohorts")
    button(app, "Open saved cohort").click().run()
    assert any("1,452 matching tumour records" in caption.value for caption in app.caption)
    app.multiselect(key="Sex").set_value(["female"]).run()
    assert any("1,452 matching tumour records" in caption.value for caption in app.caption)
    button(app, "Analyse This Cohort").click().run()
    assert not app.exception and app.session_state["research_view"] == "Statistical Analysis"
    assert any("1,452 matching tumour records" in caption.value for caption in app.caption)
    button(app, "Run analysis").click().run()
    assert not app.exception and app.metric[0].value == "1,452"


def test_wizard_steps_saved_investigation_and_exports(app, monkeypatch):
    import sccr.views.statistics as results

    original = results.replay_bundle
    calls = []

    def track(*args):
        value = original(*args)
        calls.append(value)
        return value

    monkeypatch.setattr(results, "replay_bundle", track)
    button(app, "Start New Investigation").click().run()
    app.text_input(key="wizard-1-1-question").set_value("Describe registry age").run()
    for _ in range(2):
        button(app, "Next step").click().run()
        assert not app.exception
    visit(app, "Registry Overview")
    visit(app, "New Investigation")
    assert app.session_state["wizard"]["step"] == 3
    for _ in range(2):
        button(app, "Next step").click().run()
        assert not app.exception
    button(app, "Run Investigation").click().run()
    assert not app.exception and not calls
    assert app.session_state["wizard"]["result"]["counts"]["Analysed observations"] == 54986
    button(app, "Prepare Excel and reproducibility bundle").click().run()
    assert len(calls) == 1
    with ZipFile(BytesIO(calls[0])) as bundle:
        assert json.loads(bundle.read("analysis.json"))["question"] == "Describe registry age"
        assert "reproduce.py" in bundle.namelist()
    button(app, "Save investigation").click().run()
    visit(app, "Saved Analyses")
    button(app, "Reopen investigation").click().run()
    assert not app.exception and app.session_state["wizard"]["step"] == 5
    assert app.session_state["wizard"]["question"] == "Describe registry age"


def test_breed_comparison_and_timeline(app):
    visit(app, "Research Templates")
    button(app, "Breed Comparison").click().run()
    assert not app.exception
    breeds = app.multiselect(key=BREED)
    breeds.set_value(["Golden Retriever", "Labrador Retriever"]).run()
    next(widget for widget in app.selectbox if widget.label == "Compare breeds by").set_value("Morphology term").run()
    assert len(app.get("vega_lite_chart")) == 1
    visit(app, "Dog Timeline")
    app.text_input(key="timeline_dog_id").set_value("57").run()
    assert not app.exception
    assert any("2 matching tumour records" in caption.value for caption in app.caption)
    assert any("ignored" in message.value for message in app.info)


def test_age_and_malignancy_template_runs_clustered_model(app):
    button(app, "Age and tumour malignancy").click().run()
    for _ in range(4):
        button(app, "Next step").click().run()
        assert not app.exception, app.exception
    assert button(app, "Run Investigation").disabled
    next(widget for widget in app.checkbox if "reviewed the design" in widget.label).check().run()
    button(app, "Run Investigation").click().run()
    assert not app.exception
    result = app.session_state["wizard"]["result"]
    assert any("clustered" in message for message in result["assumptions"])
    assert "Age at diagnosis" in result["tables"]["Adjusted model"]["Term"].tolist()


def test_effective_criteria_preserve_raw_values():
    raw = {"filters": {BEHAVIOR: [3], "Analysis": ["Cytology"], "Sex": ["female"], "Age group": [1]},
           "search": "mammary", "age_years": [0, 2], "diagnosis_years": [2008, 2012]}
    assert any(label == "Tumour behaviour" and value == "/3 Malignant" for _, label, value in criteria_items(raw))
    effective = without_filters(raw, (BEHAVIOR, "Age group", "Analysis", "Age (years)"))
    assert effective["filters"] == {"Sex": ["female"]} and effective["age_years"] is None
    assert raw["filters"][BEHAVIOR] == [3]


def test_dataset_change_and_saved_research(tmp_path):
    registry = tmp_path / "registry.sqlite3"
    registry.write_bytes(b"snapshot one")
    start = dataset_fingerprint(registry)
    path = tmp_path / "investigations.sqlite3"
    identity = investigations.save_investigation("Question", "Notes", {"method": "Table 1"}, start, path=path)
    registry.write_bytes(b"snapshot two")
    updated = dataset_fingerprint(registry)
    assert start != updated and investigations.list_investigations(path)[0]["dataset_sha256"] != updated
    investigations.save_investigation("Edited", "", {"method": "Table 1"}, updated, investigation_id=identity, path=path)
    assert investigations.list_investigations(path)[0]["dataset_sha256"] == updated


def test_templates_and_design_checks():
    assert len(PRESETS) == 8
    young = template_seed("Young-onset canine tumours")
    assert young["template_definition"]["include"]["children"][0]["op"] == "Less than"
    young["template_definition"]["include"]["children"].clear()
    assert template_seed("Young-onset canine tumours")["template_definition"]["include"]["children"]
    frame = pd.DataFrame({"Source row": [1, 1, 3, 4], "Animal ID": ["A", "A", "B", None]})
    predictors = pd.DataFrame({"age": [1, 2, None, 4]})
    issues, _, valid = design_messages(frame, predictors, "Welch t-test")
    assert valid == 3
    assert any("share source rows" in issue for issue in issues)
    assert any("dog identifier" in issue for issue in issues)
    assert any("independent observations" in issue for issue in issues)
