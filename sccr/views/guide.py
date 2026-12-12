"""In-app onboarding, research workflows, glossary and dataset reference."""

import streamlit as st

from sccr.data.cohorts import FIELDS
from sccr.analysis.exports import SOFTWARE_VERSION
from sccr.analysis.methods import LIMITATION
from sccr.views.statistics import METHOD_HELP
from sccr.data.registry import DOG, identifier
from sccr.views.navigation import HELP_SECTIONS, RECORDS, navigate, nav_button
from sccr.views.templates import preset_button

GUIDE_VIEW = "Help & User Guide"
DATASET = "https://zenodo.org/records/8282940"
PAPER = "https://doi.org/10.1371/journal.pone.0302231"
REPOSITORY = "https://github.com/Newbourne/sccr-tumor-explorer"

WALKTHROUGH = (
    ("Find your way around", "The sidebar groups pages into Explore Data, Research Studio, My Research and Help & Documentation."),
    ("Define the eligible population", "Use the sidebar and search box to narrow the registry. Check how many records and distinct dogs remain."),
    ("Inspect the records", "Open Browse Records to review source rows or use Compare Variables to examine cross-tabulated counts and denominators."),
    ("Build a study cohort", "Add inclusion and exclusion rules in Cohort Builder. Use groups for AND, OR and NOT. Review the index rule before selecting the dog unit."),
    ("Choose an analysis", "Open Statistical Analysis or use Analyse This Cohort. Inspect missingness and duplicates. Start with Table 1 before choosing an inferential method."),
    ("Review charts and assumptions", "Check axis units, support in each category, model diagnostics and uncertainty. Visual patterns describe the registered observations."),
    ("Export and reproduce", "Download the workbook for reporting and the reproducibility bundle for methods, settings and replay. Keep the matching SQLite snapshot available."),
    ("Get research help", "Use Research Workflows for worked configurations, Statistical Glossary for definitions and Dataset & Citation for source information."),
)

GLOSSARY = {
    "Cohort": "The observations or animals included by a defined set of eligibility rules.",
    "Confounding": "Distortion of an association because another factor is related to the exposure and outcome.",
    "Selection bias": "Systematic distortion caused by which animals or samples enter the registry or analysis.",
    "Information bias": "Systematic error in how exposures, outcomes or other variables are measured or recorded.",
    "Missing data": "An unavailable value. Missing values may reflect documentation or sampling processes.",
    "P-value": "Under the null model and its assumptions, the probability of a test statistic at least as extreme as the observed one.",
    "Confidence interval": "An interval from a method designed to cover the true quantity at a specified rate across repeated studies.",
    "Effect size": "A numerical description of the magnitude and sometimes direction of a comparison.",
    "Statistical significance": "Evidence judged against a pre-specified threshold under a statistical test.",
    "Clinical significance": "The practical relevance of an effect to patients or a clinical decision.",
    "Odds ratio": "The ratio of odds between groups. Odds are probability divided by one minus probability.",
    "Relative risk": "The ratio of event probabilities in defined groups followed over a relevant period.",
    "Prevalence": "The proportion of a defined population with a condition at a stated time or during a stated period.",
    "Incidence": "New events in a population at risk during a defined period, expressed as a risk or a rate per unit of time.",
    "Proportional morbidity": "The share of selected registered diagnoses belonging to a category. Its denominator is all eligible diagnoses.",
    "Regression": "A model relating an outcome to predictors, optionally conditional on control variables.",
    "Correlation": "A measure of association, such as linear association (Pearson) or rank-based monotonic association (Spearman).",
    "Multiple comparisons": "Several tests performed as a family. Adjustment can control an agreed error criterion across the family.",
    "False discovery rate": "Expected proportion of false discoveries among rejected hypotheses, under the method’s assumptions.",
    "Statistical power": "Probability that a test rejects the null when a specified alternative effect really exists.",
    "Independent observations": "Observations whose errors or outcomes do not depend on one another under the study model.",
    "Primary tumour": "A neoplasm at its original site. Classification requires pathology and clinical context.",
    "Tumour recurrence": "Reappearance of a tumour after treatment or remission, established with clinical follow-up.",
    "Metastasis": "Spread from a primary tumour to another site, established through appropriate evidence.",
}

