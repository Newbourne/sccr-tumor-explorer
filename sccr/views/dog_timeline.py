"""Review every recorded diagnosis for a single SCCR dog."""

from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st

from sccr.data.registry import AGE, BEHAVIOR, DIAGNOSIS, DOG, MORPHOLOGY, MORPHOLOGY_CODE, SITE, SITE_CODE, identifier
from sccr.views.context import research_context
from sccr.views.navigation import navigate

TIMELINE_VIEW = "Dog Timeline"
TIMELINE_FIELDS = (
    DIAGNOSIS, AGE, "Analysis", "Sample origin", SITE_CODE, SITE,
    MORPHOLOGY_CODE, MORPHOLOGY, BEHAVIOR,
)


def diagnosis_day(value):
    try:
        return datetime.fromisoformat(value).date()
    except (TypeError, ValueError):
        return None


def dog_timeline(connection, dog_id):
    if dog_id is None or not str(dog_id).strip():
        return [], []
    fields = ", ".join(map(identifier, TIMELINE_FIELDS))
    rows = connection.execute(
        f'SELECT id AS "Source row", {fields} FROM tumors WHERE CAST({identifier(DOG)} AS TEXT) = ?',
        (str(dog_id).strip(),),
    )
    dated, undated = [], []
    for row in rows:
        record = dict(row)
        day = diagnosis_day(record[DIAGNOSIS])
        if day is None:
            undated.append(record)
        else:
            dated.append((day, record))
    dated.sort(key=lambda item: (item[0], item[1]["Source row"]))
    undated.sort(key=lambda record: record["Source row"])
    previous = None
    ordered = []
    for day, record in dated:
        record["Days since previous dated record"] = (day - previous).days if previous is not None else None
        ordered.append({"Timeline date": day.isoformat(), **record})
        previous = day
    return ordered, undated


def open_dog_timeline(dog_id):
    st.session_state["timeline_dog_id"] = str(dog_id)
    reset_dog_selection()
    navigate(TIMELINE_VIEW)


def reset_dog_selection():
    st.session_state.pop("timeline_selected_dog", None)


def dog_choices(connection, prefix):
    dog = identifier(DOG)
    return connection.execute(
        f"""SELECT CAST({dog} AS TEXT) AS dog_id, COUNT(*) AS records
        FROM tumors
        WHERE {dog} IS NOT NULL AND trim(CAST({dog} AS TEXT)) <> ''
          AND substr(CAST({dog} AS TEXT), 1, length(?)) = ?
        GROUP BY dog_id
        ORDER BY (dog_id = ?) DESC, records DESC, dog_id
        LIMIT 101""",
        (prefix, prefix, prefix),
    ).fetchall()


def show_dog_timeline(connection, metadata=None):
    st.subheader(TIMELINE_VIEW)
    st.caption("The timeline includes every tumour record for this dog, including records outside the filtered cohort.")
    prefix = st.text_input(
        "Search by dog identifier", key="timeline_dog_id", on_change=reset_dog_selection,
        placeholder="Enter the full identifier or its first digits",
    ).strip()
    choices = dog_choices(connection, prefix)
    if not choices:
        st.info("No dog identifiers match this search.")
        return
    counts = {row["dog_id"]: row["records"] for row in choices[:100]}
    options = list(counts)
    dog_id = st.selectbox(
        "Select a dog", options, index=options.index(prefix) if prefix in counts else None,
        key="timeline_selected_dog", placeholder="Choose a dog to view its timeline",
        format_func=lambda value: f"{value} · {counts[value]} tumour {'record' if counts[value] == 1 else 'records'}",
    )
    if len(choices) > 100:
        st.caption("Showing the first 100 matches, with the exact identifier first and then dogs with the most records. Enter more digits to narrow the list.")
    if dog_id is None:
        return
    dated, undated = dog_timeline(connection, dog_id)
    if not dated and not undated:
        st.info("No tumour records found for this identifier.")
        return

    research_context(
        {"source": (metadata or {}).get("source", {})}, len(dated) + len(undated), 1,
        population=f"Dog {dog_id}", source="Complete individual history", editable=False,
        notes=("All global exploration filters are ignored for this timeline.",),
    )
    st.caption(
        "Same-day records, repeated diagnoses and different anatomical sites are displayed for review. "
        "Recurrence, metastasis and multiple primary tumours require independent review."
    )
    if dated:
        dates = pd.DataFrame(dated)
        dates["Days since previous dated record"] = dates["Days since previous dated record"].astype("Int64")
        chart = alt.Chart(dates).mark_circle(size=110, color="#58D6B9").encode(
            x=alt.X(field="Timeline date", type="temporal", title="Diagnosis date",
                    scale=alt.Scale(type="utc"), axis=alt.Axis(format="%Y-%m-%d", labelAngle=-30, tickCount=6)),
            y=alt.Y(field="Source row", type="ordinal", sort=dates["Source row"].tolist(), title="Source row"),
            tooltip=[
                alt.Tooltip(field="Timeline date", type="nominal", title="Diagnosis date"),
                *[alt.Tooltip(field=field, type="nominal") for field in
                  ("Source row", AGE, "Analysis", "Sample origin", SITE, MORPHOLOGY, BEHAVIOR)],
                alt.Tooltip(field="Days since previous dated record", type="quantitative"),
            ],
        ).properties(height=max(150, min(450, 38 * len(dated)))).interactive(bind_y=False)
        st.altair_chart(chart, width="stretch")
        st.dataframe(dates.drop(columns="Timeline date"), hide_index=True, width="stretch")
    else:
        st.info("No valid diagnosis dates are available for this dog.")
    if undated:
        st.markdown("#### Records without a valid diagnosis date")
        st.dataframe(undated, hide_index=True, width="stretch")
    export = pd.DataFrame(dated + undated, columns=[
        "Source row", *TIMELINE_FIELDS, "Days since previous dated record",
    ])
    export["Days since previous dated record"] = export["Days since previous dated record"].astype("Int64")
    st.download_button(
        "Download dog records CSV", export.to_csv(index=False).encode("utf-8-sig"),
        "sccr-dog-timeline.csv", "text/csv",
    )
