import streamlit as st

import data

CLAIM_TYPES = [
    "TARGET",
    "ACHIEVEMENT",
    "COMMITMENT",
    "ASPIRATION",
    "METRIC_STATEMENT",
    "PRODUCT_CLAIM",
    "ASSURANCE",
]


def _claim_sample(seed: int = 42, per_firm: int = 25):
    """Fixed, stratified random sample of claims for labelling (same order every session)."""
    cl = data.claims()
    shuffled = cl.sample(frac=1, random_state=seed)
    return shuffled.groupby("firm_id").head(per_firm).reset_index(drop=True)


def _verify_tab():
    st.markdown(
        "Label a fixed random sample of extracted claims. These labels are the "
        "**gold set** that measures extraction precision and field accuracy "
        "(`uv run esg eval reviews`)."
    )
    st.caption(
        "Caveat: reviewing the model's output (rather than labelling pages blind) can "
        "anchor judgements; recall is estimated from the 'missed claims' counts."
    )
    sample = _claim_sample()
    done = data.read_csv(data.REVIEWS)
    done_ids = set(done.claim_id) if not done.empty else set()
    todo = sample[~sample.claim_id.isin(done_ids)]
    st.progress(
        len(done_ids & set(sample.claim_id)) / max(len(sample), 1),
        text=f"{len(done_ids & set(sample.claim_id))} of {len(sample)} reviewed",
    )
    if todo.empty:
        st.success("Sample complete. Run `uv run esg eval reviews`.")
        return
    r = todo.iloc[0]
    left, right = st.columns([1, 1.2])
    with left:
        st.markdown(f"**{r.firm_id}** · page {int(r.page_no)}")
        st.markdown(f"> {r.quote}")
        st.markdown(
            f"Model says: **{r.claim_type}** · topic {r.topic} · quantified **{r.quantified}**"
        )
        with st.form(f"rev_{r.claim_id}"):
            is_claim = st.radio(
                "Is this a genuine environmental claim?", ["yes", "no"], horizontal=True
            )
            type_ok = st.radio("Claim type correct?", ["yes", "no", "n/a"], horizontal=True)
            correct = st.selectbox("If not, correct type", ["", *CLAIM_TYPES])
            quant_ok = st.radio("'quantified' correct?", ["yes", "no", "n/a"], horizontal=True)
            page_ok = st.radio("Quote is on this page?", ["yes", "no"], horizontal=True)
            missed = st.number_input("Claims on this page the model missed", 0, 20, 0)
            note = st.text_input("Note (optional)")
            if st.form_submit_button("Save and next", type="primary"):
                data.append_csv(
                    data.REVIEWS,
                    {
                        "claim_id": r.claim_id,
                        "firm_id": r.firm_id,
                        "page_no": int(r.page_no),
                        "is_claim": is_claim,
                        "claim_type_ok": type_ok,
                        "correct_type": correct,
                        "quantified_ok": quant_ok,
                        "page_ok": page_ok,
                        "missed_claims": missed,
                        "note": note,
                    },
                )
                st.rerun()
    with right:
        png = data.render_page(r.firm_id, int(r.page_no), r.quote, zoom=1.3)
        if png:
            st.image(png, width="stretch")
        else:
            st.text(data.page_text(r.firm_id, int(r.page_no))[:2500])


def _flags_tab():
    st.markdown(
        "Confirm or dismiss risk flags. Agreement rates show which indicators a "
        "human analyst trusts."
    )
    cl = data.claims()
    flagged = cl[cl.flag_list.map(len) > 0].copy()
    done = data.read_csv(data.FLAG_REVIEWS)
    if not done.empty:
        agree = done.groupby("indicator").decision.apply(
            lambda s: (s == "confirm").sum() / max((s != "unsure").sum(), 1)
        )
        st.dataframe(agree.rename("confirm rate").reset_index(), hide_index=True)
        flagged = flagged[~flagged.claim_id.isin(done.claim_id)]
    sev = st.multiselect(
        "Severity", ["critical", "serious", "warning"], default=["critical", "serious"]
    )
    flagged = flagged[flagged.severity.isin(sev)]
    st.caption(f"{len(flagged)} flagged claims awaiting review")
    for _, r in flagged.head(10).iterrows():
        icon, _ = data.SEVERITY[r.severity]
        with st.container(border=True):
            st.markdown(
                f"{icon} **{r.severity}** · {r.firm_id} p.{int(r.page_no)} · "
                + ", ".join(data.INDICATOR_NAMES[f] for f in r.flag_list)
            )
            st.markdown(f"> {r.quote}")
            c1, c2, c3, c4 = st.columns([1, 1, 1, 3])
            note = c4.text_input(
                "Note",
                key=f"n_{r.claim_id}",
                label_visibility="collapsed",
                placeholder="note (optional)",
            )
            for col, decision in ((c1, "confirm"), (c2, "dismiss"), (c3, "unsure")):
                if col.button(decision.capitalize(), key=f"{decision}_{r.claim_id}"):
                    for ind in r.flag_list:
                        data.append_csv(
                            data.FLAG_REVIEWS,
                            {
                                "claim_id": r.claim_id,
                                "firm_id": r.firm_id,
                                "indicator": ind,
                                "decision": decision,
                                "note": note,
                            },
                        )
                    st.rerun()


def render():
    st.title("Review queue")
    t1, t2 = st.tabs(["Verify extracted claims (gold set)", "Confirm / dismiss flags"])
    with t1:
        _verify_tab()
    with t2:
        _flags_tab()
