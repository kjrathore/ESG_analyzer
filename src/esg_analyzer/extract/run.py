"""Claim and metric extraction with Gemini.

- Pages are grouped into batches of ~BATCH_CHARS so the free tier needs ~150 calls,
  not one per chunk.
- Every response is cached on disk by hash(prompt version, model, batch text): re-runs
  are free, and a quota stop resumes where it left off.
- Quotes are checked against the page text; unverifiable quotes are kept but marked,
  so hallucinated claims are visible rather than silently trusted.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass

from esg_analyzer.config import DATA_DIR, load_yaml
from esg_analyzer.extract.prompts import PROMPT_VERSION, SYSTEM, USER
from esg_analyzer.extract.schemas import Extraction
from esg_analyzer.ingest.registry import ReportEntry
from esg_analyzer.store.db import connect

BATCH_CHARS = 9000
MIN_PAGE_CHARS = 150
CACHE_DIR = DATA_DIR / "cache" / "llm"
NORM_RE = re.compile(r"[^a-z0-9%.]+")


class QuotaExhausted(RuntimeError):
    pass


@dataclass
class Batch:
    firm_id: str
    pages: list[tuple[int, str]]

    @property
    def text(self) -> str:
        return "\n\n".join(f"=== PAGE {p} ===\n{t}" for p, t in self.pages)

    @property
    def page_label(self) -> str:
        return f"{self.pages[0][0]}-{self.pages[-1][0]}"


def make_batches(firm_id: str, pages: list[tuple[int, str]]) -> list[Batch]:
    batches, cur, size = [], [], 0
    for pno, text in pages:
        if len(text) < MIN_PAGE_CHARS:
            continue
        if cur and size + len(text) > BATCH_CHARS:
            batches.append(Batch(firm_id, cur))
            cur, size = [], 0
        cur.append((pno, text))
        size += len(text)
    if cur:
        batches.append(Batch(firm_id, cur))
    return batches


def _norm(s: str) -> str:
    return NORM_RE.sub(" ", s.lower()).strip()


def verify_quote(quote: str, page_text: str) -> str:
    """exact: normalised substring; fuzzy: >=85% of quote tokens appear in order-free match."""
    q, t = _norm(quote), _norm(page_text)
    if not q:
        return "no"
    if q in t:
        return "exact"
    q_tokens = q.split()
    t_tokens = set(t.split())
    overlap = sum(tok in t_tokens for tok in q_tokens) / len(q_tokens)
    return "fuzzy" if overlap >= 0.85 else "no"


def _cache_key(model: str, prompt_text: str) -> str:
    return hashlib.sha256(f"{PROMPT_VERSION}|{model}|{prompt_text}".encode()).hexdigest()


def _call(chain, prompt_vars: dict) -> tuple[dict, dict]:
    out = chain.invoke(prompt_vars)
    if out.get("parsing_error"):
        raise ValueError(f"parsing_error: {out['parsing_error']}")
    parsed: Extraction = out["parsed"]
    usage = getattr(out["raw"], "usage_metadata", None) or {}
    return parsed.model_dump(), {
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
    }


def _is_quota_error(e: Exception) -> bool:
    msg = str(e).lower()
    return "resource_exhausted" in msg or "quota" in msg or "429" in msg


def extract_firm(entry: ReportEntry, limit_batches: int | None = None, verbose=True) -> dict:
    from langchain_core.prompts import ChatPromptTemplate

    from esg_analyzer.llm.client import get_chat_model

    model = load_yaml("models")["extraction"]["model"]
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    con = connect()
    pages = con.execute(
        "SELECT page_no, text FROM raw_pages WHERE firm_id = ? ORDER BY page_no", [entry.firm_id]
    ).fetchall()
    page_text = dict(pages)
    batches = make_batches(entry.firm_id, pages)[:limit_batches]

    prompt = ChatPromptTemplate.from_messages([("system", SYSTEM), ("user", USER)])
    chain = None  # built lazily: a fully cached run needs no API key
    claims, metrics, log = [], [], []
    stopped = None

    for i, b in enumerate(batches, 1):
        vars_ = {
            "company": entry.company_name,
            "sector": entry.sector,
            "report_title": entry.report_title,
            "pages": b.text,
        }
        key = _cache_key(model, json.dumps(vars_, sort_keys=True))
        batch_id = key[:16]
        path = CACHE_DIR / f"{key}.json"
        t0 = time.time()
        row = {
            "firm_id": entry.firm_id,
            "batch_id": batch_id,
            "pages": b.page_label,
            "prompt_version": PROMPT_VERSION,
            "model": model,
        }
        if path.exists():
            cached = json.loads(path.read_text())
            result, usage = cached["result"], cached["usage"]
            row.update(cached=True, status="ok", error=None, **usage)
        else:
            if chain is None:
                chain = prompt | get_chat_model("extraction").with_structured_output(
                    Extraction, include_raw=True
                )
            try:
                result, usage = _call(chain, vars_)
            except Exception as e:  # keep going on bad batches; stop on quota
                row.update(
                    cached=False,
                    status="error",
                    error=str(e)[:500],
                    input_tokens=0,
                    output_tokens=0,
                    n_claims=0,
                    n_metrics=0,
                    seconds=round(time.time() - t0, 2),
                )
                log.append(row)
                if _is_quota_error(e):
                    stopped = "quota"
                    break
                if verbose:
                    print(f"  [{i}/{len(batches)}] pages {b.page_label}: ERROR {str(e)[:120]}")
                continue
            path.write_text(json.dumps({"result": result, "usage": usage, "pages": b.page_label}))
            row.update(cached=False, status="ok", error=None, **usage)

        valid_pages = {p for p, _ in b.pages}
        for c in result["claims"]:
            if c["page_no"] not in valid_pages:  # model cited a page outside the batch
                c["page_no"] = b.pages[0][0]
            cid = hashlib.sha1(f"{batch_id}|{c['page_no']}|{c['quote']}".encode()).hexdigest()[:16]
            claims.append(
                {
                    "claim_id": cid,
                    "firm_id": entry.firm_id,
                    "batch_id": batch_id,
                    "quote_verified": verify_quote(c["quote"], page_text.get(c["page_no"], "")),
                    "prompt_version": PROMPT_VERSION,
                    "model": model,
                    **c,
                }
            )
        for m in result["metrics"]:
            if m["page_no"] not in valid_pages:
                m["page_no"] = b.pages[0][0]
            mid = hashlib.sha1(
                f"{batch_id}|{m['page_no']}|{m['metric']}|{m['label']}|{m['year']}|{m['value']}".encode()
            ).hexdigest()[:16]
            metrics.append(
                {
                    "metric_id": mid,
                    "firm_id": entry.firm_id,
                    "batch_id": batch_id,
                    "prompt_version": PROMPT_VERSION,
                    "model": model,
                    **m,
                }
            )
        row.update(
            n_claims=len(result["claims"]),
            n_metrics=len(result["metrics"]),
            seconds=round(time.time() - t0, 2),
        )
        log.append(row)
        if verbose:
            tag = "cache" if row["cached"] else f"{row['input_tokens']}→{row['output_tokens']} tok"
            print(
                f"  [{i}/{len(batches)}] pages {b.page_label}: "
                f"{row['n_claims']} claims, {row['n_metrics']} metrics ({tag})"
            )

    _write(con, entry.firm_id, claims, metrics, log)
    con.close()
    return {
        "firm_id": entry.firm_id,
        "batches": len(batches),
        "claims": len(claims),
        "metrics": len(metrics),
        "errors": sum(r["status"] == "error" for r in log),
        "stopped": stopped,
    }


def _write(con, firm_id: str, claims: list[dict], metrics: list[dict], log: list[dict]) -> None:
    import pandas as pd

    con.execute("BEGIN")
    try:
        con.execute("DELETE FROM stg_claims WHERE firm_id = ?", [firm_id])
        con.execute("DELETE FROM stg_metrics WHERE firm_id = ?", [firm_id])
        for table, rows in (("stg_claims", claims), ("stg_metrics", metrics), ("extract_log", log)):
            if not rows:
                continue
            df = pd.DataFrame(rows).drop_duplicates(  # noqa: F841 (used in SQL)
                subset=[c for c in ("claim_id", "metric_id") if c in rows[0]] or None
            )
            cols = ", ".join(df.columns)
            con.execute(f"INSERT INTO {table} ({cols}) SELECT {cols} FROM df")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
