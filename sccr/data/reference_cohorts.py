"""Install versioned SCCR reference definitions in the local Saved Cohorts store."""

from contextlib import closing

from sccr.data.cohorts import ANCHORS, DOG_KEY, UNITS, global_query, load_cohort, save_cohort
from sccr.data.registry import connect


def rule(field, operator, value):
    return {"field": field, "op": operator, "value": value}


def age_malignancy(lower, upper):
    return [
        rule("Age at diagnosis", "At least", lower),
        rule("Age at diagnosis", "Less than", upper),
        rule("Tumour behaviour", "Equals", 3),
    ]


def definitions():
    female = rule("Sex", "Equals", "female")
    methods = rule("Diagnostic method", "Is one of", ["Cytology", "Histopathology"])
    scenarios = [
        ("young-malignant", "Malignant tumours · under 2 years",
         "Compare original tumour morphology by diagnostic method in dogs aged 0 to under 2 years.",
         age_malignancy(0, 2), ""),
        ("adult-malignant", "Malignant tumours · 2 to under 6 years",
         "Use ages 2 to under 6 as the adult reference band for recorded malignant tumours.",
         age_malignancy(2, 6), ""),
        ("mammary-combined", "Female mammary tumours · cytology or histopathology",
         "Describe the recorded behaviour distribution for female dogs with mammary topography code prefix C50.",
         [female, methods], "C50."),
        ("mammary-histopathology", "Female mammary tumours · histopathology",
         "Compare the histopathology subset with the combined mammary cohort using the same topography and sex criteria.",
         [female, rule("Diagnostic method", "Equals", "Histopathology")], "C50."),
    ]
    for key, name, description, rules, prefix in scenarios:
        yield f"sccr-reference-{key}", {
            "name": name, "description": description, "objective": description,
            "unit": UNITS[0], "anchor": ANCHORS[0],
            "include": {"join": "AND", "children": rules},
            "exclude": {"join": "AND", "children": []},
            "global_filters": {"search": "", "filters": {}, "diagnosis_years": None, "age_years": None,
                               "include_unknown_age": False, "site_code_prefix": prefix},
        }


def install_reference_cohorts(connection, path=None):
    source = dict(connection.execute("SELECT filename, imported_at FROM source").fetchone())
    installed = []
    for cohort_id, definition in definitions():
        matching, selected = load_cohort(connection, global_query(definition["global_filters"]), definition)
        counts = {"records": len(matching), "dogs": int(matching[DOG_KEY].nunique()), "observations": len(selected)}
        save_cohort({**definition, "source": source, "counts": counts}, path=path, initial_id=cohort_id)
        installed.append((definition["name"], counts))
    return installed


if __name__ == "__main__":
    with closing(connect()) as registry:
        for title, counts in install_reference_cohorts(registry):
            print(f"{title}: {counts['records']:,} records, {counts['dogs']:,} distinct dogs")
