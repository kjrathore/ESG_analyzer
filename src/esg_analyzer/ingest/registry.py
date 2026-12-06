"""The report registry: which companies and reports the pipeline works on."""

from __future__ import annotations

import csv
from pathlib import Path

from pydantic import BaseModel, field_validator

from esg_analyzer.config import REGISTRY_PATH

SECTORS = {"Technology", "Energy", "Industrial", "Financials", "Healthcare", "ConsumerGoods"}


class ReportEntry(BaseModel):
    firm_id: str
    company_name: str
    sector: str
    scale_tier: str
    report_url: str
    target_filename: str
    report_year: int | None = None
    report_title: str = ""
    in_scope: bool = False
    download_mode: str = "auto"  # auto | manual
    page_range: str = ""  # optional "start-end" (1-based) to restrict parsing
    notes: str = ""

    @field_validator("sector")
    @classmethod
    def _known_sector(cls, v: str) -> str:
        if v not in SECTORS:
            raise ValueError(f"unknown sector {v!r}")
        return v

    @field_validator("report_year", mode="before")
    @classmethod
    def _blank_year(cls, v: object) -> object:
        return None if v in ("", None) else v

    @field_validator("in_scope", mode="before")
    @classmethod
    def _parse_bool(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip().lower() in {"true", "1", "yes"}
        return v

    @field_validator("target_filename")
    @classmethod
    def _pdf_name(cls, v: str) -> str:
        if not v.endswith(".pdf") or "/" in v:
            raise ValueError(f"target_filename must be a bare .pdf name, got {v!r}")
        return v


def load_registry(path: Path = REGISTRY_PATH, in_scope_only: bool = False) -> list[ReportEntry]:
    with path.open(encoding="utf-8", newline="") as f:
        entries = [ReportEntry(**row) for row in csv.DictReader(f)]
    ids = [e.firm_id for e in entries]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"duplicate firm_id(s) in registry: {sorted(dupes)}")
    return [e for e in entries if e.in_scope] if in_scope_only else entries
