"""Configurable charts with bounded plot payloads."""

import altair as alt
import numpy as np
import pandas as pd
from scipy import stats

from sccr.analysis.methods import NUMERIC_TYPES


def chart_options(result, types):
    options = []
    numeric = [f for f in types if types[f] in NUMERIC_TYPES]
    categories = [f for f in types if f not in numeric]
    if numeric:
        options += ["Histogram", "Q-Q plot"]
    if numeric and categories:
        options += ["Box plot", "Violin plot", "Confidence interval plot"]
    if len(numeric) >= 2:
        options += ["Scatter plot", "Regression plot"]
    if categories:
        options += ["Frequency bars"]
    if len(categories) >= 2:
        options += ["Stacked bars", "Proportional bars", "Contingency heatmap"]
    if "Diagnosis year" in numeric:
        options += ["Temporal trend"]
    if "Adjusted model" in result["tables"]:
        options.insert(0, "Forest plot")
    if "Correlation matrix" in result["tables"]:
        options.insert(0, "Correlation heatmap")
    return options


def make_chart(result, types, settings, confidence):
    kind = settings["kind"]
    data = result["plot_data"]
    x = settings.get("x")
    y = settings.get("y")
    palette = alt.Scale(scheme=settings["palette"])

    def axis(field, dtype, label, **kwargs):
        return dict(field=field, type=dtype, title=settings.get(label) or field, **kwargs)

    def cap_categories(fields):
        frame = data
        for field in fields:
            top = data[field].value_counts().head(15).index
            frame = frame[frame[field].isin(top)]
        return frame

    if kind == "Forest plot":
        frame = result["tables"]["Adjusted model"].query('Term != "Intercept" and Term != "alpha"').head(40).copy()
        frame = frame.replace([np.inf, -np.inf], np.nan).dropna(subset=["CI lower", "CI upper", "Effect"])
        frame["Contrast"] = frame["Outcome"] + " · " + frame["Term"]
        base = alt.Chart(frame).encode(y=alt.Y(**axis("Contrast", "nominal", "ylabel")))
        chart = base.mark_rule().encode(x=alt.X(**axis("CI lower", "quantitative", "xlabel")), x2=alt.X2("CI upper"))
        chart += base.mark_point(filled=True, size=50, color="#58D6B9").encode(x="Effect:Q", tooltip=["Contrast:N", "Effect:Q", "CI lower:Q", "CI upper:Q"])
    elif kind == "Correlation heatmap":
        frame = result["tables"]["Correlation matrix"].rename_axis("Variable A").reset_index().melt(
            id_vars="Variable A", var_name="Variable B", value_name="Correlation",
        )
        chart = alt.Chart(frame).mark_rect().encode(
            x=alt.X(**axis("Variable A", "nominal", "xlabel")), y=alt.Y(**axis("Variable B", "nominal", "ylabel")),
            color=alt.Color("Correlation:Q", scale=alt.Scale(domain=[-1, 1], scheme="redblue")),
            tooltip=["Variable A:N", "Variable B:N", "Correlation:Q"],
        )
    elif kind in ("Histogram", "Q-Q plot"):
        series = data[x].dropna()
        if kind == "Histogram":
            counts, edges = np.histogram(series, bins=24)
            frame = pd.DataFrame({"Lower": edges[:-1], "Upper": edges[1:], "Count": counts})
            chart = alt.Chart(frame).mark_bar(color="#58D6B9").encode(
                x=alt.X("Lower:Q", title=settings.get("xlabel") or x, bin="binned"), x2="Upper:Q",
                y=alt.Y("Count:Q", title=settings.get("ylabel") or "Observations"), tooltip=["Lower:Q", "Upper:Q", "Count:Q"],
            )
        else:
            if len(series) > 5000:
                series = series.sample(5000, random_state=197)
            if len(series) < 2 or series.nunique() < 2:
                raise ValueError("A Q-Q plot requires at least two distinct numeric observations.")
            (expected, observed), _ = stats.probplot(series)
            chart = alt.Chart(pd.DataFrame({"Expected": expected, "Observed": observed})).mark_circle(opacity=0.55).encode(
                x=alt.X(**axis("Expected", "quantitative", "xlabel")), y=alt.Y(**axis("Observed", "quantitative", "ylabel")),
            )
    elif kind in ("Scatter plot", "Regression plot"):
        frame = data[[x, y]].dropna() if x != y else data[[x]].dropna()
        if x == y:
            raise ValueError("Choose two different variables.")
        if len(frame) > 5000:
            sample = frame.sample(5000, random_state=197)
        else:
            sample = frame
        x_axis, y_axis = alt.X(**axis(x, "quantitative", "xlabel", scale=alt.Scale(zero=False))), alt.Y(**axis(y, "quantitative", "ylabel", scale=alt.Scale(zero=False)))
        chart = alt.Chart(sample).mark_circle(opacity=0.35, color="#58D6B9").encode(x=x_axis, y=y_axis)
        if kind == "Regression plot":
            if frame[x].nunique() < 2:
                raise ValueError("The regression line requires variation on the horizontal axis.")
            slope, intercept, *_ = stats.linregress(frame[x], frame[y])
            span = np.array([frame[x].min(), frame[x].max()])
            chart += alt.Chart(pd.DataFrame({x: span, y: intercept + slope * span})).mark_line(color="#F3BA72").encode(x=x_axis, y=y_axis)
    elif kind in ("Box plot", "Violin plot", "Confidence interval plot"):
        frame = cap_categories([x])[[x, y]].dropna()
        if kind == "Confidence interval plot":
            plot = frame.groupby(x)[y].agg(["mean", "std", "count"]).reset_index()
            margin = stats.t.ppf((1 + confidence) / 2, plot["count"] - 1) * plot["std"] / np.sqrt(plot["count"])
            plot = plot.assign(Lower=plot["mean"] - margin, Upper=plot["mean"] + margin)
            points = alt.Chart(plot).mark_point(filled=True).encode(
                x=alt.X(**axis(x, "nominal", "xlabel", sort=settings["order"])),
                y=alt.Y("mean:Q", title=settings.get("ylabel") or y, scale=alt.Scale(zero=False)),
                tooltip=[alt.Tooltip(field=x, type="nominal"), "mean:Q", "Lower:Q", "Upper:Q", "count:Q"],
            )
            intervals = alt.Chart(plot).mark_rule().encode(
                x=alt.X(**axis(x, "nominal", "xlabel", sort=settings["order"])), y="Lower:Q", y2="Upper:Q",
            )
            chart = intervals + points
        elif kind == "Box plot":
            base = alt.Chart(frame.sample(5000, random_state=197) if len(frame) > 5000 else frame)
            chart = base.mark_boxplot().encode(
                x=alt.X(**axis(x, "nominal", "xlabel", sort=settings["order"])), y=alt.Y(**axis(y, "quantitative", "ylabel")),
                color=alt.Color(field=x, type="nominal", scale=palette),
            )
        else:
            base = alt.Chart(frame.sample(5000, random_state=197) if len(frame) > 5000 else frame)
            chart = base.transform_density(y, as_=[y, "Density"], groupby=[x]).mark_area(orient="horizontal").encode(
                x=alt.X("Density:Q", stack="center", title=settings.get("xlabel") or "Density"),
                y=alt.Y(**axis(y, "quantitative", "ylabel")), color=alt.Color(field=x, type="nominal", scale=palette),
                column=alt.Column(field=x, type="nominal", sort=settings["order"]),
            )
    elif kind == "Temporal trend":
        horizontal = alt.X(**axis(x, "ordinal", "xlabel"))
        if y:
            frame = data.groupby([x, y], observed=True).size().rename("Records").reset_index()
            frame["Share"] = frame.Records / frame.groupby(x).Records.transform("sum")
            top = frame.groupby(y).Records.sum().nlargest(12).index
            chart = alt.Chart(frame[frame[y].isin(top)]).mark_line(point=True).encode(
                x=horizontal, y=alt.Y("Share:Q", title=settings.get("ylabel") or "Share of valid observations", axis=alt.Axis(format="%")),
                color=alt.Color(field=y, type="nominal", scale=palette), tooltip=[x, y, "Records:Q", "Share:Q"],
            )
        else:
            frame = data[x].dropna().value_counts().rename("Records").rename_axis(x).reset_index()
            chart = alt.Chart(frame).mark_line(point=True, color="#58D6B9").encode(
                x=horizontal, y=alt.Y("Records:Q", title=settings.get("ylabel") or "Observations"),
            )
    else:
        if kind != "Frequency bars" and x == y:
            raise ValueError("Choose two different categorical variables.")
        fields = [x] if kind == "Frequency bars" else [x, y]
        frame = data.groupby(fields, observed=True).size().rename("Records").reset_index()
        if kind == "Proportional bars":
            frame["Share"] = frame["Records"] / frame.groupby(x)["Records"].transform("sum")
        for field in fields:
            top = frame.groupby(field)["Records"].sum().nlargest(15).index
            frame = frame[frame[field].isin(top)]
        chart = alt.Chart(frame)
        x_axis = alt.X(**axis(x, "nominal", "xlabel", sort=settings["order"]))
        if kind == "Contingency heatmap":
            chart = chart.mark_rect().encode(x=x_axis, y=alt.Y(**axis(y, "nominal", "ylabel")),
                                           color=alt.Color("Records:Q", scale=palette), tooltip=[x, y, "Records:Q"])
        else:
            count = "Share" if kind == "Proportional bars" else "Records"
            options = {"x": x_axis, "y": alt.Y(field=count, type="quantitative", title=settings.get("ylabel") or count, stack="zero")}
            if y and kind != "Frequency bars":
                options["color"] = alt.Color(field=y, type="nominal", scale=palette)
            chart = chart.mark_bar().encode(**options)
    width = min(settings["width"], 140) if kind == "Violin plot" else settings["width"]
    return chart.properties(title=settings["title"], width=width, height=settings["height"])
