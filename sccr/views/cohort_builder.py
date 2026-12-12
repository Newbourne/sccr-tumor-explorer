"""Streamlit editor and comparison views for reusable cohorts."""

from collections import Counter
from copy import deepcopy
import json

import altair as alt
import pandas as pd
import streamlit as st

from sccr.data.cohorts import (
    ANCHORS, COHORT_VIEW, COUNT_KEY, DOG_KEY, EMPTY, NUMERIC, OPERATORS, STAT_VIEW, UNITS,
    archive_cohort, field_expressions, global_query, list_cohorts, load_cohort, overlap, save_cohort,
    validate_definition,
)
from sccr.data.registry import AGE, ANATOMY, BEHAVIOR, BREED, MORPHOLOGY, identifier
from sccr.views.context import FIELD_HELP, FILTER_LABELS, dataset_fingerprint, display_value, registry_controls, research_context, rule_text
from sccr.views.navigation import HISTORY, WIZARD, navigate, nav_button


def rule(field, op, value):
    return {"field": field, "op": op, "value": value}


TEMPLATES = {
    "Blank": [],
    "Young-onset tumours": [rule("Age at diagnosis", "Less than", 2)],
    "Malignant records": [rule("Malignancy", "Equals", "Malignant")],
    "Benign records": [rule("Malignancy", "Equals", "Benign")],
    "Breed-specific profiles": [rule("Breed", "Is one of", ["Golden Retriever", "Labrador Retriever"])],
    "Age-related distributions": [rule("Age at diagnosis", "Between", [2, 6])],
    "Sex-related distributions": [rule("Sex", "Is not missing", None)],
    "Dogs with multiple records": [rule(COUNT_KEY, "At least", 2)],
    "Temporal trends": [rule("Diagnosis year", "Between", [2008, 2020])],
    "Anatomical location": [rule("Anatomical region", "Is not missing", None)],
    "Diagnostic methods": [rule("Diagnostic method", "Is not missing", None)],
}


def fresh_definition(template="Blank"):
    return {"name": "" if template == "Blank" else template, "description": "", "objective": "",
            "include": {"join": "AND", "children": deepcopy(TEMPLATES[template])},
            "exclude": deepcopy(EMPTY), "unit": UNITS[0], "anchor": ANCHORS[0]}


def open_editor(payload):
    st.session_state["builder_draft"] = deepcopy(payload)
    st.session_state["builder_editor"] = st.session_state.get("builder_editor", 0) + 1


def restore_cohort(payload):
    open_editor({
        **payload,
        "include": deepcopy(payload.get("advanced_include", payload["include"])),
    })
    navigate(COHORT_VIEW)


