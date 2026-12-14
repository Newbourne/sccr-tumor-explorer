from contextlib import closing
import sqlite3

from fastapi.testclient import TestClient
import pytest

from sccr import api
from sccr.data.registry import BEHAVIOR, DATABASE, connect

PATH = "/api/compare-variables"
MORPHOLOGY = "Tumour morphology"
METHOD = "Diagnostic method"
LYMPHOMA = "Malignant lymphoma (non-Hodgkin), NOS"


def fetch(client, rows=MORPHOLOGY, columns=METHOD, **cohort):
    response = client.post(PATH, json={"rows": rows, "columns": columns, "cohort": cohort})
    assert response.status_code == 200, response.text
    return response.json()


def test_swiss_reference_and_transpose():
    if not DATABASE.is_file():
        pytest.skip("Local SCCR snapshot is required")
    filters = {"filters": {BEHAVIOR: [3]}, "age_bands": ["<1 year", "1–<2 years"]}
    with TestClient(api.app) as client:
        result = fetch(client, **filters)
        transposed = fetch(client, METHOD, MORPHOLOGY, **filters)

    with closing(connect()) as connection:
        independent = connection.execute("""
            SELECT "Analysis", "Tumor morphology type term", COUNT(*)
            FROM tumors
            WHERE typeof("Age (years)") IN ('integer', 'real')
                AND "Age (years)" >= 0 AND "Age (years)" < 2 AND "Tumor biological behavior" = 3
            GROUP BY 1, 2
        """).fetchall()
    assert result["records"] == sum(row[2] for row in independent) == 140
    assert result["applied_filters"]["age_bands"] == filters["age_bands"]
    actual = {(cell["column_category"], cell["row_category"]): cell["records"]
              for cell in result["cells"] if cell["records"]}
    assert actual == {(method, morphology or "Missing"): count for method, morphology, count in independent}
    assert {method: sum(count for (name, _), count in actual.items() if method == name)
            for method in result["column_categories"]} == {"Histopathology": 78, "Cytology": 62}
    assert (actual["Histopathology", LYMPHOMA], actual["Cytology", LYMPHOMA]) == (5, 37)

    reverse = {(cell["row_category"], cell["column_category"]): cell for cell in transposed["cells"]}
    for cell in result["cells"]:
        match = reverse[cell["column_category"], cell["row_category"]]
        assert cell["records"] == match["records"]
        assert cell["distinct_dogs"] == match["distinct_dogs"]
        for metric in ("records", "percent", "distinct_dogs"):
            assert cell[f"row_{metric}"] == match[f"column_{metric}"]
            assert cell[f"column_{metric}"] == match[f"row_{metric}"]


def test_missing_dogs_denominators_and_empty_cohort(tmp_path, monkeypatch):
    path = tmp_path / "registry.sqlite3"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.executescript("""
            CREATE TABLE tumors ("Dog unique identifier", "Age (years)", "Sex", "Analysis");
            INSERT INTO tumors VALUES
                ('a', 0, 'female', 'Cytology'),
                ('a', 1, 'female', 'Histopathology'),
                (NULL, NULL, 'female', NULL);
        """)
    monkeypatch.setattr(api, "connect", lambda: connect(path))
    with TestClient(api.app) as client:
        result = fetch(client, "Age at diagnosis", METHOD)
        empty = fetch(client, "Age at diagnosis", METHOD, filters={"Sex": ["absent"]})
        filtered = fetch(client, "Age at diagnosis", METHOD, age_bands=["<1 year", "1–<2 years"])
    assert result["records"] == 3 and result["distinct_dogs"] == 1
    assert sum(cell["distinct_dogs"] for cell in result["cells"]) == 2
    assert "Missing" in result["column_categories"] and "Missing or invalid age" in result["row_categories"]
    assert all(cell["row_percent"] is None and cell["column_percent"] == 0
               for cell in result["cells"] if cell["row_category"] == "≥10 years")
    assert filtered["records"] == 2
    assert empty["records"] == empty["distinct_dogs"] == 0
    assert empty["row_categories"] == empty["column_categories"] == empty["cells"] == []


@pytest.mark.parametrize("rows, columns, cohort", [
    ("arbitrary SQL", METHOD, {}),
    (METHOD, METHOD, {}),
    (MORPHOLOGY, METHOD, {"filters": {"arbitrary SQL": ["x"]}}),
    (MORPHOLOGY, METHOD, {"filters": {BEHAVIOR: [2**63]}}),
    (MORPHOLOGY, METHOD, {"age_years": [2, 0]}),
    (MORPHOLOGY, METHOD, {"age_bands": ["0–2"]}),
    (MORPHOLOGY, METHOD, {"unknown": True}),
])
def test_invalid_requests(rows, columns, cohort):
    with TestClient(api.app) as client:
        response = client.post(PATH, json={"rows": rows, "columns": columns, "cohort": cohort})
    assert response.status_code == 422


def test_registry_dashboard_and_record_pagination():
    if not DATABASE.is_file():
        pytest.skip("Local SCCR snapshot is required")
    with TestClient(api.app) as client:
        overview = client.get("/api/registry/overview")
        first = client.get("/api/registry/records", params={"query": "lipoma"})
        second = client.get("/api/registry/records", params={"query": "lipoma", "page": 1})
        empty = client.get("/api/registry/records", params={"query": "nonexistent-sccr-test-record"})
        invalid = client.get("/api/registry/records", params={"page": -1})
    assert overview.status_code == first.status_code == second.status_code == empty.status_code == 200
    data = overview.json()
    assert data["summary"]["records"] == sum(year["Records"] for year in data["years"]) == 54_986
    first_page, second_page = first.json(), second.json()
    assert first_page["total"] == second_page["total"] > 25
    assert [first_page["page"], second_page["page"]] == [0, 1]
    assert first_page["records"][-1]["id"] < second_page["records"][0]["id"]
    assert empty.json()["records"] == []
    assert invalid.status_code == 422
