"""Descriptive cohort summaries and comparisons for the SCCR explorer."""

import csv
from io import StringIO
import json

import altair as alt
import pandas as pd
import streamlit as st

from sccr.data.registry import AGE, ANATOMY, BEHAVIOR, BREED, DIAGNOSIS, DOG, MORPH_CATEGORY, MORPHOLOGY, SITE, cohort_where, identifier

DIMENSIONS = {
    "Região anatômica": ANATOMY,
    "Local e sublocal do tumor": SITE,
    "Categoria morfológica": MORPH_CATEGORY,
    "Termo morfológico": MORPHOLOGY,
    "Comportamento biológico": BEHAVIOR,
}
DOG_COUNT = f"COUNT(DISTINCT {identifier(DOG)})"
YEAR = f"substr({identifier(DIAGNOSIS)}, 1, 4)"
DIAGNOSTIC_VIEW = "Comparação por método diagnóstico"
DIAGNOSTIC_SCENARIOS = (
    ("Citologia + histopatologia", ("Cytology", "Histopathology")),
    ("Apenas histopatologia", ("Histopathology",)),
)
BEHAVIOR_LABELS = ("/0 Benigno", "/1 Incerto", "/2 In situ ou não invasivo", "/3 Maligno")
TABLE_LABELS = {
    "Breed": "Raça", "Region": "Região", "Records": "Registros", "Dogs": "Cães distintos",
    "Breed records": "Registros da raça", "Breed dogs": "Cães distintos da raça",
    "Record share (%)": "Proporção de registros (%)", "Dog share (%)": "Proporção de cães (%)",
}


def diagnostic_comparison(connection, metadata):
    filters = {
        field: values for field, values in metadata["filters"].items()
        if field not in ("Analysis", BEHAVIOR)
    }
    behavior = identifier(BEHAVIOR)
    counts = ", ".join(f"COUNT(*) FILTER (WHERE {behavior} = {code})" for code in range(4))
    results = []
    for scenario, methods in DIAGNOSTIC_SCENARIOS:
        where, parameters = cohort_where(
            metadata["search"], {**filters, "Analysis": methods},
            metadata["diagnosis_years"], metadata["age_years"],
            metadata["include_unknown_age"], metadata["site_code_prefix"],
        )
        records, dogs, benign, uncertain, in_situ, malignant = connection.execute(
            f"SELECT COUNT(*), {DOG_COUNT}, {counts} FROM tumors {where}", parameters,
        ).fetchone()
        denominator = benign + malignant
        results.append({
            "Scenario": scenario, "Records": records, "Distinct dogs": dogs,
            **dict(zip(BEHAVIOR_LABELS, (benign, uncertain, in_situ, malignant))),
            "Malignant numerator": malignant, "Benign + malignant denominator": denominator,
            "Excluded /1 and /2": uncertain + in_situ,
            "Malignant proportion (%)": 100 * malignant / denominator if denominator else None,
        })
    return results, filters


def show_diagnostic_comparison(connection, metadata, field_labels, display_value):
    st.subheader(DIAGNOSTIC_VIEW)
    results, filters = diagnostic_comparison(connection, metadata)
    st.caption(
        "Esta comparação aplica a busca e os filtros da coorte, com exceção de Método diagnóstico e Comportamento biológico. "
        "Cada cenário define os métodos diagnósticos e inclui todos os comportamentos tumorais."
    )
    with st.expander("Filtros aplicados à coorte", expanded=True):
        applied = {
            field_labels.get(field, field): ", ".join(map(display_value, values))
            for field, values in filters.items()
        }
        if metadata["search"].strip():
            applied["Busca"] = metadata["search"]
        if metadata["site_code_prefix"]:
            applied["Prefixo do código topográfico"] = metadata["site_code_prefix"]
        if years := metadata["diagnosis_years"]:
            applied["Anos do diagnóstico"] = f"{years[0]}–{years[1]}"
        if ages := metadata["age_years"]:
            unknown = "incluída" if metadata["include_unknown_age"] else "excluída"
            applied["Idade em anos"] = f"{ages[0]:g}–{ages[1]:g} (idade desconhecida {unknown})"
        if applied:
            st.dataframe(
                [{"Filtro": field, "Valores aplicados": value} for field, value in applied.items()],
                hide_index=True, width="stretch",
            )
        else:
            st.write("Nenhuma busca ou filtro da barra lateral aplicado.")

    for column, result in zip(st.columns(2), results):
        with column.container(border=True):
            st.markdown(f"#### {result['Scenario']}")
            percent = result["Malignant proportion (%)"]
            percent_text = f"{percent:.2f}%".replace(".", ",") if percent is not None else "Indisponível"
            st.metric("Proporção de registros malignos", percent_text)
            numerator = result["Malignant numerator"]
            denominator = result["Benign + malignant denominator"]
            excluded = result["Excluded /1 and /2"]
            st.caption(f"{numerator:,} malignos / {denominator:,} registros benignos ou malignos. "
                       f"{excluded:,} registros /1 ou /2 excluídos.")
            st.write(f"**{result['Records']:,}** registros · **{result['Distinct dogs']:,}** cães distintos")
            st.dataframe(
                [{"Comportamento": label, "Registros": result[label]} for label in BEHAVIOR_LABELS],
                hide_index=True, width="stretch",
            )

    combined, histopathology = (result["Malignant proportion (%)"] for result in results)
    difference = histopathology - combined if combined is not None and histopathology is not None else None
    st.metric(
        "Apenas histopatologia menos citologia + histopatologia",
        f"{difference:+.2f} pontos percentuais".replace(".", ",") if difference is not None else "Indisponível",
    )
    st.caption("Essas proporções descrevem os registros da coorte selecionada. Um cão pode contribuir com mais de um registro.")
    st.download_button(
        "Baixar comparação diagnóstica em CSV",
        pd.DataFrame(results).to_csv(index=False, na_rep="Indisponível").encode("utf-8-sig"),
        "sccr-diagnostic-method-comparison.csv", "text/csv",
    )