def edit_group(group, fields, key, connection, depth=0):
    group["join"] = st.selectbox(
        "Combine conditions", ("AND", "OR", "NOT"), index=("AND", "OR", "NOT").index(group["join"]), key=f"{key}-join",
        help="NOT excludes observations meeting all conditions in this group.",
    )
    children = group["children"]
    for index, node in enumerate(children):
        child_key = f"{key}-{index}"
        with st.container(border=True):
            if st.button("Remove", key=f"{child_key}-remove"):
                children.pop(index)
                open_editor(st.session_state.builder_draft)
                st.rerun()
            if "children" in node:
                edit_group(node, fields, child_key, connection, depth + 1)
                continue
            left, right = st.columns(2)
            options = list(fields)
            node["field"] = field = left.selectbox(
                "Field", options, index=options.index(node["field"]), key=f"{child_key}-field",
            )
            node["op"] = op = right.selectbox(
                "Operator", OPERATORS, index=OPERATORS.index(node["op"]), key=f"{child_key}-op",
            )
            old = node.get("value")
            if op in ("Is missing", "Is not missing"):
                node["value"] = None
                continue
            if field not in NUMERIC and field != DOG_KEY and op in ("Equals", "Does not equal", "Is one of", "Is not one of"):
                observed = connection.execute(
                    f"SELECT DISTINCT CAST(({fields[field]}) AS TEXT) AS {identifier('value')} "
                    "FROM tumors WHERE value IS NOT NULL AND trim(value) <> '' ORDER BY value LIMIT 1000",
                )
                choices = [str(row[0]).strip() for row in observed]
                defaults = [str(v) for v in old if str(v).strip()] if isinstance(old, list) else ([str(old)] if old else [])
                choices = list(dict.fromkeys([*choices, *defaults]))
                if op in ("Is one of", "Is not one of"):
                    node["value"] = st.multiselect("Values", choices, default=defaults, key=f"{child_key}-{field}-{op}")
                else:
                    node["value"] = st.selectbox(
                        "Value", choices, index=choices.index(defaults[0]) if defaults else None,
                        key=f"{child_key}-{field}-{op}", placeholder="Select a recorded category",
                    )
                continue
            default = ", ".join(map(str, old)) if isinstance(old, list) else str(old) if old is not None else ""
            multi = op in ("Between", "Is one of", "Is not one of")
            text = st.text_input("Values (comma separated)" if multi else "Value", default, key=f"{child_key}-{field}-{op}")
            node["value"] = [part.strip() for part in text.split(",") if part.strip()] if multi else text.strip()
    left, right = st.columns(2)
    if left.button("Add condition", key=f"{key}-condition"):
        children.append(rule(next(iter(fields)), "Equals", ""))
        st.rerun()
    if right.button("Add nested group", key=f"{key}-group", disabled=depth >= 3):
        children.append(deepcopy(EMPTY))
        st.rerun()


def distribution(frame, field, limit=12):
    if field not in frame:
        return pd.DataFrame(columns=[field, "Observations"])
    return frame[field].astype("string").replace("", pd.NA).fillna("Missing").value_counts().head(limit).rename_axis(field).reset_index(name="Observations")


def preview(matching, selected, eligible, unit):
    dogs = matching[DOG_KEY].nunique() if DOG_KEY in matching else None
    left, middle, right = st.columns(3)
    left.metric("Matching tumour records", f"{len(matching):,}")
    middle.metric("Distinct matching dogs", f"{dogs:,}" if dogs is not None else "Not available")
    right.metric("Analysis observations", f"{len(selected):,}")
    share = f"{len(matching) / eligible:.1%}" if eligible else "Not available"
    st.caption(
        f"Share of globally eligible records: {share}. {eligible - len(matching):,} eligible records did not meet the builder criteria. "
        f"Analysis unit: {unit}. Dog-level selection requires an ID and valid diagnosis date."
    )
    if len(selected) < 20:
        st.warning("This cohort has fewer than 20 analysis observations. Check precision and category sizes.")
    with st.expander("Distributions and missing values"):
        fields = [f for f in ("Age at diagnosis", "Breed", "Sex", "Tumour behaviour", "Diagnosis year") if f in selected]
        field = st.selectbox("Preview distribution", fields)
        if field == "Age at diagnosis":
            chart = alt.Chart(selected[[field]].dropna().head(5000)).mark_bar(color="#58D6B9").encode(
                x=alt.X(field=field, type="quantitative", bin=alt.Bin(maxbins=20)), y="count()",
            )
            st.caption("Histogram uses the first 5,000 valid ages when more are available.")
        else:
            counts = distribution(selected, field)
            chart = alt.Chart(counts).mark_bar(color="#58D6B9").encode(
                y=alt.Y(field=field, type="nominal", sort="-x"), x="Observations:Q",
            )
            if not counts.empty and counts["Observations"].min() < 5:
                st.caption("Some displayed categories have fewer than five observations.")
        st.altair_chart(chart, width="stretch")
        st.dataframe(selected.replace(r"^\s*$", pd.NA, regex=True).isna().sum().rename("Missing").rename_axis("Field").reset_index(),
                     hide_index=True, width="stretch")
    with st.expander("Preview first 100 analysis observations"):
        st.dataframe(selected.head(100), hide_index=True, width="stretch")


