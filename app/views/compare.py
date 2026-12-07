import altair as alt
import streamlit as st

import data


def render():
    st.title("Peer compare")
    st.caption("Indicators side by side. Same-sector comparisons are the fair ones.")
    idx = data.index()
    default = idx.sort_values(["sector", "company_name"]).company_name.tolist()[:2]
    pick = st.multiselect(
        "Companies (2–3)", idx.company_name.tolist(), default=default, max_selections=3
    )
    if len(pick) < 2:
        st.info("Choose at least two companies.")
        return
    sel = idx[idx.company_name.isin(pick)]
    ind = data.indicators().merge(sel[["firm_id", "company_name"]], on="firm_id")
    cols = st.columns(len(sel))
    for col, (_, r) in zip(cols, sel.iterrows(), strict=True):
        col.metric(r.company_name, f"{r.gri:.0f}", f"{r.sector}", delta_color="off")
    palette = ["#257de0", "#f47230", "#00b894"]  # categorical slots 1-3 (validated all-pairs)
    chart = (
        alt.Chart(ind)
        .mark_bar(cornerRadiusEnd=3, height=9)
        .encode(
            x=alt.X("risk:Q", title="Risk (0–1)", scale=alt.Scale(domain=[0, 1])),
            y=alt.Y("company_name:N", title=None, axis=None),
            row=alt.Row(
                "name:N",
                sort=list(data.INDICATOR_NAMES.values()),
                title=None,
                header=alt.Header(labelAngle=0, labelAlign="left"),
            ),
            color=alt.Color(
                "company_name:N",
                scale=alt.Scale(domain=pick, range=palette[: len(pick)]),
                legend=alt.Legend(orient="top", title=None),
            ),
            tooltip=[
                "company_name",
                "name",
                alt.Tooltip("risk:Q", format=".2f"),
                "status",
                "explanation",
            ],
        )
    )
    st.altair_chart(chart.properties(width=560), width="content")

    st.subheader("Targets side by side")
    cl = data.claims().merge(sel[["firm_id", "company_name"]], on="firm_id")
    t = cl[(cl.claim_type == "TARGET") & (cl.topic == "emissions")]
    cols = st.columns(len(sel))
    for col, name in zip(cols, sel.company_name, strict=True):
        col.markdown(f"**{name}**")
        for _, r in t[t.company_name == name].head(8).iterrows():
            col.markdown(f"- {r.quote} *(p. {int(r.page_no)})*")
