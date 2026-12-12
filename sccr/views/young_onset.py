"""Age-band summaries of malignant SCCR tumour records."""

import json

import altair as alt
import pandas as pd
import streamlit as st

from sccr.data.morphology_families import FAMILY_BY_CODE, REGISTRY_SOURCE, SOURCE, VERSION
from sccr.data.registry import AGE, BEHAVIOR, DOG, MORPHOLOGY, MORPHOLOGY_CODE, cohort_where, identifier
from sccr.views.context import research_context, without_filters

YOUNG_VIEW = "Young-onset Tumour Profile"
BANDS = {
    "0 to <2 years": (0, 2),
    "2 to <6 years": (2, 6),
    "0 to <1 year": (0, 1),
    "0 to <3 years": (0, 3),
}
METHODS = {"All methods": None, "Histopathology only": "Histopathology", "Cytology only": "Cytology"}
IGNORED = ("Age group", BEHAVIOR, "Analysis")


def young_onset_data(connection, metadata):
    settings = {
        **metadata,
        "filters": {field: values for field, values in metadata["filters"].items() if field not in IGNORED},
        "age_years": None,
        "include_unknown_age": False,
    }
    where, parameters = cohort_where(
        settings["search"], settings["filters"], settings["diagnosis_years"],
        site_code_prefix=settings["site_code_prefix"],
    )
    age, dog, behavior, code, term = map(identifier, (AGE, DOG, BEHAVIOR, MORPHOLOGY_CODE, MORPHOLOGY))
    data = pd.read_sql_query(
        f"""SELECT {age} AS Age, {dog} AS Dog, {behavior} AS Behavior, "Analysis" AS Method,
        {code} AS Code, {term} AS Term, typeof({age}) AS AgeType FROM tumors {where}""",
        connection, params=parameters,
    )
    numeric_age = pd.to_numeric(data["Age"].where(data["AgeType"].isin(("integer", "real"))), errors="coerce")
    valid = numeric_age.ge(0) & numeric_age.lt(float("inf"))
    excluded = int((~valid).sum())
    data = data[valid].assign(Age=numeric_age[valid])
    malignant = data[data["Behavior"].eq(3)].copy()
    malignant["Family"] = malignant["Code"].map(FAMILY_BY_CODE).fillna("Unmapped")
    malignant = malignant.assign(
        Code=malignant["Code"].fillna("Missing code"),
        Term=malignant["Term"].fillna("Missing term"),
    )
    families = sorted(malignant.loc[malignant["Age"].lt(6), "Family"].unique())
    totals, details = [], []
    for band, (lower, upper) in BANDS.items():
        in_band = data[data["Age"].ge(lower) & data["Age"].lt(upper)]
        malignant_band = malignant[malignant["Age"].ge(lower) & malignant["Age"].lt(upper)]
        for label, method in METHODS.items():
            selected = in_band if method is None else in_band[in_band["Method"].eq(method)]
            cases = malignant_band if method is None else malignant_band[malignant_band["Method"].eq(method)]
            total = {
                "Age band": band, "Method": label, "Tumour records": len(selected),
                "Distinct dogs": int(selected["Dog"].nunique()),
                "Malignant records": len(cases), "Dogs with malignant records": int(cases["Dog"].nunique()),
            }
            totals.append(total)
            details.append({**total, "Level": "Summary"})
            family_counts = cases["Family"].value_counts()
            for family in families:
                details.append({
                    **total, "Level": "Family", "Family": family,
                    "n": int(family_counts.get(family, 0)),
                })
            for (family, original_code, original_term), count in cases.groupby(["Family", "Code", "Term"]).size().items():
                details.append({
                    **total, "Level": "Original term", "Family": family, "Code": original_code,
                    "Term": original_term, "n": int(count),
                })

    columns = [*totals[0], "Level", "Family", "Code", "Term", "n"]
    profile = pd.DataFrame(details, columns=columns)
    profile["N"] = profile["Malignant records"]
    profile["Share (%)"] = 100 * profile["n"] / profile["N"].where(profile["N"].ne(0))
    return totals, profile, {
        **settings, "age_bands_years": BANDS, "age_bounds": "Lower inclusive, upper exclusive",
        "excluded_invalid_age_records": excluded, "diagnostic_methods": METHODS,
        "malignant_behavior_code": 3, "mapping_version": VERSION,
        "mapping_source": SOURCE, "registry_source": REGISTRY_SOURCE,
        "ignored_sidebar_fields": [*IGNORED, AGE], "denominators": totals,
    }


