import json

import streamlit as st

import data


def render():
    st.title("Methodology")
    md = data.ROOT / "docs" / "METHODOLOGY.md"
    if md.exists():
        st.markdown(md.read_text())
    st.subheader("Evaluation results")
    res = data.ROOT / "eval" / "results.json"
    if res.exists():
        st.json(json.loads(res.read_text()))
    else:
        st.info("Run `uv run esg eval all` to generate results.")
    st.subheader("Current indicator thresholds")
    st.json(data.scoring_config())
