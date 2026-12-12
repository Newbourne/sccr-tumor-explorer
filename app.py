"""Local browser interface for the SCCR tumor dataset."""

from contextlib import closing
from html import escape
import math
import sqlite3

import streamlit as st

from sccr.views.cohort_builder import show_cohort_builder
from sccr.data.cohorts import COHORT_VIEW, STAT_VIEW
from sccr.views.compare_variables import COMPARE_VIEW, show_compare_variables
from sccr.views.dog_timeline import TIMELINE_VIEW, open_dog_timeline, show_dog_timeline
from sccr.views.research import DIAGNOSTIC_VIEW, cohort_summary, csv_download, show_comparison, show_diagnostic_comparison, show_overview
from sccr.views.statistics import show_statistical_analysis
from sccr.data.registry import (
    AGE, ANATOMY, BEHAVIOR, BREED, DATABASE, DIAGNOSIS, DISPLAY_FIELDS, DOG, FILTERS,
    MORPH_CATEGORY, MORPHOLOGY, PRECISE_BREED, SITE, SORTS, cohort_where, connect,
    filter_options, identifier, search,
)
from sccr.views.young_onset import YOUNG_VIEW, show_young_onset
from sccr.views.guide import GUIDE_VIEW, show_user_guide, tutorial_controls

PAGE_SIZE = 25
FILTER_GROUPS = {
    "Raça e dados demográficos": {
        BREED: "Raça agrupada", PRECISE_BREED: "Raça específica", "Breed group": "Grupo de raças",
        "Sex": "Sexo", "Age group": "Faixa etária do registro",
    },
    "Características do tumor": {
        ANATOMY: "Região anatômica", SITE: "Local e sublocal", MORPH_CATEGORY: "Categoria morfológica",
        MORPHOLOGY: "Termo morfológico", BEHAVIOR: "Comportamento biológico",
    },
    "Amostra e análise": {"Sample origin": "Origem da amostra", "Analysis": "Método diagnóstico"},
}
COLUMN_LABELS = ("Diagnóstico", "Local do tumor", "Código topográfico", "Morfologia", "Raça", "Sexo", "Comportamento")
FIELD_LABELS = {
    **dict(zip(DISPLAY_FIELDS, COLUMN_LABELS)),
    **{field: label for fields in FILTER_GROUPS.values() for field, label in fields.items()},
    "Date of birth": "Data de nascimento",
    "Breed section": "Seção da raça",
    "Neutering status": "Situação de castração",
    "Dog unique identifier": "Identificador do cão",
    "Tumor morphology type code": "Código morfológico",
    "Tumor topography site": "Local topográfico do tumor",
    AGE: "Idade em anos",
}
VALUE_LABELS = {
    "female": "Fêmea", "male": "Macho", "Cytology": "Citologia",
    "Histopathology": "Histopatologia", "Clinic": "Clínica", "Necropsy": "Necropsia",
}
SORT_LABELS = (
    "Ordem da planilha", "Diagnóstico mais recente", "Diagnóstico mais antigo", "Local do tumor de A a Z",
)


def display_value(value):
    return VALUE_LABELS.get(value, str(value))

st.set_page_config(page_title="SCCR Tumor Explorer", page_icon="🔎", layout="wide")
st.markdown(
    """
    <style>
    .stMainBlockContainer {max-width: 92rem; padding-top: 2.5rem;}
    .explorer-banner {
        background: #152C2D; color: #F0FAF7; padding: clamp(1.25rem, 3vw, 2rem);
        border: 1px solid #2D514C; border-left: .25rem solid #58D6B9;
        border-radius: .5rem; margin-bottom: .5rem;
    }
    .explorer-banner p {margin: 0; color: #C0E5D9;}
    .explorer-banner .explorer-credit {margin-top: .5rem; color: #9ADACB; font-size: .875rem;}
    .explorer-banner h1 {
        color: inherit; font-size: clamp(1.75rem, 4vw, 3rem);
        line-height: 1.15; letter-spacing: -.04em; margin: 0 0 .5rem; padding: 0;
    }
    .record-fields {display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 14rem), 1fr)); gap: .75rem;}
    .record-fields div {background: #1A282E; color: #E6F1EF; padding: .75rem; border-radius: .375rem;}
    .record-fields dt {font-size: .875rem; font-weight: 600; color: #A6C5C0;}
    .record-fields dd {margin: .25rem 0 0; overflow-wrap: anywhere;}
    @media (max-width: 640px) {
        .stMainBlockContainer {padding-top: 2.5rem;}
    }
    </style>
    <header class="explorer-banner">
        <h1>SCCR Tumor Explorer</h1>
        <p>Registro Suíço de Câncer Canino · Pesquisa de coortes</p>
        <p class="explorer-credit">Desenvolvido por Mateus Nascimento Villela</p>
    </header>
    """,
    unsafe_allow_html=True,
)


