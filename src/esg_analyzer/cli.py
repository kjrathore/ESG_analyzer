"""Command-line entry point: `esg <command>`."""

from __future__ import annotations

import argparse
import sys


def _cmd_status(_: argparse.Namespace) -> int:
    from esg_analyzer.config import RAW_REPORTS_DIR
    from esg_analyzer.ingest.fetch import is_pdf
    from esg_analyzer.ingest.registry import load_registry

    entries = load_registry(in_scope_only=True)
    print(f"{'firm_id':<14}{'sector':<15}{'year':<6}{'mode':<8}status")
    for e in entries:
        have = is_pdf(RAW_REPORTS_DIR / e.target_filename)
        print(
            f"{e.firm_id:<14}{e.sector:<15}{e.report_year or '':<6}{e.download_mode:<8}"
            f"{'ready' if have else 'missing'}"
        )
    return 0


def _cmd_fetch(args: argparse.Namespace) -> int:
    from esg_analyzer.ingest.fetch import fetch_all
    from esg_analyzer.ingest.registry import load_registry

    results = fetch_all(load_registry(in_scope_only=not args.all))
    pending = [r for r in results if r.status != "ok"]
    print(f"\n{len(results) - len(pending)} ready, {len(pending)} need attention.")
    return 0


def _cmd_check_llm(_: argparse.Namespace) -> int:
    from esg_analyzer.llm.client import MissingAPIKeyError, smoke_test

    try:
        print(smoke_test())
    except MissingAPIKeyError as e:
        print(f"[check-llm] {e}")
        return 1
    except Exception as e:  # surface model-not-found / quota errors plainly
        print(f"[check-llm] call failed: {type(e).__name__}: {e}")
        return 1
    return 0


def _entries(args: argparse.Namespace):
    from esg_analyzer.ingest.registry import load_registry

    entries = load_registry(in_scope_only=True)
    if getattr(args, "firm", None):
        entries = [e for e in entries if e.firm_id in args.firm]
    return entries


def _cmd_parse(args: argparse.Namespace) -> int:
    from esg_analyzer.parse.run import parse_firms

    for row in parse_firms(_entries(args), force=args.force):
        print("  ".join(f"{k}={v}" for k, v in row.items()))
    return 0


def _cmd_dq(_: argparse.Namespace) -> int:
    from esg_analyzer.store.db import connect
    from esg_analyzer.store.dq import run_checks

    con = connect(read_only=True)
    results, warnings = run_checks(con)
    for name, ok, detail in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    for name, rows in warnings:
        print(f"[WARN] {name}: {rows}")
    print()
    print(
        con.execute("""
        SELECT firm_id, pages_total, pages_parsed AS pages, tables, chunks, section_source
        FROM parse_runs ORDER BY firm_id""")
        .df()
        .to_string(index=False)
    )
    return 0 if all(ok for _, ok, _ in results) else 1


def _cmd_index(_: argparse.Namespace) -> int:
    from esg_analyzer.rag.index import build_index

    print(build_index())
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    from esg_analyzer.rag.index import search

    for hit in search(args.query, k=args.k, firm_id=args.firm):
        snippet = hit["text"].replace("\n", " ")[:240]
        print(f"[{hit['score']}] {hit['firm_id']} p.{hit['page_no']} | {hit['section']}")
        print(f"    {snippet}...")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="esg", description="ESG greenwashing analyzer pipeline")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="show in-scope reports and whether each PDF is present")
    f = sub.add_parser("fetch", help="download / ingest reports (in-scope only by default)")
    f.add_argument("--all", action="store_true", help="process every registry row")
    sub.add_parser("check-llm", help="verify the Gemini key and model with one tiny call")
    pa = sub.add_parser("parse", help="parse in-scope PDFs into DuckDB (skips unchanged)")
    pa.add_argument("--firm", nargs="*", help="only these firm_ids")
    pa.add_argument("--force", action="store_true", help="re-parse even if unchanged")
    sub.add_parser("dq", help="run data-quality checks on the DuckDB store")
    sub.add_parser("index", help="embed chunks into the vector index (incremental)")
    se = sub.add_parser("search", help="semantic search over report chunks")
    se.add_argument("query")
    se.add_argument("--firm", help="restrict to one firm_id")
    se.add_argument("-k", type=int, default=5)
    args = p.parse_args(argv)
    commands = {
        "status": _cmd_status,
        "fetch": _cmd_fetch,
        "check-llm": _cmd_check_llm,
        "parse": _cmd_parse,
        "dq": _cmd_dq,
        "index": _cmd_index,
        "search": _cmd_search,
    }
    return commands[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
