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


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="esg", description="ESG greenwashing analyzer pipeline")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="show in-scope reports and whether each PDF is present")
    f = sub.add_parser("fetch", help="download / ingest reports (in-scope only by default)")
    f.add_argument("--all", action="store_true", help="process every registry row")
    sub.add_parser("check-llm", help="verify the Gemini key and model with one tiny call")
    args = p.parse_args(argv)
    return {"status": _cmd_status, "fetch": _cmd_fetch, "check-llm": _cmd_check_llm}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