def clear_filters():
    st.session_state["query"] = ""
    st.session_state["site_code_prefix"] = ""
    for field in FILTERS:
        st.session_state[field] = []
    for key in ("limit_year", "limit_age", "include_unknown_age", "years", "ages"):
        st.session_state.pop(key, None)


def change_page(offset):
    st.session_state["page"] += offset


def cohort_controls(connection):
    options = filter_options(connection)
    diagnosis = identifier(DIAGNOSIS)
    age = identifier(AGE)
    bounds = connection.execute(
        f"""SELECT MIN(substr({diagnosis}, 1, 4)), MAX(substr({diagnosis}, 1, 4)),
        MIN(CASE WHEN typeof({age}) IN ('integer', 'real') THEN {age} END),
        MAX(CASE WHEN typeof({age}) IN ('integer', 'real') THEN {age} END)
        FROM tumors"""
    ).fetchone()
    source = dict(connection.execute("SELECT filename, imported_at FROM source").fetchone())
    years = ages = None
    include_unknown_age = False
    with st.sidebar:
        st.header("Filtros da coorte")
        st.button("Limpar busca e filtros", on_click=clear_filters)
        for group, fields in FILTER_GROUPS.items():
            with st.expander(group, expanded=group == "Raça e dados demográficos"):
                for field, label in fields.items():
                    st.multiselect(
                        label, options[field], key=field, placeholder="Todos os valores", format_func=display_value,
                    )
                if group == "Características do tumor":
                    site_code_prefix = st.text_input(
                        "Prefixo do código topográfico", key="site_code_prefix", placeholder="C50.", max_chars=30,
                        help="Busca pelo início do código topográfico.",
                    ).strip()
        with st.expander("Ano do diagnóstico e idade"):
            if bounds[0] is not None and st.checkbox("Filtrar por ano do diagnóstico", key="limit_year"):
                year_min, year_max = int(bounds[0]), int(bounds[1])
                years = (
                    st.slider("Anos do diagnóstico", year_min, year_max, (year_min, year_max), key="years")
                    if year_min < year_max else (year_min, year_max)
                )
            if bounds[2] is not None and st.checkbox("Filtrar por idade ao diagnóstico", key="limit_age"):
                age_min, age_max = math.floor(bounds[2]), math.ceil(bounds[3])
                ages = (
                    st.slider("Idade em anos", float(age_min), float(age_max), (float(age_min), float(age_max)), step=0.5, key="ages")
                    if age_min < age_max else (age_min, age_max)
                )
                include_unknown_age = st.checkbox("Incluir registros sem idade numérica", key="include_unknown_age")
        st.divider()
        st.caption(f"Planilha de origem\n\n{source['filename']}\n\nImportada em {source['imported_at']} UTC")

    query = st.text_input(
        "Buscar na coorte", placeholder="Ex.: mammary, C50.9 ou lipoma",
        key="query", max_chars=200,
        help="Busque por local do tumor, morfologia, código ou raça. Cada palavra deve aparecer em algum campo do registro.",
    )
    filters = {field: st.session_state[field] for field in FILTERS if st.session_state[field]}
    metadata = dict(
        source=source, search=query, filters=filters, diagnosis_years=years, age_years=ages,
        include_unknown_age=include_unknown_age, site_code_prefix=site_code_prefix,
    )
    return cohort_where(query, filters, years, ages, include_unknown_age, site_code_prefix), metadata