def compare_saved(connection, saved):
    options = {f"{c['name']} · r{c['revision']} · {c['id'][:6]}": c for c in saved}
    choices = st.multiselect("Saved cohorts to compare", options, max_selections=8)
    if len(choices) < 2:
        return
    matches, observations, summary = {}, {}, []
    for label in choices:
        definition = options[label]
        matching, selected = load_cohort(connection, global_query(definition["global_filters"]), definition)
        matches[label], observations[label] = matching, selected
        summary.append({"Cohort": label, "Unit": definition["unit"], "Matching records": len(matching),
                        "Dogs": matching[DOG_KEY].nunique() if DOG_KEY in matching else None,
                        "Analysis observations": len(selected), "Mean age": selected["Age at diagnosis"].mean() if "Age at diagnosis" in selected else None})
    st.dataframe(summary, hide_index=True, width="stretch")
    overlaps = overlap(matches)
    st.dataframe(overlaps, hide_index=True, width="stretch")
    st.caption("Overlap is shared observations divided by the union, computed separately for source rows and dogs.")
    if any(item["Shared"] for item in overlaps):
        st.warning("Cohorts overlap. Independent-group tests can be invalid when a record or dog appears in multiple cohorts.")
    if overlaps:
        st.altair_chart(alt.Chart(pd.DataFrame(overlaps)).mark_bar().encode(
            x="Shared:Q", y=alt.Y("Cohort A:N"), color="Cohort B:N", row="Unit:N", tooltip=list(overlaps[0]),
        ), width="stretch")
        unit = st.radio("Intersection unit", ("Tumour record", "Individual dog"), horizontal=True)
        identity = "Source row" if unit == "Tumour record" else DOG_KEY
        membership = {}
        for index, (label, frame) in enumerate(matches.items(), 1):
            if identity not in frame:
                continue
            for value in frame[identity].dropna().unique():
                membership.setdefault(value, []).append(index)
        intersections = Counter(" + ".join(map(str, members)) for members in membership.values())
        st.caption("Exact membership intersections · " + " · ".join(f"{i}: {label}" for i, label in enumerate(matches, 1)))
        st.altair_chart(alt.Chart(pd.DataFrame(
            [{"Membership": key, "Observations": count} for key, count in intersections.most_common(25)],
            columns=["Membership", "Observations"],
        )).mark_bar(color="#58D6B9").encode(y=alt.Y("Membership:N", sort="-x"), x="Observations:Q"), width="stretch")
    common = set.intersection(*(set(frame) for frame in observations.values()))
    fields = [f for f in ("Age category", "Breed", "Sex", "Tumour behaviour", "Diagnostic method",
                         "Anatomical region", "Diagnosis year") if f in common]
    if fields:
        field = st.selectbox("Compare distributions", fields)
        distributions = pd.concat([
            distribution(frame, field, limit=len(frame)).assign(Cohort=label, **{
                "Percent": lambda d: 100 * d.Observations / len(frame) if len(frame) else 0,
            }) for label, frame in observations.items()
        ])
        st.dataframe(distributions, hide_index=True, width="stretch")
        top = distributions.groupby(field).Observations.sum().nlargest(12).index
        st.altair_chart(alt.Chart(distributions[distributions[field].isin(top)]).mark_bar().encode(
            x="Percent:Q", y=alt.Y(field=field, type="nominal", sort="-x"), yOffset="Cohort:N",
            color="Cohort:N", tooltip=[alt.Tooltip(field=field, type="nominal"), "Cohort:N", "Observations:Q", "Percent:Q"],
        ), width="stretch")
        st.download_button("Download distributions CSV", distributions.to_csv(index=False), "cohort-distributions.csv")
    missing = pd.concat([
        frame.replace(r"^\s*$", pd.NA, regex=True).isna().sum().rename("Missing or invalid").rename_axis("Field")
        .reset_index().assign(Cohort=label) for label, frame in observations.items()
    ], ignore_index=True)
    with st.expander("Compare missing data"):
        st.dataframe(missing, hide_index=True, width="stretch")
    left, right = st.columns(2)
    left.download_button("Download overlap CSV", pd.DataFrame(overlaps).to_csv(index=False), "cohort-overlap.csv")
    right.download_button("Download cohort comparison CSV", pd.DataFrame(summary).to_csv(index=False), "cohort-comparison.csv")