WORKFLOWS = {
    "Young-onset canine tumours": (
        "Use the young-onset template and enter an age threshold justified for your question. Save a second cohort with an explicitly non-overlapping adult interval. Compare age validity and tumour distributions.",
        "Use Compare variables or Table 1 for tumour behaviour. A reference check on the unmodified snapshot is 140 malignant records under age 2, split into 78 histopathology and 62 cytology records.",
        "For inference choose a defensible study unit. Review age overlap, diagnostic method and breed composition. Consider adjusted logistic regression for behaviour among eligible benign and malignant records.",
        "Export the comparison, model tables and settings. The result describes registered tumours and the chosen operational age threshold.",
    ),
    "Breed-specific tumour profiles": (
        "Create one cohort per grouped breed. Record how mixed breeds and missing breed labels are handled.",
        "Compare distributions and cohort overlap. Inspect the dogs per cell. For two tumour categories in a 2 × 2 table, use Fisher exact where appropriate or report a conditional odds ratio with its interval.",
        "Review age, sex and diagnostic method as possible confounders. Use adjusted regression only when categories have adequate support.",
        "Report the odds or proportions among registered records. Population breed risk needs breed-specific denominators.",
    ),
    "Temporal trends": (
        "Create diagnosis-year cohorts using non-overlapping periods, and save the filters and date validity criteria.",
        "Plot diagnosis-year observations and compare tumour distributions. Examine diagnostic method alongside the outcome.",
        "Consider changes in registry coverage, submission practices and cohort composition before drawing conclusions.",
        "Export counts and denominators. Changes in registered records do not directly measure a change in population incidence.",
    ),
    "Multiple tumours per dog": (
        "Set Registry records per dog to At least 2. This count uses the full loaded registry. Qualifying records per dog counts only records that pass the cohort conditions.",
        "Inspect Dog timeline for repeated terms, same-day records and different locations. The app reports chronology and the source rows.",
        "For a dog-level analysis choose and justify an index diagnosis. For record-level regression use dog-clustered uncertainty when available.",
        "Records can represent repeat sampling or follow-up. Assess primary tumours, recurrence and metastasis using clinical evidence.",
    ),
    "Complete statistical investigation": (
        "Write the question, specify the outcome and comparison, and decide whether the analysis is exploratory or confirmatory.",
        "Define and save the cohort. Establish the observation unit and assess missingness, selection, overlap and independent information.",
        "Generate Table 1 and plots. Predefine the hypothesis, relevant effect size, confidence level, adjustment variables and comparison family.",
        "Run an appropriate test or model. Report the analysis sample, effect estimates, confidence intervals, p-values, diagnostic checks and study limitations.",
        "Export the reproducibility bundle. Extract it, install the recorded dependencies and run reproduce.py with the matching SQLite snapshot.",
    ),
}


def start_tutorial():
    st.session_state["guide_step"] = 0
    st.session_state["tutorial_dismissed"] = True
    navigate("Getting Started")


def tutorial_controls():
    with st.sidebar:
        if not st.session_state.get("tutorial_dismissed"):
            st.button("Start guided walkthrough", on_click=start_tutorial)


def onboarding():
    if "guide_step" not in st.session_state:
        st.button("Start or restart tutorial", on_click=start_tutorial)
        return
    step = st.session_state["guide_step"]
    st.progress((step + 1) / len(WALKTHROUGH), text=f"Step {step + 1} of {len(WALKTHROUGH)}")
    title, explanation = WALKTHROUGH[step]
    st.markdown(f"#### {title}")
    st.write(explanation)
    destinations = ("Registry Overview", "Registry Overview", RECORDS, "Cohort Builder",
                    "Statistical Analysis", "Statistical Analysis", "Saved Analyses", "Research Workflows")
    nav_button(f"Open {destinations[step]}", destinations[step])
    a, b, c = st.columns(3)
    a.button("Previous step", disabled=step == 0, on_click=lambda: st.session_state.update(guide_step=step - 1))
    if step < len(WALKTHROUGH) - 1:
        b.button("Next step", on_click=lambda: st.session_state.update(guide_step=step + 1))
    else:
        b.button("Complete tutorial", on_click=lambda: st.session_state.pop("guide_step", None))
    c.button("Skip tutorial", on_click=lambda: st.session_state.pop("guide_step", None))
    st.button("Restart tutorial", on_click=start_tutorial)