def render_records(connection, cohort):
    st.subheader("Registros encontrados")
    sort = st.selectbox("Ordenar resultados", tuple(SORTS), format_func=dict(zip(SORTS, SORT_LABELS)).__getitem__)
    criteria = (cohort, sort)
    if st.session_state.get("criteria") != criteria:
        st.session_state.update(criteria=criteria, page=0)

    count, page, rows = search(connection, "", {}, sort, st.session_state["page"], PAGE_SIZE, where=cohort)
    st.session_state["page"] = page
    first, last = page * PAGE_SIZE + 1, page * PAGE_SIZE + len(rows)
    st.caption(f"Exibindo {first:,}–{last:,} de {count:,} registros")
    table = [
        {"Linha na planilha": row["id"], **{
            label: (
                str(row[field])[:10] if field == DIAGNOSIS else display_value(row[field])
            ) if row[field] is not None else None
            for field, label in zip(DISPLAY_FIELDS, COLUMN_LABELS)
        }}
        for row in rows
    ]
    st.dataframe(table, hide_index=True, height=388, width="stretch")
    st.download_button(
        "Baixar todos os registros encontrados", csv_download(connection, cohort),
        "sccr-cohort-records.csv", "text/csv",
    )
    previous, following, indicator = st.columns([1, 1, 4], vertical_alignment="center")
    previous.button("Página anterior", disabled=page == 0, on_click=change_page, args=(-1,))
    following.button("Próxima página", disabled=last >= count, on_click=change_page, args=(1,))
    indicator.caption(f"Página {page + 1:,} de {(count + PAGE_SIZE - 1) // PAGE_SIZE:,}")

    st.subheader("Detalhes do registro")
    by_id = {row["id"]: row for row in rows}
    selected = st.selectbox(
        "Escolha um registro desta página",
        list(by_id),
        index=None,
        placeholder="Selecione um registro",
        format_func=lambda record_id: (
            f"Linha {record_id:,} · {by_id[record_id][MORPHOLOGY] or by_id[record_id][SITE] or 'Registro de tumor'}"
        ),
    )
    if selected is not None:
        record = connection.execute("SELECT * FROM tumors WHERE id = ?", (selected,)).fetchone()
        dog_id = record[DOG]
        has_dog_id = dog_id is not None and bool(str(dog_id).strip())
        st.button(
            "Open dog timeline", disabled=not has_dog_id, on_click=open_dog_timeline, args=(dog_id,),
            help="This record has no dog identifier." if not has_dog_id else None,
        )
        fields = "".join(
            f"<div><dt>{escape(FIELD_LABELS.get(field, field))}</dt><dd>"
            f"{escape(display_value(record[field])) if record[field] is not None else '—'}</dd></div>"
            for field in record.keys() if field != "id"
        )
        st.markdown(f'<dl class="record-fields">{fields}</dl>', unsafe_allow_html=True)


def render_explorer(connection):
    cohort, metadata = cohort_controls(connection)
    tutorial_controls()
    view = st.radio(
        "Visualização de pesquisa",
        ("Visão geral", "Comparação por raça", DIAGNOSTIC_VIEW, "Registros", YOUNG_VIEW, TIMELINE_VIEW, COMPARE_VIEW,
         COHORT_VIEW, STAT_VIEW, GUIDE_VIEW),
        horizontal=True, key="research_view",
    )
    if view == COHORT_VIEW:
        show_cohort_builder(connection, cohort, metadata)
        return
    if view == STAT_VIEW:
        show_statistical_analysis(connection, metadata)
        return
    if view == GUIDE_VIEW:
        show_user_guide(connection, metadata)
        return
    if view == COMPARE_VIEW:
        show_compare_variables(connection, cohort, metadata)
        return
    if view == YOUNG_VIEW:
        show_young_onset(connection, metadata)
        return
    if view == TIMELINE_VIEW:
        show_dog_timeline(connection)
        return
    if view == DIAGNOSTIC_VIEW:
        show_diagnostic_comparison(connection, metadata, FIELD_LABELS, display_value)
        return

    summary = cohort_summary(connection, cohort)
    records, dogs, breeds = st.columns(3)
    records.metric("Registros de tumores", f"{summary['records']:,}", border=True)
    dogs.metric("Cães distintos", f"{summary['dogs']:,}", border=True)
    breeds.metric("Raças agrupadas", f"{summary['breeds']:,}", border=True)
    st.caption(
        "Os totais descrevem os registros e os cães com tumores registrados. "
        "Para estimar incidência populacional ou risco por raça, é preciso conhecer a população sob risco."
    )
    if not summary["records"]:
        st.info("Nenhum registro encontrado. Limpe um filtro ou amplie a busca.")
        return

    if view == "Visão geral":
        show_overview(connection, cohort, summary)
    elif view == "Comparação por raça":
        show_comparison(connection, cohort, metadata)
    else:
        render_records(connection, cohort)


if not DATABASE.is_file():
    st.info("Importe a planilha para criar a base local e recarregue esta página.")
    st.code("python import_data.py", language="powershell")
else:
    try:
        with closing(connect()) as database, database:
            database.execute("BEGIN")
            render_explorer(database)
    except sqlite3.Error:
        st.error("Não foi possível ler a base local. Execute a importação novamente e recarregue esta página.")