def analyse_cohort(definition):
    if st.session_state.pop("wizard_return", False) and "wizard" in st.session_state:
        wizard = st.session_state["wizard"]
        wizard.update(captured=[deepcopy(definition)], population_kind="Captured study definition",
                      unit=definition["unit"], anchor=definition["anchor"], step=2, revision=wizard["revision"] + 1)
        navigate(WIZARD)
        return
    st.session_state["analysis_handoff"] = deepcopy(definition)
    st.session_state["analysis-source-True"] = "Cohort from Builder"
    for key in ("stat-config-unit-Cohort from Builder", "stat-config-anchor-Cohort from Builder"):
        st.session_state.pop(key, None)
    navigate(STAT_VIEW)


def show_saved_cohorts(connection):
    st.subheader("Saved Cohorts")
    saved = list_cohorts()
    if not saved:
        st.info("No saved cohorts yet. Build a cohort and save it to use it again.")
        nav_button("Create a cohort", COHORT_VIEW, primary=True)
        return
    options = {f"{item['name']} · {item['id'][:6]}": item for item in saved}
    selected = options[st.selectbox("Saved cohort", options)]
    st.write(selected.get("description") or selected.get("objective") or "No description saved.")
    st.caption(f"Inclusion: {rule_text(selected['include'])} · Exclusion: {rule_text(selected['exclude'])}")
    left, right = st.columns(2)
    left.button("Open saved cohort", on_click=restore_cohort, args=(selected,), type="primary")
    right.button("Analyse This Cohort", on_click=analyse_cohort, args=(selected,))
    with st.expander("Compare saved cohorts"):
        compare_saved(connection, saved)


def show_revision_history():
    st.subheader(HISTORY)
    history = list_cohorts(history=True)
    if not history:
        st.info("Your saved cohort revisions will appear here.")
        return
    st.dataframe([{k: c.get(k) for k in ("name", "id", "revision", "created_at", "saved_at", "deleted_at", "counts", "source")}
                  for c in history], hide_index=True, width="stretch")
    st.download_button("Download revision history", json.dumps(history, ensure_ascii=False, indent=2), "cohort-revisions.json")


BASIC_CHOICES = (
    ("Breed", BREED), ("Sex", "Sex"), ("Tumour behaviour", BEHAVIOR), ("Tumour morphology", MORPHOLOGY),
    ("Anatomical region", ANATOMY), ("Diagnostic method", "Analysis"),
)


def simple_rules(basic):
    rules = [
        rule(name, "Is one of", [str(value) for value in basic[name]])
        for name, _ in BASIC_CHOICES if basic.get(name)
    ]
    if basic.get("age"):
        lower, upper = basic["age"]
        rules += [rule("Age at diagnosis", "At least", lower), rule("Age at diagnosis", "Less than", upper)]
    if basic.get("year"):
        rules.append(rule("Diagnosis year", "Between", list(basic["year"])))
    return rules