def cohort_summary(connection, cohort):
    where, parameters = cohort
    age = identifier(AGE)
    return connection.execute(
        f"""SELECT COUNT(*) AS records, {DOG_COUNT} AS dogs,
        COUNT(DISTINCT {identifier(BREED)}) AS breeds,
        COUNT(*) - COUNT({identifier(DOG)}) AS missing_ids,
        COUNT(*) - COUNT(CASE WHEN typeof({age}) IN ('integer', 'real') THEN 1 END) AS missing_ages
        FROM tumors {where}""",
        parameters,
    ).fetchone()


def breed_breakdown(connection, cohort, dimension):
    where, parameters = cohort
    breed = identifier(BREED)
    group = identifier(DIMENSIONS[dimension])
    return pd.read_sql_query(
        f"""WITH cohort AS (
            SELECT {breed} AS breed, {group} AS category, {identifier(DOG)} AS dog
            FROM tumors {where}
        ), totals AS (
            SELECT breed, COUNT(*) AS breed_records, COUNT(DISTINCT dog) AS breed_dogs
            FROM cohort GROUP BY breed
        ), breakdown AS (
            SELECT breed, category, COUNT(*) AS records, COUNT(DISTINCT dog) AS dogs
            FROM cohort GROUP BY breed, category
        )
        SELECT breakdown.breed AS Breed, breakdown.category AS Category,
               records AS Records, dogs AS Dogs,
               breed_records AS "Breed records", breed_dogs AS "Breed dogs",
               100.0 * records / breed_records AS "Record share (%)",
               100.0 * dogs / NULLIF(breed_dogs, 0) AS "Dog share (%)"
        FROM breakdown JOIN totals ON breakdown.breed IS totals.breed
        ORDER BY breed_records DESC, Breed COLLATE NOCASE, records DESC, Category COLLATE NOCASE""",
        connection, params=parameters,
    )


def csv_download(connection, cohort):
    where, parameters = cohort
    cursor = connection.execute(f'SELECT * FROM tumors {where} ORDER BY id', parameters)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["Source row", *(column[0] for column in cursor.description[1:])])
    writer.writerows(cursor)
    return output.getvalue().encode("utf-8-sig")


def show_overview(connection, cohort, summary):
    where, parameters = cohort
    yearly = pd.read_sql_query(
        f"""SELECT {YEAR} AS Year, COUNT(*) AS Records, {DOG_COUNT} AS Dogs
        FROM tumors {where} GROUP BY Year ORDER BY Year""",
        connection, params=parameters,
    )
    region = identifier(ANATOMY)
    sites = pd.read_sql_query(
        f"""SELECT {region} AS Region, COUNT(*) AS Records, {DOG_COUNT} AS Dogs
        FROM tumors {where} GROUP BY Region ORDER BY Records DESC, Region LIMIT 10""",
        connection, params=parameters,
    )
    st.subheader("Visão geral da coorte")
    st.caption(
        f"{summary['missing_ages']:,} registros estão sem idade numérica e "
        f"{summary['missing_ids']:,} registros estão sem identificador do cão."
    )
    left, right = st.columns(2)
    with left:
        st.markdown("#### Registros por ano do diagnóstico")
        dated = yearly[yearly["Year"].notna()].copy()
        if dated.empty:
            st.info("Esta coorte não tem anos de diagnóstico registrados.")
        else:
            years = dated["Year"].astype(int)
            dated = dated.set_index(years).reindex(range(years.min(), years.max() + 1), fill_value=0)
            st.bar_chart(dated["Records"].rename("Registros").rename_axis("Ano do diagnóstico"), color="#58D6B9")
    with right:
        st.markdown("#### Regiões anatômicas mais registradas")
        st.dataframe(sites.rename(columns=TABLE_LABELS), hide_index=True, width="stretch")