def dataset_documentation(connection, metadata):
    st.markdown(f"""
**Swiss Canine Cancer Registry data (2008–2020), v1.** Guscetti F and Dhein ES (2023), Zenodo. [Dataset and citation]({DATASET}).

**Original study.** Dhein ES et al. (2024). *Incidence rates of the most common canine tumors based on data from the Swiss Canine Cancer Registry (2008 to 2020).* PLOS ONE 19(4), e0302231. [Article]({PAPER}).

One row is a registered tumour record from pathology or cytology. The registry snapshot spans four Swiss laboratories. The public workbook contains tumour observations. The original incidence study also used separate dog-population data from Amicus.

Cite the dataset and the article when using the figures. The article identifies a Creative Commons Attribution licence for the article. Consult the Zenodo record or the depositors for applicable dataset reuse terms before redistribution.
""")
    st.caption(f"Imported snapshot: {metadata['source']['filename']} · {metadata['source']['imported_at']} UTC")
    fields = [row[1] for row in connection.execute("PRAGMA table_info(tumors)") if row[1] != "id"]
    meanings = {raw: label for label, (raw, _) in FIELDS.items() if raw}
    notes = {"DYAR": "Original registry field. Its values do not supply the reference population used in the article.",
             DOG: "Registry animal identifier used to link observations belonging to the same dog.",
             "Age (years)": "Age at diagnosis as recorded, in years. Negative and non-numeric ages are invalid for analysis.",
             "Tumor biological behavior": "Registry behaviour code: /0 benign, /1 uncertain, /2 in situ, /3 malignant."}
    counts = ", ".join(f"COUNT(*) - COUNT(NULLIF(trim(CAST({identifier(field)} AS TEXT)), ''))" for field in fields)
    missing = connection.execute(f"SELECT {counts} FROM tumors").fetchone()
    st.dataframe([{"Source field": field, "Description": notes.get(field, meanings.get(field, field)), "Blank or missing": n}
                  for field, n in zip(fields, missing)], hide_index=True, width="stretch")
    field = st.selectbox("Inspect recorded categories", fields)
    value = identifier(field)
    rows = connection.execute(f"""SELECT CAST({value} AS TEXT) AS category, COUNT(*) AS records
        FROM tumors GROUP BY category ORDER BY records DESC, category LIMIT 100""").fetchall()
    st.caption("Up to 100 of the most frequent source values. Derived variables appear in Statistical Analysis with their classification.")
    st.dataframe([dict(row) for row in rows], hide_index=True, width="stretch")
    st.markdown("**Derived fields.** Malignancy compares /3 against /0. Young-onset uses a selectable age threshold. Diagnosis year comes from the recorded date. Registry records per dog counts the full snapshot. Qualifying records per dog uses the filtered cohort.")
    st.caption("No animal residence or geographic-region field is available in the current registry snapshot.")


def show_user_guide(connection, metadata, section):
    st.subheader(section)
    if section == HELP_SECTIONS[0]:
        st.markdown("#### First Investigation")
        st.write("Load a description of recorded age, sex and malignancy. The wizard lets you review the actual population, "
                 "choose variables, run Table 1 and export the result. Use Next step to advance and Previous step to change it.")
        preset_button("Load example investigation", "Descriptive population analysis", primary=True)
        onboarding()
        for i, (title, body) in enumerate(WALKTHROUGH, 1):
            with st.expander(f"{i}. {title}"):
                st.write(body)
        with st.expander("Statistical methods and assumptions"):
            for name, description in METHOD_HELP.items():
                st.markdown(f"**{name}**")
                st.write(description)
            st.caption(LIMITATION)
    elif section == HELP_SECTIONS[1]:
        workflow = st.selectbox("Choose a workflow", WORKFLOWS)
        for i, instruction in enumerate(WORKFLOWS[workflow], 1):
            st.markdown(f"{i}. {instruction}")
        examples = ("Young-onset canine tumours", "Breed-specific tumour distributions", "Temporal trends",
                    "Multiple recorded tumours per dog", "Descriptive population analysis")
        preset_button("Open this workflow as an editable investigation", examples[list(WORKFLOWS).index(workflow)])
    elif section == HELP_SECTIONS[2]:
        query = st.text_input("Search glossary", placeholder="Example: confounding").strip().casefold()
        for word, description in GLOSSARY.items():
            if query in f"{word} {description}".casefold():
                st.markdown(f"**{word}**")
                st.write(description)
    elif section == HELP_SECTIONS[3]:
        dataset_documentation(connection, metadata)
    else:
        st.markdown(f"""
**SCCR Tumor Explorer v{SOFTWARE_VERSION}**

Developed by **Mateus Nascimento Villela**.

The application supports reproducible exploration of veterinary oncology records, cohort definitions and statistical methods. It runs locally on Python and Streamlit. SQLite stores the original snapshot and a separate history of cohort definitions. pandas, SciPy, statsmodels and Altair handle tabulation, modelling and visualisation.

Suggested software citation: Villela MN. *SCCR Tumor Explorer*, version {SOFTWARE_VERSION}. GitHub. Cite the [source dataset]({DATASET}) and [original study]({PAPER}) separately.

Report reproducible bugs, feedback or collaboration proposals in [GitHub Issues]({REPOSITORY}/issues). Include the app version and example settings, with any record identifiers removed from public reports.
""")
