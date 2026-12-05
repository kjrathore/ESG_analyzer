import os
import csv
import time
import urllib.request
import urllib.error
import shutil
from typing import List, Dict

CSV_INPUT_PATH = "data/esg_reports_candidates.csv"
RAW_DATA_LAKE = "data/raw_reports"
STAGING_DROP = "data/staging_drop"  # For manual drag-and-drop of tricky SME reports
VERIFICATION_LOG_PATH = "data/logs/verification_log.csv"
MIN_VALID_SIZE_BYTES = 1024
REQUEST_TIMEOUT = 20
HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}


def init_environment():
    """Builds the storage tiers for our local data lake."""
    os.makedirs(RAW_DATA_LAKE, exist_ok=True)
    os.makedirs(STAGING_DROP, exist_ok=True)
    print(f"[System] Active Lake: {RAW_DATA_LAKE} | Staging Zone: {STAGING_DROP}")


def verify_url(url: str) -> Dict:
    """Pre-flight check: does the URL resolve to something that looks like a PDF?
    Returns status, final_url, content_type, ok - without downloading the full body."""
    try:
        req = urllib.request.Request(url, headers=HEADERS, method='HEAD')
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            status = resp.status
            final_url = resp.geturl()
            content_type = resp.headers.get('Content-Type', 'unknown')
    except urllib.error.HTTPError as e:
        if e.code == 405:  # server rejects HEAD, fall back to GET below
            status, final_url, content_type = None, url, 'unknown'
        else:
            return {"status": e.code, "final_url": url, "content_type": "", "ok": False}
    except Exception as e:
        return {"status": "ERROR", "final_url": str(e), "content_type": "", "ok": False}

    if status is None:
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
                status = resp.status
                final_url = resp.geturl()
                content_type = resp.headers.get('Content-Type', 'unknown')
        except Exception as e:
            return {"status": "ERROR", "final_url": str(e), "content_type": "", "ok": False}

    ok = status == 200 and ('pdf' in content_type.lower() or final_url.lower().endswith('.pdf'))
    return {"status": status, "final_url": final_url, "content_type": content_type, "ok": ok}


def verify_file_is_pdf(path: str) -> bool:
    """Post-download check: confirms the saved bytes are actually a PDF, not an
    error page or login wall saved under a .pdf filename."""
    if not os.path.exists(path) or os.path.getsize(path) < MIN_VALID_SIZE_BYTES:
        return False
    with open(path, 'rb') as f:
        header = f.read(5)
    return header == b'%PDF-'


def process_lake_ingestion():
    if not os.path.exists(CSV_INPUT_PATH):
        raise FileNotFoundError(f"Registry missing: {CSV_INPUT_PATH}")

    with open(CSV_INPUT_PATH, mode="r", encoding="utf-8") as f:
        companies = list(csv.DictReader(f))

    print(f"[Pipeline Log] Commencing processing array for {len(companies)} organizations...")

    verification_rows = []

    for idx, row in enumerate(companies, 1):
        name = row['company_name']
        filename = row['target_filename']
        url = row['report_url']
        tier = row.get('scale_tier', 'Enterprise')

        final_dest = os.path.join(RAW_DATA_LAKE, filename)
        staging_source = os.path.join(STAGING_DROP, filename)

        # Scenario A: Already processed and verified
        if verify_file_is_pdf(final_dest):
            continue

        print(f"[{idx}/{len(companies)}] Processing {name} ({tier})")

        # Scenario B: Fallback check for manually placed SME documents
        if os.path.exists(staging_source):
            if verify_file_is_pdf(staging_source):
                shutil.move(staging_source, final_dest)
                print(f"  -> Ingested from Staging Drop (verified PDF).")
                verification_rows.append({"company_name": name, "filename": filename, "source": "staging", "status": "ok", "detail": ""})
            else:
                print(f"  -> [Verification Warning] Staging file failed PDF signature check, skipping.")
                verification_rows.append({"company_name": name, "filename": filename, "source": "staging", "status": "failed_verification", "detail": "not a valid PDF"})
            continue

        # Scenario C: Pre-flight URL verification before spending a download
        check = verify_url(url)
        if not check["ok"]:
            print(f"  -> [Network Warning] URL failed pre-flight check (status={check['status']}, type={check['content_type']}). Awaiting manual upload to staging for file: {filename}")
            verification_rows.append({"company_name": name, "filename": filename, "source": "download", "status": "failed_preflight", "detail": f"status={check['status']} type={check['content_type']} final_url={check['final_url']}"})
            continue

        # Scenario D: Programmatic live download, then verify the saved bytes
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
                with open(final_dest, 'wb') as out_f:
                    out_f.write(resp.read())

            if verify_file_is_pdf(final_dest):
                print(f"  -> Download Success (verified PDF).")
                verification_rows.append({"company_name": name, "filename": filename, "source": "download", "status": "ok", "detail": ""})
            else:
                os.remove(final_dest)
                print(f"  -> [Verification Warning] Downloaded file is not a valid PDF, removed. Awaiting manual upload to staging.")
                verification_rows.append({"company_name": name, "filename": filename, "source": "download", "status": "failed_postcheck", "detail": "downloaded bytes did not start with %PDF-"})
            time.sleep(1.0)
        except Exception as e:
            print(f"  -> [Network Warning] Direct download failed. Awaiting manual upload to staging for file: {filename}")
            verification_rows.append({"company_name": name, "filename": filename, "source": "download", "status": "failed_download", "detail": str(e)})

    write_verification_log(verification_rows)


def write_verification_log(rows: List[Dict]):
    if not rows:
        print("[System] No new verification events this run.")
        return
    file_exists = os.path.exists(VERIFICATION_LOG_PATH)
    with open(VERIFICATION_LOG_PATH, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["company_name", "filename", "source", "status", "detail"])
        if not file_exists:
            writer.writeheader()
        writer.writerows(rows)
    failed = [r for r in rows if r["status"] != "ok"]
    print(f"[System] Verification log updated: {VERIFICATION_LOG_PATH} ({len(rows)} events, {len(failed)} need attention)")


if __name__ == "__main__":
    init_environment()
    process_lake_ingestion()