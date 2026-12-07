import altair as alt
import streamlit as st

import data


def render():
    st.title("Portfolio overview")
    st.caption(
        "Greenwashing **risk signals** across FY2024 sustainability reports. Every score "
        "traces back to quoted claims and report pages."
    )
    idx, ind, cfg = data.index(), data.indicators(), data.scoring_config()
    if idx.empty:
        st.warning("No scores yet. Run `uv run esg extract` then `uv run esg score`.")
        return

    # --- weight sliders (live re-ranking) ---
    with st.sidebar.expander("Index weights", expanded=False):
        st.caption("Drag to re-weight; the ranking updates live. Defaults: configs/scoring.yaml")
        weights = {}
        for key, c in cfg["indicators"].items():
            weights[key] = st.slider(
                data.INDICATOR_NAMES[key], 0.0, 0.3, float(c["weight"]), 0.01, key=f"w_{key}"
            )
    gri = data.recompute_gri(ind, weights)
    view = idx.drop(columns="gri").merge(gri, on="firm_id")

    # --- KPI tiles ---
    s = data.pipeline_stats()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Reports analysed", int(s["reports"]), f"{int(s['pages'])} pages", delta_color="off")
    c2.metric(
        "Verified claims",
        f"{int(s['claims']):,}",
        f"{s['claims'] / max(s['claims_all'], 1):.0%} of quotes matched the PDF",
        delta_color="off",
    )
    c3.metric("Claims flagged for review", f"{int(s['flagged']):,}")
    c4.metric(
        "Metrics extracted",
        f"{int(s['metrics']):,}",
        f"{(s['tok_in'] + s['tok_out']) / 1e6:.2f}M LLM tokens used",
        delta_color="off",
    )

    left, right = st.columns([1.1, 1])
    sector_scale = alt.Scale(
        domain=list(data.SECTOR_COLORS), range=list(data.SECTOR_COLORS.values())
    )
    rank = list(view.sort_values("gri", ascending=False).company_name)
    with left:
        st.subheader("Greenwashing Risk Index")
        st.caption(
            "0 = low risk, 100 = high. Weighted mean of the indicators with enough evidence."
        )
        bars = (
            alt.Chart(view)
            .mark_bar(cornerRadiusEnd=4)
            .encode(
                x=alt.X("gri:Q", title="Risk index", scale=alt.Scale(domain=[0, 100])),
                y=alt.Y("company_name:N", sort=rank, title=None),
                color=alt.Color(
                    "sector:N",
                    scale=sector_scale,
                    legend=alt.Legend(orient="bottom", title=None, columns=3),
                ),
                tooltip=[
                    "company_name",
                    "sector",
                    alt.Tooltip("gri:Q", format=".1f"),
                    "indicators_used",
                    "claims",
                    "metrics",
                ],
            )
        )
        labels = bars.mark_text(align="left", dx=4, color="#191919").encode(
            text=alt.Text("gri:Q", format=".0f"), color=alt.value("#191919")
        )
        st.altair_chart(bars + labels, width="stretch", height=42 * len(view) + 90)
    with right:
        st.subheader("Indicator heatmap")
        st.caption(
            "Risk per indicator (0–1). Grey = not enough evidence to score. "
            "Hover a cell for the indicator name and why it scored."
        )
        h = ind.merge(idx[["firm_id", "company_name"]], on="firm_id")
        h["code"] = h.indicator.str.split("_").str[0]
        order = [k.split("_")[0] for k in data.INDICATOR_NAMES]
        base = alt.Chart(h).encode(
            x=alt.X("code:N", sort=order, title=None, axis=alt.Axis(labelAngle=0, orient="top")),
            y=alt.Y("company_name:N", sort=rank, title=None),
            tooltip=[
                "company_name",
                "name",
                alt.Tooltip("risk:Q", format=".2f"),
                alt.Tooltip("raw:Q", format=".3f"),
                "support",
                "status",
                "explanation",
            ],
        )
        # grey underlay = "not enough evidence"; Vega-Lite drops null colours on the top layer
        grey = base.mark_rect(stroke="white", strokeWidth=2, cornerRadius=3, color="#e6e6e6")
        scored = base.mark_rect(stroke="white", strokeWidth=2, cornerRadius=3).encode(
            color=alt.Color(
                "risk:Q",
                scale=alt.Scale(domain=[0, 1], range=data.SEQ_BLUE),
                legend=alt.Legend(title="Risk (0–1)", orient="bottom"),
            )
        )
        cells = grey + scored
        st.altair_chart(cells, width="stretch", height=42 * len(view) + 200)

    st.subheader("Top flags needing review")
    cl = data.claims()
    top = cl[cl.severity.isin(["critical", "serious"])].copy()
    top["sev_rank"] = top.severity.map({"critical": 0, "serious": 1})
    top = top.merge(idx[["firm_id", "company_name"]], on="firm_id").sort_values(
        ["sev_rank", "firm_id"]
    )
    top["signal"] = top.apply(
        lambda r: (
            f"{data.SEVERITY[r.severity][0]} {r.severity} · "
            + ", ".join(data.INDICATOR_NAMES[f].split(" ", 1)[1] for f in r.flag_list)
        ),
        axis=1,
    )
    st.dataframe(
        top[["company_name", "signal", "quote", "page_no", "claim_type"]].head(25),
        hide_index=True,
        width="stretch",
        column_config={
            "page_no": st.column_config.NumberColumn("Page"),
            "quote": st.column_config.TextColumn("Claim", width="large"),
        },
    )
    st.caption(
        "Open **Review queue** to confirm or dismiss flags; **Company drill-down** shows "
        "each claim on its PDF page."
    )