def basic_criteria(draft, key, options, bounds):
    defaults = draft.get("basic_criteria", {})
    with st.form(f"{key}-basic", border=False):
        left, right = st.columns(2)
        selected = {}
        for i, (name, field) in enumerate(BASIC_CHOICES):
            values = options.get(field, [])
            if not values:
                continue
            selected[name] = (left if i % 2 == 0 else right).multiselect(
                FILTER_LABELS.get(field, name), values, help=FIELD_HELP.get(field),
                default=[value for value in defaults.get(name, []) if value in values],
                format_func=lambda value, col=field: display_value(value, col),
            )
        limit_age = left.checkbox("Limit age", bool(defaults.get("age")))
        minimum, maximum = left.columns(2)
        age_min, age_max = defaults.get("age") or [0, 2]
        lower = minimum.number_input("Minimum age (inclusive)", min_value=0.0, value=float(age_min))
        upper = maximum.number_input("Maximum age (exclusive)", min_value=0.0, value=float(age_max))
        limit_year = right.checkbox("Limit diagnosis years", bool(defaults.get("year")))
        start, end = right.columns(2)
        from_year, to_year = defaults.get("year") or [int(bounds[0] or 2008), int(bounds[1] or 2020)]
        years = [start.number_input("First year", 1800, 2200, from_year), end.number_input("Last year", 1800, 2200, to_year)]
        if st.form_submit_button("Apply eligibility filters"):
            if (limit_age and lower >= upper) or (limit_year and years[0] > years[1]):
                st.error("Enter an increasing age range or a valid diagnosis period.")
            else:
                draft["basic_criteria"] = {**selected, "age": [lower, upper] if limit_age else None,
                                           "year": years if limit_year else None}


@st.cache_data(max_entries=8, show_spinner=False)
def preview_selection(fingerprint, selection, definition, _connection):
    return load_cohort(_connection, selection, definition)


