"""ESG Greenwashing Risk Analyzer (Streamlit). Run: uv run streamlit run app/streamlit_app.py"""

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))  # allow `import data`, `import views`

from views import ask, claims, company, compare, methodology, metrics, overview, review  # noqa: E402

st.set_page_config(page_title="ESG Greenwashing Risk Analyzer", page_icon="🌿", layout="wide")

pages = {
    "Analyse": [
        st.Page(
            overview.render,
            title="Overview",
            icon=":material/dashboard:",
            url_path="overview",
            default=True,
        ),
        st.Page(
            company.render,
            title="Company drill-down",
            icon=":material/apartment:",
            url_path="company",
        ),
        st.Page(claims.render, title="Claim explorer", icon=":material/search:", url_path="claims"),
        st.Page(
            metrics.render,
            title="Metrics & trends",
            icon=":material/show_chart:",
            url_path="metrics",
        ),
        st.Page(
            compare.render,
            title="Peer compare",
            icon=":material/compare_arrows:",
            url_path="compare",
        ),
        st.Page(ask.render, title="Ask the report", icon=":material/forum:", url_path="ask"),
    ],
    "Review": [
        st.Page(
            review.render, title="Review queue", icon=":material/fact_check:", url_path="review"
        ),
        st.Page(
            methodology.render, title="Methodology", icon=":material/info:", url_path="methodology"
        ),
    ],
}
st.sidebar.caption("Risk signals for human review, not verdicts.")
st.navigation(pages).run()
