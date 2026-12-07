from esg_analyzer.ingest import fetch
from esg_analyzer.ingest.registry import ReportEntry

FAKE_PDF = b"%PDF-1.4\n" + b"0" * 2048


def _entry(mode="manual"):
    return ReportEntry(
        firm_id="acme",
        company_name="Acme",
        sector="Energy",
        scale_tier="SME",
        report_url="https://example.invalid/r.pdf",
        target_filename="acme_esg.pdf",
        download_mode=mode,
    )


def test_is_pdf(tmp_path):
    good, bad, tiny = tmp_path / "g.pdf", tmp_path / "b.pdf", tmp_path / "t.pdf"
    good.write_bytes(FAKE_PDF)
    bad.write_bytes(b"<html>" + b"0" * 2048)
    tiny.write_bytes(b"%PDF-")
    assert fetch.is_pdf(good)
    assert not fetch.is_pdf(bad)
    assert not fetch.is_pdf(tiny)
    assert not fetch.is_pdf(tmp_path / "missing.pdf")


def test_staged_pdf_is_moved_into_lake(tmp_path):
    raw, staging = tmp_path / "raw", tmp_path / "staging"
    raw.mkdir(), staging.mkdir()
    (staging / "acme_esg.pdf").write_bytes(FAKE_PDF)
    r = fetch.fetch_one(_entry(), raw, staging)
    assert (r.source, r.status) == ("staging", "ok")
    assert (raw / "acme_esg.pdf").exists() and not (staging / "acme_esg.pdf").exists()


def test_manual_report_not_yet_staged(tmp_path):
    raw, staging = tmp_path / "raw", tmp_path / "staging"
    raw.mkdir(), staging.mkdir()
    r = fetch.fetch_one(_entry(), raw, staging)
    assert r.status == "missing_manual"


def test_staged_non_pdf_is_rejected(tmp_path):
    raw, staging = tmp_path / "raw", tmp_path / "staging"
    raw.mkdir(), staging.mkdir()
    (staging / "acme_esg.pdf").write_bytes(b"<html>login</html>" + b"0" * 2048)
    r = fetch.fetch_one(_entry(), raw, staging)
    assert r.status == "failed_verification"
    assert not (raw / "acme_esg.pdf").exists()


def test_manifest_records_checksum(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "acme_esg.pdf").write_bytes(FAKE_PDF)
    manifest = tmp_path / "manifest.csv"
    res = [fetch.FetchResult("acme", "acme_esg.pdf", "existing", "ok")]
    fetch.update_manifest(res, raw, manifest)
    text = manifest.read_text()
    assert "acme" in text and fetch.sha256_of(raw / "acme_esg.pdf") in text