def show_cohort_builder(connection, cohort, metadata):
    st.subheader(COHORT_VIEW)
    fields = field_expressions(connection)
    fingerprint = dataset_fingerprint()
    options, bounds, _ = registry_controls(fingerprint, connection)
    if "builder_draft" not in st.session_state:
        open_editor(fresh_definition())
    st.markdown("#### 1. Define eligibility")
    left, right = st.columns([2, 1], vertical_alignment="bottom")
    templates = [name for name, rules in TEMPLATES.items() if all(r["field"] in fields for r in rules)]
    template = left.selectbox("Template", templates)
    right.button("Use template", on_click=open_editor, args=(fresh_definition(template),))
    with st.expander("Import a cohort definition"):
        uploaded = st.file_uploader("Import cohort definition", type="json")
        submitted = uploaded and st.button("Load uploaded definition")
    if submitted:
        try:
            candidate = json.loads(uploaded.getvalue())
            validate_definition(candidate, fields)
            if not all(isinstance(candidate.get(k, ""), str) for k in ("name", "description", "objective")):
                raise ValueError("Cohort labels must be text.")
            if "global_filters" in candidate:
                global_query(candidate["global_filters"])
            candidate = {k: candidate[k] for k in (
                "include", "exclude", "unit", "anchor", "name", "description", "objective", "global_filters",
            ) if k in candidate}
            open_editor({**fresh_definition(), **candidate})
            st.rerun()
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            st.error(f"Unable to import cohort: {exc}")
    draft = st.session_state.builder_draft
    key = f"builder-{st.session_state.builder_editor}"
    basic_criteria(draft, key, options, bounds)
    draft["unit"] = st.radio("Unit of analysis", UNITS, index=UNITS.index(draft["unit"]), key=f"{key}-unit", horizontal=True)
    if draft["unit"] == UNITS[1]:
        draft["anchor"] = st.selectbox("Dog index diagnosis", ANCHORS, index=ANCHORS.index(draft["anchor"]), key=f"{key}-anchor")
        st.caption("The rule selects one qualifying dated record per dog, with source row breaking date ties. It does not establish the first lifetime diagnosis.")
    with st.expander("Advanced criteria"):
        st.markdown("**Inclusion rules**")
        edit_group(draft["include"], fields, f"{key}-include", connection)
        st.markdown("**Exclusion rules**")
        edit_group(draft["exclude"], fields, f"{key}-exclude", connection)
    saved_filters = draft.get("global_filters")
    use_saved = saved_filters is not None and st.checkbox("Use saved global filters", True, key=f"{key}-filters")
    current = saved_filters if use_saved else metadata
    selection = global_query(current) if use_saved else cohort
    extra = simple_rules(draft.get("basic_criteria", {}))
    include = draft["include"]
    if extra:
        include = {"join": "AND", "children": [*([include] if include.get("children") or "field" in include else []), *extra]}
    definition = {"include": include, "exclude": draft["exclude"], "unit": draft["unit"], "anchor": draft["anchor"]}
    try:
        with st.spinner("Evaluating cohort…"):
            matching, selected = preview_selection(fingerprint, selection, definition, connection)
    except (KeyError, ValueError) as exc:
        st.info(str(exc))
        return
    where, parameters = selection
    eligible = connection.execute(f"SELECT COUNT(*) FROM tumors {where}", parameters).fetchone()[0]
    st.markdown("#### 2. Review the population")
    research_context(
        {**current, "source": metadata["source"]}, len(matching),
        int(matching[DOG_KEY].nunique()) if DOG_KEY in matching else None,
        source="Saved global filters" if use_saved else "Global exploration filters plus builder criteria",
        population=draft["name"] or "Draft cohort", unit=draft["unit"], editable=not use_saved,
        criteria=(f"Inclusion: {rule_text(include)}", f"Exclusion: {rule_text(draft['exclude'])}",
                  f"Excluded by index selection: {len(matching) - len(selected):,}"),
    )
    preview(matching, selected, eligible, draft["unit"])
    counts = {"records": len(matching), "observations": len(selected),
              "dogs": int(matching[DOG_KEY].nunique()) if DOG_KEY in matching else None}
    if draft.get("counts") and (draft["counts"] != counts or draft.get("source") != metadata["source"]):
        st.info(f"Saved snapshot: {draft['counts']}. Current snapshot: {counts}. Review the dataset and filter settings.")
    st.markdown("#### 3. Save or analyse")
    draft["name"] = st.text_input("Cohort name", draft["name"], key=f"{key}-name")
    with st.expander("Notes and cohort management"):
        draft["description"] = st.text_area("Description", draft["description"], key=f"{key}-description")
        draft["objective"] = st.text_input("Research objective", draft["objective"], key=f"{key}-objective")
        duplicate = st.button("Duplicate as new", disabled=not draft["name"].strip())
        archive = draft.get("id") and st.checkbox("Confirm removing this cohort from the active list", key=f"{key}-archive")
        delete = st.button("Delete cohort", key=f"{key}-delete") if archive else False
    payload = {**definition, **{k: draft[k] for k in ("name", "description", "objective")},
               "source": metadata["source"], "global_filters": current, "counts": counts,
               "basic_criteria": draft.get("basic_criteria", {}), "advanced_include": draft["include"]}
    buttons = st.columns(2)
    if buttons[0].button("Save cohort", disabled=not draft["name"].strip()):
        cohort_id = save_cohort(payload, draft.get("id"))
        restore_cohort(next(c for c in list_cohorts() if c["id"] == cohort_id))
        st.rerun()
    if duplicate:
        cohort_id = save_cohort({**payload, "name": f"{draft['name']} copy"})
        restore_cohort(next(c for c in list_cohorts() if c["id"] == cohort_id))
        st.rerun()
    buttons[1].button("Analyse This Cohort", on_click=analyse_cohort, args=(payload,), type="primary")
    st.download_button("Export cohort definition", json.dumps(payload, ensure_ascii=False, indent=2), "sccr-cohort.json")
    if delete:
        archive_cohort(draft["id"])
        open_editor(fresh_definition())
        st.rerun()
