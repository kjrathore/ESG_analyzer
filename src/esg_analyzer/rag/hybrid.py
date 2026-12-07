"""Hybrid retrieval: DuckDB full-text (BM25) + Chroma embeddings, fused with
reciprocal rank fusion (RRF). BM25 catches exact domain terms ("financed
emissions", "Category 15") that a small embedding model misses; embeddings catch
paraphrases. RRF needs no score calibration between the two.
"""

from __future__ import annotations

from esg_analyzer.config import DUCKDB_PATH
from esg_analyzer.store.db import connect

RRF_K = 60
CANDIDATES = 30


def build_fts(db_path=DUCKDB_PATH) -> int:
    con = connect(db_path)
    con.execute("INSTALL fts; LOAD fts;")
    con.execute(
        "PRAGMA create_fts_index('stg_chunks', 'chunk_id', 'text', "
        "stemmer='english', stopwords='english', overwrite=1)"
    )
    n = con.execute("SELECT count(*) FROM stg_chunks").fetchone()[0]
    con.close()
    return n


def bm25(query: str, k: int = CANDIDATES, firm_id: str | None = None, con=None) -> list[str]:
    own = con is None
    con = con or connect(read_only=True)
    con.execute("LOAD fts;")
    sql = """
        SELECT chunk_id FROM (
            SELECT chunk_id, firm_id, fts_main_stg_chunks.match_bm25(chunk_id, ?) AS s
            FROM stg_chunks)
        WHERE s IS NOT NULL {firm}
        ORDER BY s DESC LIMIT ?"""
    params = [query]
    if firm_id:
        sql, params = sql.format(firm="AND firm_id = ?"), [*params, firm_id]
    else:
        sql = sql.format(firm="")
    ids = [r[0] for r in con.execute(sql, [*params, k]).fetchall()]
    if own:
        con.close()
    return ids


def rrf(rankings: list[list[str]], k: int = RRF_K) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, cid in enumerate(ranking):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores.items(), key=lambda x: -x[1])


def hybrid_search(query: str, k: int = 5, firm_id: str | None = None) -> list[dict]:
    from esg_analyzer.rag.index import collection, embed

    res = collection().query(
        query_embeddings=embed([query]),
        n_results=CANDIDATES,
        where={"firm_id": firm_id} if firm_id else None,
        include=[],
    )
    vec_ids = res["ids"][0]
    con = connect(read_only=True)
    fused = rrf([bm25(query, firm_id=firm_id, con=con), vec_ids])[:k]
    if not fused:
        con.close()
        return []
    ids = [cid for cid, _ in fused]
    rows = con.execute(
        "SELECT chunk_id, firm_id, page_no, section, text FROM stg_chunks "
        "WHERE chunk_id IN (SELECT unnest(?))",
        [ids],
    ).fetchall()
    con.close()
    by_id = {r[0]: r for r in rows}
    return [
        {
            "chunk_id": cid,
            "score": round(s, 4),
            "firm_id": by_id[cid][1],
            "page_no": by_id[cid][2],
            "section": by_id[cid][3],
            "text": by_id[cid][4],
        }
        for cid, s in fused
        if cid in by_id
    ]
