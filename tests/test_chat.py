from esg_analyzer.rag import chat
from esg_analyzer.rag.hybrid import rrf


def test_citations_must_point_to_retrieved_pages():
    sources = [{"firm_id": "microsoft", "page_no": 5}, {"firm_id": "microsoft", "page_no": 12}]
    ok = chat._check_citations({"sources": sources, "answer": "Up 23.4% [microsoft p.5]."})
    assert ok["citations_ok"] and ok["bad_citations"] == []
    bad = chat._check_citations({"sources": sources, "answer": "Claim [microsoft p.40]."})
    assert not bad["citations_ok"] and bad["bad_citations"] == ["microsoft p.40"]
    none = chat._check_citations({"sources": sources, "answer": "No citation at all."})
    assert not none["citations_ok"]


def test_refuses_without_enough_sources():
    assert chat._route({"sources": [{}]}) == "refuse"
    assert chat._route({"sources": [{}, {}]}) == "generate"


def test_rrf_rewards_agreement_between_rankers():
    fused = dict(rrf([["a", "b", "c"], ["b", "x", "a"]]))
    assert fused["b"] > fused["c"] and fused["a"] > fused["x"]
