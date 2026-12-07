import altair as alt
import streamlit as st

import data


def firm_picker(key: str, label: str = "Company"):
    idx = data.index()
    names = dict(zip(idx.company_name, idx.firm_id, strict=True))
    choice = st.selectbox(label, list(names), key=key)
    return names[choice], idx[idx.firm_id == names[choice]].iloc[0]


def show_claim(firm_id: str, row) -> None:
    st.markdown(
        f"**p. {int(row.page_no)}** · {row.claim_type} · {row.topic} · quote match: "
        f"`{row.quote_verified}`"
    )
    st.markdown(f"> {row.quote}")
    if len(row.flag_list):
        st.markdown("Flags: " + ", ".join(data.INDICATOR_NAMES[f] for f in row.flag_list))
    png = data.render_page(firm_id, int(row.page_no), row.quote)
    if png:
        st.image(
            png,
            caption=f"Source PDF page {int(row.page_no)} (quote highlighted)",
            width="stretch",
        )
    else:
        st.info("PDF not available locally; showing extracted page text.")
        st.text(data.page_text(firm_id, int(row.page_no))[:3000])


def render():
    st.title("Company drill-down")
    firm_id, info = firm_picker("company_firm")
    reg = data.registry().set_index("firm_id").loc[firm_id]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Risk index", f"{info.gri:.0f} / 100")
    c2.metric(
        "Rank in sector",
        f"{int(info.sector_rank)} of {int((data.index().sector == info.sector).sum())}",
    )
    c3.metric("Verified claims", int(info.claims))
    c4.metric("Metrics", int(info.metrics))
    if data.ANONYMISE:
        sector = info.sector.replace("ConsumerGoods", "Consumer goods")
        st.caption(f"{sector} · company name hidden (anonymised view)")
    else:
        st.caption(f"{info.report_title} · {info.sector} · [original report]({reg.report_url})")

    ind = data.indicators().query("firm_id == @firm_id").copy()
    ind["risk_shown"] = ind.risk.fillna(0)
    ind["label"] = ind.apply(
        lambda r: "insufficient evidence" if r.status != "ok" else f"{r.risk:.2f}", axis=1
    )
    order = list(data.INDICATOR_NAMES.values())
    chart = (
        alt.Chart(ind)
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            x=alt.X("risk_shown:Q", title="Risk (0–1)", scale=alt.Scale(domain=[0, 1])),
            y=alt.Y("name:N", sort=order, title=None),
            color=alt.condition("datum.status == 'ok'", alt.value("#1b64be"), alt.value("#d9d9d9")),
            tooltip=["name", "label", alt.Tooltip("raw:Q", format=".3f"), "support", "explanation"],
        )
    )
    text = chart.mark_text(align="left", dx=4, color="#666").encode(text="label:N")
    st.altair_chart(chart + text, width="stretch", height=340)

    with st.expander("Why each indicator scored what it did", expanded=False):
        for _, r in ind.iterrows():
            st.markdown(f"**{r['name']}** — {r.label}  \n{r.explanation}")

    st.subheader("Claims")
    cl = data.claims(firm_id)
    f1, f2, f3 = st.columns(3)
    types = f1.multiselect("Claim type", sorted(cl.claim_type.unique()))
    topics = f2.multiselect("Topic", sorted(cl.topic.unique()))
    flagged_only = f3.toggle("Flagged claims only", value=True)
    view = cl
    if types:
        view = view[view.claim_type.isin(types)]
    if topics:
        view = view[view.topic.isin(topics)]
    if flagged_only:
        view = view[view.flag_list.map(len) > 0]
    view = view.reset_index(drop=True)
    st.caption(f"{len(view)} claims. Select a row to see it on the PDF page.")
    ev = st.dataframe(
        view[["page_no", "claim_type", "topic", "severity", "quote"]],
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        column_config={
            "quote": st.column_config.TextColumn("Claim", width="large"),
            "page_no": st.column_config.NumberColumn("Page"),
        },
    )
    rows = ev.selection.rows
    if rows:
        show_claim(firm_id, view.iloc[rows[0]])
