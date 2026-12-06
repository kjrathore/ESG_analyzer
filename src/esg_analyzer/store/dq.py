"""Data-quality checks run after parsing. Each check returns (name, passed, detail)."""

from __future__ import annotations

import duckdb

CHECKS = {
    # every parsed page should belong to a parse run
    "pages_have_run": """
        SELECT count(*) FROM raw_pages p LEFT JOIN parse_runs r USING (firm_id)
        WHERE r.firm_id IS NULL""",
    # page numbers must be valid for citations
    "page_numbers_in_bounds": """
        SELECT count(*) FROM raw_pages p JOIN parse_runs r USING (firm_id)
        WHERE p.page_no < 1 OR p.page_no > r.pages_total""",
    # chunks must point at a parsed page
    "chunks_resolve_to_pages": """
        SELECT count(*) FROM stg_chunks c
        LEFT JOIN raw_pages p ON c.firm_id = p.firm_id AND c.page_no = p.page_no
        WHERE p.page_no IS NULL""",
    "no_empty_chunks": "SELECT count(*) FROM stg_chunks WHERE n_chars = 0",
    # page counts recorded at parse time should match what was stored
    "page_counts_match": """
        SELECT count(*) FROM parse_runs r
        WHERE r.pages_parsed <> (SELECT count(*) FROM raw_pages p WHERE p.firm_id = r.firm_id)""",
}

# Warnings, not failures: worth a look but expected in designed PDFs
WARNINGS = {
    "near_empty_pages_over_15pct": """
        SELECT firm_id, round(avg((n_chars < 200)::INT) * 100, 1) AS pct
        FROM raw_pages GROUP BY firm_id HAVING avg((n_chars < 200)::INT) > 0.15""",
    "pages_without_section": """
        SELECT firm_id, count(*) FROM raw_pages WHERE section IS NULL
        GROUP BY firm_id HAVING count(*) > 0""",
}


def run_checks(con: duckdb.DuckDBPyConnection) -> tuple[list, list]:
    results = []
    for name, sql in CHECKS.items():
        bad = con.execute(sql).fetchone()[0]
        results.append((name, bad == 0, f"{bad} offending rows" if bad else "ok"))
    warnings = []
    for name, sql in WARNINGS.items():
        rows = con.execute(sql).fetchall()
        if rows:
            warnings.append((name, rows))
    return results, warnings
