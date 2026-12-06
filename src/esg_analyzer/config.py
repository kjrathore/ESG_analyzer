"""Project paths and configuration loading."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
CONFIG_DIR = PROJECT_ROOT / "configs"

REGISTRY_PATH = DATA_DIR / "esg_reports_candidates.csv"
RAW_REPORTS_DIR = DATA_DIR / "raw_reports"
STAGING_DIR = DATA_DIR / "staging_drop"
LOGS_DIR = DATA_DIR / "logs"
MANIFEST_PATH = DATA_DIR / "report_manifest.csv"
DUCKDB_PATH = DATA_DIR / "esg.duckdb"

load_dotenv(PROJECT_ROOT / ".env")


def load_yaml(name: str) -> dict[str, Any]:
    """Load a YAML file from configs/, e.g. load_yaml("models")."""
    path = CONFIG_DIR / f"{name}.yaml"
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)
