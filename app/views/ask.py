import streamlit as st

import data


@st.cache_resource
def graph():
    from esg_analyzer.rag.chat import build_graph

    return build_graph()


def render():
    st.title("Ask the report")
    st.caption(
        "Answers come only from the reports, with page citations. Uses Gemini "
        "(free tier): each question is one API call."
    )
    idx = data.index()
    scope = st.selectbox("Search in", ["All reports", *idx.company_name.tolist()])
    firm_id = (
        None if scope == "All reports" else idx.set_index("company_name").loc[scope, "firm_id"]
    )
    if "chat" not in st.session_state:
        st.session_state.chat = []
    for turn in st.session_state.chat:
        with st.chat_message(turn["role"]):
            st.markdown(turn["content"])
    q = st.chat_input("e.g. What share of this company's emissions is Scope 3?")
    if not q:
        return
    st.session_state.chat.append({"role": "user", "content": q})
    with st.chat_message("user"):
        st.markdown(q)
    with st.chat_message("assistant"):
        with st.spinner("Searching the reports…"):
            try:
                out = graph().invoke({"question": q, "firm_id": firm_id})
            except Exception as e:  # quota / network
                st.error(f"Could not answer: {type(e).__name__}: {str(e)[:200]}")
                return
        st.markdown(out["answer"])
        if not out.get("refused"):
            if out["citations_ok"]:
                st.caption("✓ All citations point to retrieved pages.")
            else:
                st.caption(
                    "⚠ Citation check: "
                    + (", ".join(out["bad_citations"]) or "no citations found")
                    + ". Treat this answer with care."
                )
            with st.expander("Sources"):
                for s in out["sources"]:
                    st.markdown(f"**{s['firm_id']} p.{s['page_no']}** · {s['section']}")
                    st.text(s["text"][:600])
        st.session_state.chat.append({"role": "assistant", "content": out["answer"]})
