# SCCR Tumor Explorer

SCCR Tumor Explorer is a local research application for exploring the Swiss Canine Cancer Registry (2008–2020). It helps researchers and students compare recorded tumour characteristics, build reusable study cohorts, and export analyses with the settings needed to reproduce them.

The application uses Python, Streamlit and SQLite. Registry data are opened read-only. Saved cohorts and their revision history live in a separate local database. The analyses describe the registered observations. Population incidence and risk require population-at-risk data.

## Run on Windows

With Git and Python 3.10 or newer installed, clone the repository and open it in PowerShell:

```powershell
git clone https://github.com/Newbourne/sccr-tumor-explorer.git
cd sccr-tumor-explorer
```

Download `Dataset SCCR, 2008-2020.xlsx` from the [official SCCR deposit on Zenodo](https://zenodo.org/records/8282940) and place it in the project root. The workbook and SQLite files are distributed separately from the code.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe import_data.py
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the local URL printed by Streamlit, usually `http://127.0.0.1:8501`. If you already have a compatible `tumors.sqlite3` in the project root, you can skip the import command.

## Navigation

| Sidebar area | Where to start |
|---|---|
| **Home** | Start a new investigation, explore the registry, or continue saved work. |
| **Explore Data** | Registry Overview, Browse Records, Compare Variables and Dog Timeline. |
| **Research Studio** | New Investigation, Cohort Builder, Statistical Analysis and Research Templates. The template library also links to specialised registry views. |
| **My Research** | Saved Cohorts, Saved Analyses and Revision History. |
| **Help & Documentation** | Getting Started, Research Workflows, Statistical Glossary, Dataset Documentation and About & Citation. |

**Guided mode** is the default. Use **Advanced** in the sidebar to show classification overrides and detailed method settings. The **Research context** panel shows the actual population, filters, unit and counts. Global filters apply as you edit them. The basic Cohort Builder criteria apply when you select **Apply eligibility filters**. A saved cohort carries its own global filter snapshot. The young-onset and diagnostic comparisons apply their own eligibility rules, and Dog Timeline uses the complete history of the selected dog.

### First investigation

1. On **Home**, click **Start New Investigation**, or use **Load example investigation** under **Getting Started**.
2. Choose a research objective and enter a question. Select the registry, your global filters or saved cohorts. Review the counts and choose whether the analysis uses tumour records or individual dogs.
3. Choose variables. Review missingness, the recommended approach, reference categories and any blocked test assumptions.
4. Click **Run Investigation**. Review **Summary**, **Visualisations**, **Statistical tables** and **Methods and diagnostics**.
5. Use **Export and save**. Prepare Excel or the replay ZIP when needed. Saved configurations can be reopened in **My Research → Saved Analyses**. The app flags a different registry snapshot and requires a fresh run to produce current results.

## Tutorial — explore tumours recorded before age two

1. **Build a cohort.** Open **Cohort Builder**, choose the **Young-onset tumours** template and click **Use template**. Review the inclusion rule **Age at diagnosis → Less than → 2**. Set the unit to **Tumour record** and clear the sidebar filters to reproduce the reference counts.
2. **Review and save.** The complete Swiss snapshot returns **1,452 qualifying records from 1,411 dogs**. Check the preview and missingness summary, name the cohort and click **Save cohort** to reuse it.
3. **Cross-tabulate.** Open **Compare Variables** and select **Tumour morphology × Diagnostic method**. Choose **<1 year** and **1–<2 years** under **Limit to age bands**, then select **/3 Malignant** under the global **Tumour behaviour** filter. The result should contain **140 malignant records**, including **78 by histopathology** and **62 by cytology**. Use **Column %** to compare the share of each morphology within a diagnostic method.
4. **Analyse the saved cohort.** Return to **Cohort Builder**, open the saved cohort and click **Analyse This Cohort**. Under **Statistical Analysis**, choose **Describe the population**, select **Age at diagnosis** and **Diagnostic method** for Table 1, and click **Run analysis**. The study population uses the filters captured when the cohort was saved.
5. **Export and reproduce.** Under **Export and save**, click **Prepare Excel and reproducibility bundle**. Download **Summary Excel** for reporting and the **Reproducibility bundle** to keep the results, methods and settings together. Use **Help & Documentation → Research Workflows** for more examples.

## Feature guide

Use the sidebar and search box to define a cohort. Values selected within one filter are combined with OR. Different filters are combined with AND.

- **Registry Overview** shows cohort totals, yearly record counts, and the most recorded anatomical regions.
- **Breed comparison** compares grouped breeds by anatomical region, site and subsite, morphology, or behavior. The heatmap displays selected breeds and up to ten categories. Download the complete comparison and the settings used to produce it.
- **Diagnostic method comparison** compares cytology plus histopathology with histopathology alone. It uses cohort filters except analysis method and biological behavior. The malignant record proportion is /3 divided by (/0 + /3). The view shows the difference in percentage points and exports both scenarios as CSV. To reproduce the mammary tumor example, select **Female** under **Sex** and enter `C50.` under **Topography code prefix**.
- **Browse Records** lets you review individual rows and export the full cohort. **Source row** is the row number in the Excel worksheet.
- **Young-onset tumour profile** uses recorded numeric diagnosis age, with 0 to <2 years as the operational definition and 2 to <6 years as the adult reference. The 0 to <1 and 0 to <3 year sensitivity bands overlap the main band. The view ignores sidebar age, diagnostic method and behaviour selections, reports exclusions for invalid ages, and retains the other cohort filters. Each family or original term is divided by the total number of malignant (/3) records for the same age band and method, including unmapped records. The CSV includes totals, family counts and the original codes and terms. The JSON records the data source, filters, bands, denominators and mapping version.
- **Dog Timeline** lets you select a dog from a list showing record counts. Enter the first digits or the full registry identifier to narrow the list, or use **Open dog timeline** after selecting a row in **Browse Records**. It loads all records for that dog, including records outside the cohort. It sorts valid diagnosis days by date and then source row, reports elapsed days between dated records and lists missing or invalid dates separately. The CSV includes both dated and undated records. The timeline supports review of recorded diagnoses. Clinical interpretation requires independent review.
- **Cohort Builder** defines inclusion and exclusion rules with nested AND, OR and NOT groups. Its preview shows matched records, distinct dogs, distributions, missingness and the resulting analysis sample. Save, edit, duplicate, import, export or archive a cohort, compare saved cohorts, or open **Analyse This Cohort**. Revisions, including archived definitions, are stored in local `cohorts.sqlite3`. Back up that file to preserve the history.
- **Statistical Analysis** supports Table 1, contingency tests, group comparisons, correlation, and linear, binary logistic, multinomial logistic, Poisson and negative binomial regression. Use a current, saved or transferred cohort. Choose exposures, controls and categorical references. Review missingness, assumptions and subgroup size before running inference.
- **Help & Documentation** contains optional onboarding, five research workflows, a searchable glossary, dataset documentation and software citation information.

The analytical family map in `sccr/data/morphology_families.py` is versioned and uses an explicit list of exact codes. The groupings draw on the morphology classification in [Vet-ICD-O-Canine-1](https://doi.org/10.3390/cancers14061529) and the recorded morphology categories in the [SCCR dataset](https://doi.org/10.5281/zenodo.8282940). Codes without a reviewed assignment remain **Unmapped**, including ambiguous NOS entries and unverified suffixes. The original values are available in the term view and export.

## Project structure

| Path | Responsibility |
|---|---|
| `app.py` | Streamlit entry point, global filters and navigation. |
| `sccr/data/` | Registry connection and import, cohort definitions and storage, morphology mapping. |
| `sccr/analysis/` | Statistical methods, analysis orchestration, charts and reproducible exports. |
| `sccr/views/` | Streamlit research pages, cohort editor and user guide. |
| `tests/` | Automated tests and reference dataset checks. |
| `import_data.py`, `explore_workbook.py` | Command-line workbook import and exploratory summary. |
| `.streamlit/` | Local Streamlit settings and theme. |

The SQLite files stay in the project root and are ignored by Git along with the source workbook. `tumors.sqlite3` is the read-only registry. `cohorts.sqlite3` stores cohort definitions and history. `investigations.sqlite3` stores analysis configurations, names, notes and the dataset fingerprint. These databases are local and do not provide multi-user isolation.

### Interpreting the counts

**Compare variables** crosses two variables using the global cohort filters and optional, upper-exclusive age bands. For the malignant under-two cohort, select behaviour 3 in the sidebar and select both bands below age two on the page. Row and column percentages use record totals from the full filtered cohort. The table and heatmap display up to 15 categories per axis. The long CSV includes all category combinations, their denominators and distinct dog counts, and the JSON includes the source and analysis settings. Dog totals count unique IDs independently at the cell, row, column and cohort levels. The tumour-family option uses the project's versioned mapping.

A tumor record is one populated workbook row. Distinct dogs are counted using the registry dog identifier, excluding missing IDs. Breed shares use the filtered breed totals as denominators. A dog can be counted in more than one tumor category, so dog shares may sum to more than 100%. Here, location refers to anatomy. The workbook supports descriptive cohort comparisons. Population incidence and breed risk require a population-at-risk denominator.

### Scientific analysis and reproducibility

- Cohort comparisons use the global filters stored with each definition. Exclusion rules apply after inclusion. **NOT** negates the conjunction of its children. Except for explicit missingness checks, a missing value fails a leaf condition. A negated group may therefore include missing values. Between includes both endpoints.
- Dog-level cohorts use one qualifying dated index record per dog with a valid identifier. Choose first, last, or first malignant qualifying diagnosis. Ties resolve by source row. Registry record count uses the whole snapshot. Qualifying count and selected-morphology presence use records meeting cohort criteria.
- Table 1 uses variable-specific valid denominators and reports missingness. Inference uses complete cases without imputation. Independent bivariate and matrix tests stop when a dog repeats or identity is unavailable. Regression clusters standard errors by dog when records repeat and requires at least 20 identified clusters. A source row shared by multiple study cohorts blocks inference. These checks do not verify clinical independence, selection or causal assumptions.
- Bonferroni, Holm and Benjamini–Hochberg adjust the contrasts within an omnibus post-hoc family or pairwise matrix family. Use model coefficients, effect sizes and intervals alongside p-values. Count models have no exposure offset. They estimate ratios of expected registered counts under the chosen design.
- Download the CSV or Excel workbook, JSON settings, method summary and optional images. The ZIP includes results, settings, supporting Python modules, recorded package versions and a replay script. Extract it, install its `requirements.txt`, then run `python reproduce.py C:\path\to\tumors.sqlite3`. The script checks the SQLite SHA-256 before execution. Registry data are outside the ZIP.
- Reuse terms for the dataset should be verified with the [Zenodo deposit](https://zenodo.org/records/8282940) or its authors. Cite Guscetti and Dhein (2023), DOI 10.5281/zenodo.8282940, and [Dhein et al. (2024)](https://doi.org/10.1371/journal.pone.0302231). The population-at-risk source used by the article is separate from the loaded workbook. This release reproduces registry counts but does not attempt to reproduce population rates or the paper's reassigned benign/malignant totals.

### Automated tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

The real-data reference test uses the local SCCR v1 SQLite snapshot and is skipped when the snapshot is absent. Other tests use in-memory SQLite and seeded data.

## Refresh the data

Run the importer again when the workbook changes. To import a different copy with the same sheet and headers, pass its path:

```powershell
.\.venv\Scripts\python.exe import_data.py "C:\path\to\updated.xlsx"
```

The importer builds a fresh SQLite snapshot and replaces `tumors.sqlite3` after a successful import. If Windows reports that the database is in use, stop Streamlit with Ctrl+C and retry. The app binds to localhost.
