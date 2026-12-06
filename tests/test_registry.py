import pytest

from esg_analyzer.ingest.registry import ReportEntry, load_registry


def test_registry_loads_and_has_ten_in_scope():
    entries = load_registry(in_scope_only=True)
    assert len(entries) == 10
    by_sector: dict[str, int] = {}
    for e in entries:
        by_sector[e.sector] = by_sector.get(e.sector, 0) + 1
        assert e.report_year == 2024
    # 5 domains x 2 peers
    assert len(by_sector) == 5 and set(by_sector.values()) == {2}


def test_firm_ids_unique_across_full_registry():
    entries = load_registry()
    assert len({e.firm_id for e in entries}) == len(entries)


def test_rejects_bad_filename():
    with pytest.raises(ValueError):
        ReportEntry(
            firm_id="x",
            company_name="X",
            sector="Energy",
            scale_tier="SME",
            report_url="https://example.com",
            target_filename="../x.pdf",
        )
