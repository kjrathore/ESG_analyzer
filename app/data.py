"""Read-only data access for the dashboard. All analysis is precomputed in DuckDB marts."""

from __future__ import annotations

import csv
import os
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st
import yaml

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "esg.duckdb"
RAW = ROOT / "data" / "raw_reports"
REVIEWS = ROOT / "eval" / "gold" / "claim_reviews.csv"
FLAG_REVIEWS = ROOT / "eval" / "gold" / "flag_reviews.csv"

# Categorical slots 1-5 of the validated reference palette, fixed per sector (never by rank).
SECTOR_COLORS = {
    "Technology": "#257de0",
    "Energy": "#f47230",
    "Financials": "#00b894",
    "Healthcare": "#f2a600",
    "ConsumerGoods": "#ee7fac",
}
SEQ_BLUE = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
SEVERITY = {"critical": ("▲", "#dc3c3d"), "serious": ("◆", "#f18a59"), "warning": ("●", "#fbb315")}
INDICATOR_NAMES = {
    "I1_vagueness": "I1 Vagueness",
    "I2_specificity_gap": "I2 Specificity gap",
    "I3_cheap_talk": "I3 Cheap talk",
    "I4_unsupported_claims": "I4 Unsupported claims",
    "I5_scope3_omission": "I5 Scope 3 omission",
    "I6_intensity_masking": "I6 Intensity masking",
    "I7_offset_dependence": "I7 Offset dependence",
    "I8_selective_framing": "I8 Selective framing",
    "I9_inconsistency": "I9 Inconsistency",
    "I10_assurance_weakness": "I10 Assurance weakness",
    "I11_tone_substance_gap": "I11 Tone–substance gap",
}


def query(sql: str, params: list | None = None) -> pd.DataFrame:
    con = duckdb.connect(str(DB), read_only=True)
    try:
        return con.execute(sql, params or []).df()
    finally:
        con.close()


@st.cache_data(ttl=60)
def index() -> pd.DataFrame:
    df = query("SELECT * FROM mart_index ORDER BY gri DESC")
    return anonymise(df) if ANONYMISE else df


# ESG_ANONYMISE=1 replaces company names with sector labels ("Technology A") for
# public screenshots and demos that should not single out any organisation.
ANONYMISE = os.environ.get("ESG_ANONYMISE", "") not in ("", "0", "false")


def anonymise(idx: pd.DataFrame) -> pd.DataFrame:
    idx = idx.copy()
    letters = idx.groupby("sector").cumcount().map(lambda i: chr(ord("A") + i))
    sector = idx.sector.str.replace("ConsumerGoods", "Consumer goods")
    idx["company_name"] = sector + " " + letters
    return idx


@st.cache_data(ttl=60)
def indicators() -> pd.DataFrame:
    df = query("SELECT * FROM mart_indicators")
    df["name"] = df.indicator.map(INDICATOR_NAMES)
    return df


@st.cache_data(ttl=60)
def claims(firm_id: str | None = None) -> pd.DataFrame:
    sql = """SELECT c.*, coalesce(f.flags, []) AS flag_list, coalesce(f.severity, '') AS severity
             FROM stg_claims c
             LEFT JOIN (
                SELECT claim_id, list(DISTINCT indicator) AS flags,
                       CASE WHEN bool_or(severity = 'critical') THEN 'critical'
                            WHEN bool_or(severity = 'serious') THEN 'serious'
                            ELSE 'warning' END AS severity
                FROM mart_claim_flags GROUP BY claim_id) f USING (claim_id)
             WHERE c.quote_verified IN ('exact', 'fuzzy') {w}
             ORDER BY c.firm_id, c.page_no"""
    if firm_id:
        return query(sql.format(w="AND c.firm_id = ?"), [firm_id])
    return query(sql.format(w=""))


@st.cache_data(ttl=60)
def metrics(firm_id: str | None = None) -> pd.DataFrame:
    if firm_id:
        return query("SELECT * FROM stg_metrics WHERE firm_id = ? ORDER BY page_no", [firm_id])
    return query("SELECT * FROM stg_metrics ORDER BY firm_id, page_no")


@st.cache_data(ttl=300)
def page_text(firm_id: str, page_no: int) -> str:
    df = query("SELECT text FROM raw_pages WHERE firm_id = ? AND page_no = ?", [firm_id, page_no])
    return df.text.iloc[0] if len(df) else ""


@st.cache_data(ttl=300)
def pipeline_stats() -> dict:
    q = query("""SELECT
        (SELECT count(*) FROM parse_runs) AS reports,
        (SELECT sum(pages_parsed) FROM parse_runs) AS pages,
        (SELECT count(*) FROM stg_claims) AS claims_all,
        (SELECT count(*) FROM stg_claims WHERE quote_verified IN ('exact','fuzzy')) AS claims,
        (SELECT count(*) FROM stg_metrics) AS metrics,
        (SELECT count(DISTINCT claim_id) FROM mart_claim_flags) AS flagged,
        (SELECT sum(input_tokens) FROM extract_log WHERE status = 'ok') AS tok_in,
        (SELECT sum(output_tokens) FROM extract_log WHERE status = 'ok') AS tok_out""")
    return q.iloc[0].to_dict()


@st.cache_data
def scoring_config() -> dict:
    return yaml.safe_load((ROOT / "configs" / "scoring.yaml").read_text())


@st.cache_data
def registry() -> pd.DataFrame:
    return pd.read_csv(ROOT / "data" / "esg_reports_candidates.csv").query("in_scope")


def pdf_path(firm_id: str) -> Path | None:
    p = RAW / f"{firm_id}_esg.pdf"
    return p if p.exists() else None


def render_page(firm_id: str, page_no: int, highlight: str = "", zoom: float = 1.6) -> bytes | None:
    """PNG of a PDF page with the quote highlighted (local PDFs only)."""
    path = pdf_path(firm_id)
    if not path:
        return None
    import pymupdf

    doc = pymupdf.open(path)
    page = doc[page_no - 1]
    if highlight:
        words = highlight.split()
        for n in (len(words), 12, 6):  # long quotes may wrap oddly: fall back to shorter spans
            hits = page.search_for(" ".join(words[:n]))
            if hits:
                for r in hits:
                    page.add_highlight_annot(r)
                break
    return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png")


def append_csv(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    row = {"reviewed_at": datetime.now(UTC).isoformat(timespec="seconds"), **row}
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


def read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path) if path.exists() else pd.DataFrame()


def recompute_gri(ind: pd.DataFrame, weights: dict[str, float]) -> pd.DataFrame:
    ok = ind[ind.status == "ok"].copy()
    ok["w"] = ok.indicator.map(weights)
    g = ok.groupby("firm_id").apply(
        lambda d: 100 * (d.w * d.risk).sum() / d.w.sum() if d.w.sum() else None,
        include_groups=False,
    )
    return g.rename("gri").reset_index()
