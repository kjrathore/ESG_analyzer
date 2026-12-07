"""'Ask the report': cited question answering over the indexed reports (LangGraph).

Graph: retrieve -> (enough evidence?) -> generate -> check_citations
                               \\-> refuse
Answers may only use retrieved passages and must cite them as [firm p.N]; citations
that point outside the retrieved set are reported, so unsupported answers are visible.
"""

from __future__ import annotations

import re
from typing import TypedDict

from esg_analyzer.rag.hybrid import hybrid_search

MIN_SOURCES = 2
CITE_RE = re.compile(r"\[([a-z0-9_]+) p\.?\s?(\d+)\]", re.I)

SYSTEM = """You answer questions about corporate sustainability reports using ONLY the \
numbered sources provided. Rules:
- Every factual sentence ends with a citation in the form [firm_id p.N], e.g. [microsoft p.5].
- If the sources do not contain the answer, say so plainly. Do not use outside knowledge.
- Quote figures exactly as written, with their units and years.
- Be neutral: describe what the report says; do not accuse the company of greenwashing."""


class ChatState(TypedDict, total=False):
    question: str
    firm_id: str | None
    sources: list[dict]
    answer: str
    citations_ok: bool
    bad_citations: list[str]
    refused: bool


def _retrieve(state: ChatState) -> ChatState:
    return {"sources": hybrid_search(state["question"], k=6, firm_id=state.get("firm_id"))}


def _route(state: ChatState) -> str:
    return "generate" if len(state["sources"]) >= MIN_SOURCES else "refuse"


def _refuse(state: ChatState) -> ChatState:
    return {
        "answer": "I couldn't find enough evidence in the indexed reports to answer that.",
        "refused": True,
        "citations_ok": True,
        "bad_citations": [],
    }


def _generate(state: ChatState) -> ChatState:
    from esg_analyzer.llm.client import get_chat_model

    blocks = "\n\n".join(
        f"[{s['firm_id']} p.{s['page_no']}] ({s['section']})\n{s['text']}" for s in state["sources"]
    )
    llm = get_chat_model("chat")
    msg = llm.invoke(
        [("system", SYSTEM), ("user", f"Sources:\n{blocks}\n\nQuestion: {state['question']}")]
    )
    text = (
        msg.content
        if isinstance(msg.content, str)
        else "".join(p.get("text", "") for p in msg.content if isinstance(p, dict))
    )
    return {"answer": text, "refused": False}


def _check_citations(state: ChatState) -> ChatState:
    allowed = {(s["firm_id"], int(s["page_no"])) for s in state["sources"]}
    cited = {(f.lower(), int(p)) for f, p in CITE_RE.findall(state["answer"])}
    bad = sorted(f"{f} p.{p}" for f, p in cited - allowed)
    return {"citations_ok": bool(cited) and not bad, "bad_citations": bad}


def build_graph():
    from langgraph.graph import END, START, StateGraph

    g = StateGraph(ChatState)
    g.add_node("retrieve", _retrieve)
    g.add_node("generate", _generate)
    g.add_node("refuse", _refuse)
    g.add_node("check_citations", _check_citations)
    g.add_edge(START, "retrieve")
    g.add_conditional_edges("retrieve", _route, {"generate": "generate", "refuse": "refuse"})
    g.add_edge("generate", "check_citations")
    g.add_edge("check_citations", END)
    g.add_edge("refuse", END)
    return g.compile()


def ask(question: str, firm_id: str | None = None) -> ChatState:
    return build_graph().invoke({"question": question, "firm_id": firm_id})
