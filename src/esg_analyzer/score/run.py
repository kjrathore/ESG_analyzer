"""Build mart tables: per-indicator risk, the composite index, and per-claim review flags."""

from __future__ import annotations

import pandas as pd

from esg_analyzer.config import load_yaml
from esg_analyzer.ingest.registry import load_registry
from esg_analyzer.score.indicators import compute_all
from esg_analyzer.store.db import connect

MART_SQL = """
CREATE OR REPLACE TABLE mart_indicators (
    firm_id VARCHAR, indicator VARCHAR, raw DOUBLE, risk DOUBLE, weight DOUBLE,
    support INTEGER, status VARCHAR, explanation VARCHAR,
    evidence_claims VARCHAR[], evidence_metrics VARCHAR[]);
CREATE OR REPLACE TABLE mart_index (
    firm_id VARCHAR, company_name VARCHAR, sector VARCHAR, report_title VARCHAR,
    gri DOUBLE, indicators_used INTEGER, sector_rank INTEGER, claims INTEGER, metrics INTEGER);
CREATE OR REPLACE TABLE mart_claim_flags (
    claim_id VARCHAR, firm_id VARCHAR, indicator VARCHAR, severity VARCHAR);
"""


def risk_from_raw(raw: float, lo: float, hi: float) -> float:
    return float(min(1.0, max(0.0, (raw - lo) / (hi - lo))))


def load_firm_frames(con, firm_id: str):
    claims = con.execute(
        """SELECT * FROM stg_claims WHERE firm_id = ? AND quote_verified IN ('exact', 'fuzzy')
           QUALIFY row_number() OVER (PARTITION BY lower(quote) ORDER BY page_no) = 1""",
        [firm_id],
    ).df()
    metrics = con.execute("SELECT * FROM stg_metrics WHERE firm_id = ?", [firm_id]).df()
    pages = con.execute(
        "SELECT page_no, text, n_numeric_tokens FROM raw_pages WHERE firm_id = ?", [firm_id]
    ).df()
    for col in ("scope_coverage", "vague_terms", "framing_flags"):
        claims[col] = claims[col].map(lambda v: list(v) if v is not None else [])
    for col in ("unit", "scope_detail", "label"):
        metrics[col] = metrics[col].fillna("")
    return claims, metrics, pages


def build_marts(db_path=None) -> pd.DataFrame:
    cfg = load_yaml("scoring")
    con = connect(db_path) if db_path else connect()
    con.execute(MART_SQL)
    firms = {e.firm_id: e for e in load_registry(in_scope_only=True)}
    extracted = [r[0] for r in con.execute("SELECT DISTINCT firm_id FROM stg_claims").fetchall()]
    ind_rows, idx_rows, flag_rows = [], [], []
    for fid in sorted(extracted):
        e = firms[fid]
        claims, metrics, pages = load_firm_frames(con, fid)
        num, den, used = 0.0, 0.0, 0
        for r in compute_all(claims, metrics, pages, e.sector):
            c = cfg["indicators"][r.indicator]
            if r.raw is None or r.support < cfg["min_support"]:
                risk, status = None, "insufficient"
            else:
                risk = (
                    r.rule_risk
                    if r.rule_risk is not None
                    else risk_from_raw(r.raw, c["lo"], c["hi"])
                )
                status = "ok"
                num, den, used = num + c["weight"] * risk, den + c["weight"], used + 1
            ind_rows.append(
                {
                    "firm_id": fid,
                    "indicator": r.indicator,
                    "raw": r.raw,
                    "risk": risk,
                    "weight": c["weight"],
                    "support": r.support,
                    "status": status,
                    "explanation": r.explanation,
                    "evidence_claims": r.evidence_claims,
                    "evidence_metrics": r.evidence_metrics,
                }
            )
            if risk and risk > 0:
                sev = cfg["severity"][r.indicator]
                flag_rows += [
                    {"claim_id": cid, "firm_id": fid, "indicator": r.indicator, "severity": sev}
                    for cid in r.evidence_claims
                ]
        idx_rows.append(
            {
                "firm_id": fid,
                "company_name": e.company_name,
                "sector": e.sector,
                "report_title": e.report_title,
                "gri": round(100 * num / den, 1) if den else None,
                "indicators_used": used,
                "sector_rank": None,
                "claims": len(claims),
                "metrics": len(metrics),
            }
        )

    ind, idx, flags = pd.DataFrame(ind_rows), pd.DataFrame(idx_rows), pd.DataFrame(flag_rows)
    if not idx.empty:
        idx["sector_rank"] = idx.groupby("sector").gri.rank(ascending=False, method="min")
    for table, df in (("mart_indicators", ind), ("mart_index", idx), ("mart_claim_flags", flags)):
        if not df.empty:
            con.execute(f"INSERT INTO {table} SELECT * FROM df")
    con.close()
    return idx
