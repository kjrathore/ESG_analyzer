"""Parse in-scope reports into DuckDB. Skips reports whose PDF and parser are unchanged."""

from __future__ import annotations

import pandas as pd

from esg_analyzer.config import RAW_REPORTS_DIR
from esg_analyzer.ingest.fetch import is_pdf, sha256_of
from esg_analyzer.ingest.registry import ReportEntry
from esg_analyzer.parse.pdf import PARSER_VERSION, parse_report
from esg_analyzer.store.db import connect, delete_firm


def _insert(con, table: str, rows: list[dict]) -> None:
    if rows:
        df = pd.DataFrame(rows)  # noqa: F841  (referenced by name in SQL)
        cols = ", ".join(rows[0].keys())
        con.execute(f"INSERT INTO {table} ({cols}) SELECT {cols} FROM df")


def parse_firms(entries: list[ReportEntry], force: bool = False, db_path=None) -> list[dict]:
    con = connect(db_path) if db_path else connect()
    summary = []
    for e in entries:
        path = RAW_REPORTS_DIR / e.target_filename
        if not is_pdf(path):
            summary.append({"firm_id": e.firm_id, "status": "missing_pdf"})
            continue
        digest = sha256_of(path)
        prev = con.execute(
            "SELECT sha256, parser_version FROM parse_runs WHERE firm_id = ?", [e.firm_id]
        ).fetchone()
        if prev == (digest, PARSER_VERSION) and not force:
            summary.append({"firm_id": e.firm_id, "status": "unchanged"})
            continue

        rep = parse_report(str(path), e.firm_id, e.page_range)
        con.execute("BEGIN")
        try:
            delete_firm(con, e.firm_id)
            _insert(
                con,
                "raw_toc",
                [
                    {"firm_id": e.firm_id, "level": lv, "title": t.strip(), "page_no": p}
                    for lv, t, p in rep.toc
                ],
            )
            _insert(con, "raw_pages", rep.pages)
            _insert(con, "raw_tables", rep.tables)
            _insert(con, "stg_chunks", rep.chunks)
            _insert(
                con,
                "parse_runs",
                [
                    {
                        "firm_id": e.firm_id,
                        "sha256": digest,
                        "parser_version": PARSER_VERSION,
                        "pages_total": rep.pages_total,
                        "pages_parsed": len(rep.pages),
                        "tables": len(rep.tables),
                        "chunks": len(rep.chunks),
                        "section_source": rep.section_source,
                    }
                ],
            )
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        summary.append(
            {
                "firm_id": e.firm_id,
                "status": "parsed",
                "pages": len(rep.pages),
                "tables": len(rep.tables),
                "chunks": len(rep.chunks),
                "sections": rep.section_source,
            }
        )
    con.close()
    return summary
