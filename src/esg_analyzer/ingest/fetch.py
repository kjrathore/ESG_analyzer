"""Download reports, check they are real PDFs, and record a manifest.

Reports that block automated downloads are placed by hand in data/staging_drop/
under their target_filename; this module checks and moves them into the lake.
"""

from __future__ import annotations

import csv
import hashlib
import logging
import shutil
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from pypdf import PdfReader

from esg_analyzer.config import LOGS_DIR, MANIFEST_PATH, RAW_REPORTS_DIR, STAGING_DIR
from esg_analyzer.ingest.registry import ReportEntry

MIN_VALID_SIZE_BYTES = 1024
REQUEST_TIMEOUT = 60
HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}
logging.getLogger("pypdf").setLevel(logging.ERROR)  # malformed-xref noise is harmless

VERIFICATION_LOG = LOGS_DIR / "verification_log.csv"
MANIFEST_FIELDS = ["firm_id", "filename", "source", "bytes", "pages", "sha256", "fetched_at"]


@dataclass
class FetchResult:
    firm_id: str
    filename: str
    source: str  # existing | staging | download
    status: str  # ok | missing_manual | failed_download | failed_verification
    detail: str = ""


def init_dirs() -> None:
    for d in (RAW_REPORTS_DIR, STAGING_DIR, LOGS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def is_pdf(path: Path) -> bool:
    """True if the file exists, is not tiny, and starts with the PDF signature."""
    if not path.is_file() or path.stat().st_size < MIN_VALID_SIZE_BYTES:
        return False
    with path.open("rb") as f:
        return f.read(5) == b"%PDF-"


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def page_count(path: Path) -> int | None:
    try:
        return len(PdfReader(path).pages)
    except Exception:
        return None


def _download(url: str, dest: Path) -> None:
    """Stream to a temp file and only move it into place once complete."""
    tmp = dest.with_suffix(".part")
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp, tmp.open("wb") as out:
        shutil.copyfileobj(resp, out)
    tmp.replace(dest)


def fetch_one(
    entry: ReportEntry, raw_dir: Path = RAW_REPORTS_DIR, staging_dir: Path = STAGING_DIR
) -> FetchResult:
    dest = raw_dir / entry.target_filename
    staged = staging_dir / entry.target_filename
    res = FetchResult(entry.firm_id, entry.target_filename, "existing", "ok")

    if is_pdf(dest):
        return res

    if staged.exists():
        res.source = "staging"
        if is_pdf(staged):
            shutil.move(staged, dest)
        else:
            res.status, res.detail = "failed_verification", "staged file is not a valid PDF"
        return res

    if entry.download_mode == "manual":
        res.source, res.status = "staging", "missing_manual"
        res.detail = f"download in a browser and save as {staging_dir / entry.target_filename}"
        return res

    res.source = "download"
    try:
        _download(entry.report_url, dest)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        res.status, res.detail = "failed_download", str(e)
        return res
    if not is_pdf(dest):
        dest.unlink(missing_ok=True)
        res.status, res.detail = "failed_verification", "downloaded bytes are not a PDF"
    return res


def write_verification_log(results: list[FetchResult]) -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    new = not VERIFICATION_LOG.exists()
    with VERIFICATION_LOG.open("a", newline="", encoding="utf-8") as f:
        fields = ["timestamp", *asdict(results[0]).keys()] if results else ["timestamp"]
        w = csv.DictWriter(f, fieldnames=fields)
        if new:
            w.writeheader()
        ts = datetime.now(UTC).isoformat(timespec="seconds")
        for r in results:
            w.writerow({"timestamp": ts, **asdict(r)})


def update_manifest(
    results: list[FetchResult], raw_dir: Path = RAW_REPORTS_DIR, manifest: Path = MANIFEST_PATH
) -> None:
    """Record size, pages and checksum for every verified report (committed to git)."""
    rows: dict[str, dict] = {}
    if manifest.exists():
        with manifest.open(encoding="utf-8", newline="") as f:
            rows = {r["firm_id"]: r for r in csv.DictReader(f)}
    for r in results:
        if r.status != "ok":
            continue
        path = raw_dir / r.filename
        digest = sha256_of(path)
        if r.firm_id in rows and rows[r.firm_id]["sha256"] == digest:
            continue
        rows[r.firm_id] = {
            "firm_id": r.firm_id,
            "filename": r.filename,
            "source": r.source,
            "bytes": path.stat().st_size,
            "pages": page_count(path),
            "sha256": digest,
            "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
    with manifest.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS)
        w.writeheader()
        w.writerows(sorted(rows.values(), key=lambda r: r["firm_id"]))


def fetch_all(entries: list[ReportEntry], pause_s: float = 1.0) -> list[FetchResult]:
    init_dirs()
    results = []
    for i, e in enumerate(entries, 1):
        r = fetch_one(e)
        print(f"[{i}/{len(entries)}] {e.company_name:<20} {r.source:<9} {r.status} {r.detail}")
        results.append(r)
        if r.source == "download":
            time.sleep(pause_s)
    if results:
        write_verification_log(results)
        update_manifest(results)
    return results
