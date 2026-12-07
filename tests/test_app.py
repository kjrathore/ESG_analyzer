"""Smoke-test every dashboard page against the local DuckDB (skipped if not built)."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "esg.duckdb"
PAGES = ["overview", "company", "claims", "metrics", "compare", "ask", "review", "methodology"]

pytestmark = pytest.mark.skipif(not DB.exists(), reason="data/esg.duckdb not built")


def _page_script(name: str):
    import importlib
    import sys

    sys.path.insert(0, "app")
    importlib.import_module(f"views.{name}").render()


@pytest.mark.parametrize("name", PAGES)
def test_page_renders_without_exceptions(name, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.chdir(ROOT)
    at = AppTest.from_function(_page_script, args=(name,), default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
