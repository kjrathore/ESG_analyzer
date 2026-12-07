"""Evaluation: extraction stability, known-case validation, and human-review accuracy."""

from __future__ import annotations

import csv
import random
import re

import yaml

from esg_analyzer.config import PROJECT_ROOT
from esg_analyzer.store.db import connect

GOLD_DIR = PROJECT_ROOT / "eval" / "gold"
REVIEWS_PATH = GOLD_DIR / "claim_reviews.csv"
KNOWN_CASES = PROJECT_ROOT / "eval" / "known_cases.yaml"
TOKEN_RE = re.compile(r"[a-z0-9%.]+")


def _tokens(s: str) -> set[str]:
    return set(TOKEN_RE.findall(s.lower()))


def jaccard(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta | tb) if ta | tb else 0.0


def match_claims(a: list[dict], b: list[dict], threshold: float = 0.6) -> list[tuple[int, int]]:
    """Greedy one-to-one matching of two claim lists by quote token overlap."""
    pairs = sorted(
        ((jaccard(x["quote"], y["quote"]), i, j) for i, x in enumerate(a) for j, y in enumerate(b)),
        reverse=True,
    )
    used_a, used_b, out = set(), set(), []
    for score, i, j in pairs:
        if score < threshold:
            break
        if i not in used_a and j not in used_b:
            used_a.add(i), used_b.add(j), out.append((i, j))
    return out


def stability(n_batches: int = 8, seed: int = 7) -> dict:
    """Re-extract sampled cached batches with the cache bypassed and compare with the cache."""
    import json

    from langchain_core.prompts import ChatPromptTemplate

    from esg_analyzer.extract.prompts import SYSTEM, USER
    from esg_analyzer.extract.run import CACHE_DIR, Extraction, _call, make_batches
    from esg_analyzer.ingest.registry import load_registry
    from esg_analyzer.llm.client import get_chat_model

    entries = {e.firm_id: e for e in load_registry(in_scope_only=True)}
    con = connect(read_only=True)
    firms = [r[0] for r in con.execute("SELECT DISTINCT firm_id FROM stg_claims").fetchall()]
    candidates = []
    for f in firms:
        pages = con.execute(
            "SELECT page_no, text FROM raw_pages WHERE firm_id = ? ORDER BY 1", [f]
        ).fetchall()
        candidates += [(f, b) for b in make_batches(f, pages)]
    con.close()
    random.Random(seed).shuffle(candidates)

    from esg_analyzer.config import load_yaml
    from esg_analyzer.extract.run import _cache_key

    model = load_yaml("models")["extraction"]["model"]
    prompt = ChatPromptTemplate.from_messages([("system", SYSTEM), ("user", USER)])
    chain = prompt | get_chat_model("extraction").with_structured_output(
        Extraction, include_raw=True
    )
    matched = total_a = total_b = type_agree = 0
    done = 0
    for fid, b in candidates:
        e = entries[fid]
        vars_ = {
            "company": e.company_name,
            "sector": e.sector,
            "report_title": e.report_title,
            "pages": b.text,
        }
        path = CACHE_DIR / f"{_cache_key(model, json.dumps(vars_, sort_keys=True))}.json"
        if not path.exists():
            continue
        first = json.loads(path.read_text())["result"]["claims"]
        second, _ = _call(chain, vars_)
        second = second["claims"]
        pairs = match_claims(first, second)
        matched += len(pairs)
        total_a += len(first)
        total_b += len(second)
        type_agree += sum(first[i]["claim_type"] == second[j]["claim_type"] for i, j in pairs)
        done += 1
        if done >= n_batches:
            break
    union = total_a + total_b - matched
    return {
        "batches": done,
        "claims_run1": total_a,
        "claims_run2": total_b,
        "claim_set_agreement": round(matched / union, 3) if union else None,
        "claim_type_agreement": round(type_agree / matched, 3) if matched else None,
    }


def known_cases(db_path=None) -> list[dict]:
    cases = yaml.safe_load(KNOWN_CASES.read_text())["cases"]
    con = connect(db_path, read_only=True) if db_path else connect(read_only=True)
    out = []
    for c in cases:
        row = con.execute(
            "SELECT raw, risk, status FROM mart_indicators WHERE firm_id = ? AND indicator = ?",
            [c["firm_id"], c["indicator"]],
        ).fetchone()
        if row is None:
            result = "not_scored"
        else:
            raw, risk, status = row
            field, op, val = c["expect"].split()
            x = {"raw": raw, "risk": risk}[field]
            if x is None:
                result = "insufficient"
            else:
                ok = {">=": x >= float(val), "<=": x <= float(val), ">": x > float(val)}[op]
                result = "pass" if ok else "fail"
        out.append(
            {
                **c,
                "result": result,
                "observed": None if row is None else {"raw": row[0], "risk": row[1]},
            }
        )
    con.close()
    return out


def review_accuracy() -> dict | None:
    """Precision and per-field accuracy from human claim reviews made in the dashboard."""
    if not REVIEWS_PATH.exists():
        return None
    with REVIEWS_PATH.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    latest = {r["claim_id"]: r for r in rows}  # last review of a claim wins
    if not latest:
        return None
    reviews = list(latest.values())
    valid = [r for r in reviews if r["is_claim"] == "yes"]
    res = {"reviewed": len(reviews), "precision": round(len(valid) / len(reviews), 3)}
    for fld in ("claim_type_ok", "quantified_ok", "page_ok"):
        judged = [r for r in valid if r.get(fld) in ("yes", "no")]
        if judged:
            res[fld.replace("_ok", "_accuracy")] = round(
                sum(r[fld] == "yes" for r in judged) / len(judged), 3
            )
    missed = sum(int(r.get("missed_claims") or 0) for r in reviews)
    res["missed_claims_reported"] = missed
    res["recall_estimate"] = round(len(valid) / (len(valid) + missed), 3) if valid else None
    return res
