import streamlit as st

import data


def render():
    st.title("Claim explorer")
    st.caption("All verified claims across reports. Filter, search and compare how companies talk.")
    cl = data.claims().merge(data.index()[["firm_id", "company_name", "sector"]], on="firm_id")
    q = st.text_input("Search claim text", placeholder="e.g. net zero, carbon neutral, recycled")
    c1, c2, c3, c4 = st.columns(4)
    firms = c1.multiselect("Company", sorted(cl.company_name.unique()))
    types = c2.multiselect("Claim type", sorted(cl.claim_type.unique()))
    topics = c3.multiselect("Topic", sorted(cl.topic.unique()))
    flag = c4.multiselect("Flag", list(data.INDICATOR_NAMES.values()))
    v = cl
    if q:
        v = v[v.quote.str.contains(q, case=False, regex=False)]
    if firms:
        v = v[v.company_name.isin(firms)]
    if types:
        v = v[v.claim_type.isin(types)]
    if topics:
        v = v[v.topic.isin(topics)]
    if flag:
        keys = {k for k, n in data.INDICATOR_NAMES.items() if n in flag}
        v = v[v.flag_list.map(lambda f: bool(set(f) & keys))]
    v = v.assign(
        vague=v.vague_terms.map(", ".join),
        framing=v.framing_flags.map(", ".join),
        flagged_by=v.flag_list.map(lambda f: ", ".join(data.INDICATOR_NAMES[x] for x in f)),
    )
    st.caption(f"{len(v):,} claims")
    st.dataframe(
        v[
            [
                "company_name",
                "page_no",
                "claim_type",
                "topic",
                "quantified",
                "quote",
                "vague",
                "framing",
                "flagged_by",
            ]
        ],
        hide_index=True,
        width="stretch",
        height=560,
        column_config={
            "quote": st.column_config.TextColumn("Claim", width="large"),
            "page_no": st.column_config.NumberColumn("Page"),
        },
    )
    st.download_button(
        "Download CSV", v.drop(columns=["flag_list"]).to_csv(index=False), "claims.csv", "text/csv"
    )
