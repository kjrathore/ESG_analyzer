# Derived results (FY2024 reports, 6 companies)

Exported with `uv run esg export` from the DuckDB marts. These are model-derived **risk signals for human review, not verdicts**; see [docs/METHODOLOGY.md](../docs/METHODOLOGY.md) for definitions and known limitations.

| File | Contents |
|---|---|
| `index.csv` | Greenwashing Risk Index per company, sector rank, evidence counts |
| `indicators.csv` | I1–I11 per company: raw value, risk 0–1, support, status, explanation, evidence IDs |
| `claims.csv` | Verified claims: short verbatim quote, page number, type, topic, flags |
| `claim_flags.csv` | Which indicator flagged which claim, with severity |
| `metrics.csv` | Extracted figures: value, unit, year, basis, baseline year, page |

Quotes are short excerpts cited by page; the reports themselves are not redistributed. Links to the originals are in [data/esg_reports_candidates.csv](../data/esg_reports_candidates.csv).
