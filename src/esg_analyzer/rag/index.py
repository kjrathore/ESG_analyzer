"""Vector index over stg_chunks (ChromaDB + local MiniLM embeddings).

Chunk IDs from DuckDB are reused as Chroma IDs, so indexing is incremental and
idempotent: only new chunks are embedded, and chunks that no longer exist in
DuckDB (e.g. after a re-parse) are removed from the index.
"""

from __future__ import annotations

from functools import lru_cache

from esg_analyzer.config import DATA_DIR
from esg_analyzer.store.db import connect

VECTOR_DIR = DATA_DIR / "vector_store"
COLLECTION = "esg_chunks"
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
BATCH = 128


@lru_cache(maxsize=1)
def _embedder():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(EMBED_MODEL)


def embed(texts: list[str]) -> list[list[float]]:
    return _embedder().encode(texts, batch_size=64, normalize_embeddings=True).tolist()


def collection():
    import chromadb

    client = chromadb.PersistentClient(path=str(VECTOR_DIR))
    return client.get_or_create_collection(
        COLLECTION, metadata={"hnsw:space": "cosine", "embed_model": EMBED_MODEL}
    )


def build_index() -> dict:
    con = connect(read_only=True)
    rows = con.execute(
        "SELECT chunk_id, firm_id, page_no, section, text FROM stg_chunks ORDER BY chunk_id"
    ).fetchall()
    con.close()
    col = collection()
    existing = set(col.get(include=[])["ids"])
    current = {r[0] for r in rows}

    stale = sorted(existing - current)
    for i in range(0, len(stale), 5000):
        col.delete(ids=stale[i : i + 5000])

    new = [r for r in rows if r[0] not in existing]
    for i in range(0, len(new), BATCH):
        batch = new[i : i + BATCH]
        col.add(
            ids=[r[0] for r in batch],
            embeddings=embed([r[4] for r in batch]),
            documents=[r[4] for r in batch],
            metadatas=[{"firm_id": r[1], "page_no": r[2], "section": r[3] or ""} for r in batch],
        )
    return {"added": len(new), "removed": len(stale), "total": col.count()}


def search(query: str, k: int = 5, firm_id: str | None = None) -> list[dict]:
    col = collection()
    res = col.query(
        query_embeddings=embed([query]),
        n_results=k,
        where={"firm_id": firm_id} if firm_id else None,
    )
    return [
        {"score": round(1 - dist, 3), **meta, "text": doc}
        for doc, meta, dist in zip(
            res["documents"][0], res["metadatas"][0], res["distances"][0], strict=True
        )
    ]