def show_comparison(connection, cohort, metadata):
    st.subheader("Compare os achados tumorais por raça")
    left, right = st.columns(2)
    dimension = left.selectbox("Comparar raças por", list(DIMENSIONS))
    measure = right.selectbox(
        "Medida do mapa de calor", ["Records", "Dogs", "Record share (%)", "Dog share (%)"],
        format_func=TABLE_LABELS.__getitem__,
    )
    data = breed_breakdown(connection, cohort, dimension)
    breeds = data["Breed"].dropna().drop_duplicates().tolist()
    default = breeds[:8]
    shown = st.multiselect("Raças exibidas no mapa de calor", breeds, default=default, max_selections=12)
    chart_data = data[data["Breed"].isin(shown) & data["Category"].notna()]
    if chart_data.empty:
        st.info("Selecione raças com categorias registradas para preencher o mapa de calor.")
    else:
        weight = "Dogs" if measure in ("Dogs", "Dog share (%)") else "Records"
        categories = chart_data.groupby("Category")[weight].sum().nlargest(10).index.tolist()
        grid = pd.MultiIndex.from_product([shown, categories], names=["Breed", "Category"]).to_frame(index=False)
        denominators = data[["Breed", "Breed records", "Breed dogs"]].drop_duplicates("Breed")
        grid = grid.merge(denominators, on="Breed").merge(
            chart_data[["Breed", "Category", "Records", "Dogs"]],
            on=["Breed", "Category"], how="left",
        )
        grid[["Records", "Dogs"]] = grid[["Records", "Dogs"]].fillna(0).astype(int)
        grid["Record share (%)"] = 100 * grid["Records"] / grid["Breed records"]
        grid["Dog share (%)"] = 100 * grid["Dogs"] / grid["Breed dogs"].where(grid["Breed dogs"] > 0)
        scale = alt.Scale(
            range=["#24383D", "#237D73", "#63E0C4"],
            domain=[0, 100] if measure.endswith("(%)") else alt.Undefined,
            zero=True,
        )
        chart = alt.Chart(grid).mark_rect(stroke="#111A1E", strokeWidth=1).encode(
            x=alt.X("Breed:N", sort=shown, title=None, axis=alt.Axis(labelAngle=-32, labelLimit=145)),
            y=alt.Y("Category:N", sort=categories, title=None, axis=alt.Axis(labelLimit=210)),
            color=alt.Color(field=measure, type="quantitative", title=TABLE_LABELS[measure], scale=scale),
            tooltip=[
                alt.Tooltip("Breed:N", title="Raça"), alt.Tooltip("Category:N", title=dimension),
                alt.Tooltip("Records:Q", title="Registros"), alt.Tooltip("Dogs:Q", title="Cães distintos"),
                alt.Tooltip(field="Record share (%)", type="quantitative", format=".1f", title=TABLE_LABELS["Record share (%)"]),
                alt.Tooltip(field="Dog share (%)", type="quantitative", format=".1f", title=TABLE_LABELS["Dog share (%)"]),
            ],
        ).properties(height=alt.Step(28))
        st.altair_chart(chart, width="stretch")
        st.caption("O mapa de calor apresenta até 10 categorias, ordenadas pelo volume entre as raças exibidas. A tabela e o CSV abrangem toda a coorte filtrada.")

    st.caption(
        "Os percentuais usam o total de registros ou de cães distintos de cada raça na coorte selecionada. "
        "Um cão pode aparecer em várias categorias, por isso os percentuais de cães podem somar mais de 100%."
    )
    display = data.rename(columns={"Category": dimension})
    st.dataframe(
        display.rename(columns=TABLE_LABELS), hide_index=True, width="stretch", height=350,
        column_config={TABLE_LABELS[name]: st.column_config.NumberColumn(format="%.1f%%") for name in ("Record share (%)", "Dog share (%)")},
    )
    left, right = st.columns(2)
    left.download_button("Baixar comparação em CSV", display.to_csv(index=False).encode("utf-8-sig"), "sccr-breed-comparison.csv", "text/csv")
    right.download_button(
        "Baixar configurações da análise",
        json.dumps({**metadata, "dimension": dimension, "heatmap_measure": measure, "heatmap_breeds": shown}, ensure_ascii=False, indent=2),
        "sccr-analysis-settings.json", "application/json",
    )
