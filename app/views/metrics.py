import altair as alt
import streamlit as st

import data
from esg_analyzer.score.indicators import _signed_change, _trend_rows, reduction_mentions


def render():
    st.title("Metrics & trends")
    st.caption(
        "Figures extracted from the reports. Percent changes are signed and tied to the "
        "report's own baseline year."
    )
    m = data.metrics().merge(data.index()[["firm_id", "company_name", "sector"]], on="firm_id")
    # same filters the scorer uses: absolute emissions only (no intensities, targets, $)
    ch = _trend_rows(m)
    ch = ch[ch.basis == "change_pct"]
    if not ch.empty:
        st.subheader("Reported emissions change vs. each company's baseline")
        # same sign correction the scorer uses: '62% reduction' sometimes arrives as +62
        cl = data.claims()
        red = {f: reduction_mentions(g) for f, g in cl.groupby("firm_id")}
        ch = ch.assign(
            value=[_signed_change(r, red.get(r.firm_id, set())) for _, r in ch.iterrows()]
        )
        # the report's own wording, so a sub-category ("data center energy") is not
        # mistaken for the company total
        ch = ch.drop_duplicates(["company_name", "label", "change_baseline_year"])
        ch = ch.assign(
            line=ch.label.str.slice(0, 55)
            + " (vs "
            + ch.change_baseline_year.astype("Int64").astype(str)
            + ", p."
            + ch.page_no.astype(str)
            + ")"
        )
        chart = (
            alt.Chart(ch)
            .mark_bar(cornerRadius=3, height=12)
            .encode(
                x=alt.X("value:Q", title="% change (positive = increase)"),
                y=alt.Y("line:N", title=None, axis=alt.Axis(labelLimit=420)),
                row=alt.Row(
                    "company_name:N",
                    title=None,
                    header=alt.Header(labelAngle=0, labelAlign="left", labelFontWeight="bold"),
                ),
                color=alt.condition("datum.value > 0", alt.value("#dc3c3d"), alt.value("#1757ac")),
                tooltip=[
                    "company_name",
                    "label",
                    "metric",
                    "value",
                    "page_no",
                    "change_baseline_year",
                ],
            )
        )
        chart = chart.properties(width=520).resolve_scale(y="independent")
        st.altair_chart(chart, width="content")
        st.caption(
            "Red = increase, blue = decrease. Each bar is a figure the report itself states, "
            "in its own words; intensities and targets are excluded, as in the risk index."
        )

    st.subheader("All extracted metrics")
    c1, c2, c3 = st.columns(3)
    firms = c1.multiselect("Company", sorted(m.company_name.unique()))
    names = c2.multiselect("Metric", sorted(m.metric.unique()))
    basis = c3.multiselect("Basis", sorted(m.basis.unique()))
    v = m
    if firms:
        v = v[v.company_name.isin(firms)]
    if names:
        v = v[v.metric.isin(names)]
    if basis:
        v = v[v.basis.isin(basis)]
    st.dataframe(
        v[
            [
                "company_name",
                "page_no",
                "metric",
                "label",
                "year",
                "value",
                "unit",
                "basis",
                "change_baseline_year",
                "scope_detail",
            ]
        ],
        hide_index=True,
        width="stretch",
        height=480,
    )
