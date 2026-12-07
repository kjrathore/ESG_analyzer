"""DuckDB store: schema and connection.

Layers (see docs/PLAN.md §6):
  raw_*  parsed output as extracted from PDFs
  stg_*  cleaned / derived records (chunks)
  mart_* analysis tables the dashboard reads (later phases)
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from esg_analyzer.config import DUCKDB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS parse_runs (
    firm_id        VARCHAR PRIMARY KEY,
    sha256         VARCHAR NOT NULL,
    parser_version VARCHAR NOT NULL,
    pages_total    INTEGER,
    pages_parsed   INTEGER,
    tables         INTEGER,
    chunks         INTEGER,
    section_source VARCHAR,      -- toc | font_heuristic | none
    parsed_at      TIMESTAMP DEFAULT current_timestamp
);
CREATE TABLE IF NOT EXISTS raw_toc (
    firm_id VARCHAR, level INTEGER, title VARCHAR, page_no INTEGER
);
CREATE TABLE IF NOT EXISTS raw_pages (
    firm_id          VARCHAR,
    page_no          INTEGER,     -- 1-based page in the source PDF (for citations)
    section          VARCHAR,
    text             VARCHAR,
    n_chars          INTEGER,
    n_numeric_tokens INTEGER,
    PRIMARY KEY (firm_id, page_no)
);
CREATE TABLE IF NOT EXISTS raw_tables (
    firm_id   VARCHAR,
    page_no   INTEGER,
    table_idx INTEGER,
    n_rows    INTEGER,
    n_cols    INTEGER,
    markdown  VARCHAR,
    PRIMARY KEY (firm_id, page_no, table_idx)
);
CREATE TABLE IF NOT EXISTS stg_chunks (
    chunk_id  VARCHAR PRIMARY KEY,
    firm_id   VARCHAR,
    page_no   INTEGER,
    chunk_idx INTEGER,             -- order within the page
    section   VARCHAR,
    text      VARCHAR,
    n_chars   INTEGER
);
CREATE TABLE IF NOT EXISTS stg_claims (
    claim_id          VARCHAR PRIMARY KEY,
    firm_id           VARCHAR,
    page_no           INTEGER,
    batch_id          VARCHAR,
    quote             VARCHAR,
    quote_verified    VARCHAR,     -- exact | fuzzy | no
    claim_type        VARCHAR,
    topic             VARCHAR,
    quantified        BOOLEAN,
    has_baseline      BOOLEAN,
    has_deadline      BOOLEAN,
    baseline_year     INTEGER,
    target_year       INTEGER,
    scope_coverage    VARCHAR[],
    relies_on_offsets VARCHAR,
    vague_terms       VARCHAR[],
    framing_flags     VARCHAR[],
    assurance_level   VARCHAR,
    prompt_version    VARCHAR,
    model             VARCHAR
);
CREATE TABLE IF NOT EXISTS stg_metrics (
    metric_id      VARCHAR PRIMARY KEY,
    firm_id        VARCHAR,
    page_no        INTEGER,
    batch_id       VARCHAR,
    metric         VARCHAR,
    label          VARCHAR,
    year           INTEGER,
    value          DOUBLE,
    unit           VARCHAR,
    basis          VARCHAR,
    change_baseline_year INTEGER,
    scope_detail   VARCHAR,
    prompt_version VARCHAR,
    model          VARCHAR
);
CREATE TABLE IF NOT EXISTS extract_log (
    firm_id        VARCHAR,
    batch_id       VARCHAR,
    pages          VARCHAR,
    cached         BOOLEAN,
    status         VARCHAR,       -- ok | error
    error          VARCHAR,
    input_tokens   INTEGER,
    output_tokens  INTEGER,
    seconds        DOUBLE,
    n_claims       INTEGER,
    n_metrics      INTEGER,
    prompt_version VARCHAR,
    model          VARCHAR,
    logged_at      TIMESTAMP DEFAULT current_timestamp
);
"""

FIRM_TABLES = ["raw_toc", "raw_pages", "raw_tables", "stg_chunks", "parse_runs"]


def connect(path: Path | str = DUCKDB_PATH, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(path), read_only=read_only)
    if not read_only:
        con.execute(SCHEMA)
    return con


def delete_firm(con: duckdb.DuckDBPyConnection, firm_id: str) -> None:
    """Remove all parsed rows for one firm so a re-parse replaces rather than duplicates."""
    for t in FIRM_TABLES:
        con.execute(f"DELETE FROM {t} WHERE firm_id = ?", [firm_id])
