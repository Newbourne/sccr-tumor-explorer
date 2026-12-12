# SCCR Tumor Explorer

A local, read-only browser app for searching the workbook's `Tumor data` sheet.

## Run on Windows

From this folder in PowerShell, with Python 3.10 or newer installed:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe import_data.py
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the local URL printed by Streamlit. Use the sidebar and search box to define a cohort. Values selected within one filter are combined with OR. Different filters are combined with AND.

- **Visão geral** shows cohort totals, yearly record counts, and the most recorded anatomical regions.
- **Comparação por raça** compares grouped breeds by anatomical region, site and subsite, morphology, or behavior. The heatmap displays selected breeds and up to ten categories. Download the complete comparison and the settings used to produce it.
- **Comparação por método diagnóstico** compares cytology plus histopathology with histopathology alone. It uses cohort filters except analysis method and biological behavior. The malignant record proportion is /3 divided by (/0 + /3). The view shows the difference in percentage points and exports both scenarios as CSV. To reproduce the mammary tumor example, select **Fêmea** under **Sexo** and enter `C50.` under **Prefixo do código topográfico**.
- **Registros** lets you review individual rows and export the full cohort. **Linha na planilha** is the row number in the Excel worksheet.
- **Young-onset tumour profile** uses recorded numeric diagnosis age, with 0 to <2 years as the operational definition and 2 to <6 years as the adult reference. The 0 to <1 and 0 to <3 year sensitivity bands overlap the main band. The view ignores sidebar age, diagnostic method and behaviour selections, reports exclusions for invalid ages, and retains the other cohort filters. Each family or original term is divided by the total number of malignant (/3) records for the same age band and method, including unmapped records. The CSV includes totals, family counts and the original codes and terms. The JSON records the data source, filters, bands, denominators and mapping version.
- **Dog timeline** lets you select a dog from a list showing record counts. Enter the first digits or the full registry identifier to narrow the list, or use **Open dog timeline** after selecting a row in **Registros**. It loads all records for that dog, including records outside the cohort. It sorts valid diagnosis days by date and then source row, reports elapsed days between dated records and lists missing or invalid dates separately. The CSV includes both dated and undated records. The timeline supports review of recorded diagnoses. Clinical interpretation requires independent review.

The analytical family map in `morphology_families.py` is versioned and uses an explicit list of exact codes. The groupings draw on the morphology classification in [Vet-ICD-O-Canine-1](https://doi.org/10.3390/cancers14061529) and the recorded morphology categories in the [SCCR dataset](https://doi.org/10.5281/zenodo.8282940). Codes without a reviewed assignment remain **Unmapped**, including ambiguous NOS entries and unverified suffixes. The original values are available in the term view and export.

### Interpreting the counts

**Compare variables** crosses two variables using the global cohort filters and optional, upper-exclusive age bands. For the malignant under-two cohort, select behaviour 3 in the sidebar and select both bands below age two on the page. Row and column percentages use record totals from the full filtered cohort. The table and heatmap display up to 15 categories per axis. The long CSV includes all category combinations, their denominators and distinct dog counts, and the JSON includes the source and analysis settings. Dog totals count unique IDs independently at the cell, row, column and cohort levels. The tumour-family option uses the project's versioned mapping.

A tumor record is one populated workbook row. Distinct dogs are counted using the registry dog identifier, excluding missing IDs. Breed shares use the filtered breed totals as denominators. A dog can be counted in more than one tumor category, so dog shares may sum to more than 100%. Here, location refers to anatomy. The workbook supports descriptive cohort comparisons. Population incidence and breed risk require a population-at-risk denominator.

## Refresh the data

Run the importer again when the workbook changes. To import a different copy with the same sheet and headers, pass its path:

```powershell
.\.venv\Scripts\python.exe import_data.py "C:\path\to\updated.xlsx"
```

The importer builds a fresh SQLite snapshot and replaces `tumors.sqlite3` after a successful import. If Windows reports that the database is in use, stop Streamlit with Ctrl+C and retry. The app binds to localhost.