def show_young_onset(connection, metadata):
    st.subheader(YOUNG_VIEW)
    st.caption(
        "The operational definition is 0 to <2 years. The reference band is 2 to <6 years. "
        "The <1 and <3 year sensitivity bands overlap the main analysis and must not be added together."
    )
    totals, profile, settings = young_onset_data(connection, metadata)
    left, right = st.columns(2)
    band = left.selectbox("Age band", list(BANDS))
    level = right.radio("View by", ("Family", "Original term"), horizontal=True)
    total = next(item for item in totals if item["Age band"] == band and item["Method"] == "All methods")
    research_context(
        without_filters(metadata, (*IGNORED, AGE)), total["Tumour records"], total["Distinct dogs"],
        population=band, source="Template-specific age band · all methods",
        notes=("Global age, registry age group, diagnostic method and tumour behaviour are overridden by this profile.",),
        criteria=(
            f"Family profile: /3 Malignant, with separate method denominators. Excluded for invalid age: {settings['excluded_invalid_age_records']:,}.",
        ),
    )
    st.dataframe(totals, hide_index=True, width="stretch")
    selected = profile[profile["Age band"].eq(band) & profile["Level"].eq(level)].copy()
    if selected.empty:
        st.info("No malignant tumour records for this view.")
    else:
        selected["n / N"] = [f"{int(n):,} / {N:,}" for n, N in zip(selected["n"], selected["N"])]
        selected["Share"] = selected["Share (%)"].map(lambda value: f"{value:.1f}%" if pd.notna(value) else "Not available")
        fields = ["Method", "Family", *(("Code", "Term") if level == "Original term" else ()), "n / N", "Share"]
        st.dataframe(selected[fields], hide_index=True, width="stretch")
        chart_data = selected.dropna(subset=["Share (%)"])
        if level == "Family" and not chart_data.empty:
            chart = alt.Chart(chart_data).mark_bar().encode(
                x=alt.X("Share (%):Q", title="Share of malignant tumour records (%)", scale=alt.Scale(domain=[0, 100])),
                y=alt.Y("Family:N", title=None, sort="-x"),
                yOffset="Method:N",
                color=alt.Color("Method:N", sort=list(METHODS)),
                tooltip=["Family:N", "Method:N", "n / N:N", "Share:N"],
            ).properties(height=alt.Step(48))
            st.altair_chart(chart, width="stretch")
    unavailable = [row["Method"] for row in totals if row["Age band"] == band and not row["Malignant records"]]
    if unavailable:
        st.caption("Not available for " + ", ".join(unavailable) + ". No malignant tumour records in those scenarios.")
    st.caption(
        "Each share divides family or term records by all malignant (/3) tumour records in the same band and method. "
        "Unmapped records are included. These shares describe the selected tumour records."
    )
    with st.expander(f"Review morphology mapping · {VERSION}"):
        st.markdown(f"[Vet-ICD-O-Canine-1 classification]({SOURCE})")
        st.caption("Project groupings use reviewed exact codes. Use Original term to inspect unmapped source codes and terms.")
        st.dataframe(
            [{"Code": code, "Family": family} for code, family in sorted(FAMILY_BY_CODE.items())],
            hide_index=True, width="stretch",
        )
    left, right = st.columns(2)
    left.download_button(
        "Download complete profile CSV", profile.to_csv(index=False, na_rep="Not available").encode("utf-8-sig"),
        "sccr-young-onset-profile.csv", "text/csv",
    )
    right.download_button(
        "Download analysis settings", json.dumps(settings, ensure_ascii=False, indent=2),
        "sccr-young-onset-settings.json", "application/json",
    )
