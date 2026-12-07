# ESG Greenwashing Analyzer

Reads corporate sustainability reports, extracts their environmental claims and metrics, and flags **greenwashing risk signals**: vague claims, unsupported targets, offset-heavy neutrality claims, intensity metrics that hide rising absolute emissions, and internal inconsistencies. Every flag links back to the page it came from. Results are explored in an interactive dashboard.

> It reports risk signals for a person to review, not verdicts. See [docs/PLAN.md](docs/PLAN.md) for the methodology, the indicator definitions and the roadmap.

![Dashboard overview](docs/screenshots/overview.png)
<sub>Overview page on the 6 reports processed so far. More pages: [company drill-down](docs/screenshots/company.png), [claim explorer](docs/screenshots/claims.png), [metrics](docs/screenshots/metrics.png), [review queue](docs/screenshots/review.png).</sub>

## How it works

![High-level workflow](docs/diagrams/workflow_high_level.png)

Component-level detail (modules, DuckDB layers, retrieval, extraction, scoring, evaluation): [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Status

The pipeline runs end to end on **6 of the 10** in-scope reports (the other 4 need a manual browser download; see below):

| Stage | Output |
|---|---|
| Parse | 434 pages → 1,517 cited chunks, 135 tables (DuckDB) |
| Index | Chroma (MiniLM) + DuckDB full-text (BM25), fused with reciprocal rank fusion |
| Extract | 598 claims, **all** with quotes matched to the page (564 exact, 34 fuzzy); 1,510 metrics; 0.77M Gemini tokens |
| Score | 11 indicators → Greenwashing Risk Index; 212 claims flagged for review |
| Evaluate | Known cases 5/6 (the miss was a wrong hypothesis, kept on record); run-to-run stability 0.74 claim-set / 0.96 claim-type agreement |
| Dashboard | 8 Streamlit pages, including a cited Q&A chat and a human review queue |

Human labelling of the gold set (Review queue) hasn't started yet, so extraction precision isn't reported.

## Early results

Risk index (0 = low, 100 = high), FY2024 reports. **Risk signals, not verdicts.** Every score opens to its claims and pages in the dashboard.

| Company | Sector | Index | Highest-risk indicators (risk 0–1) |
|---|---|---|---|
| Coca-Cola | Consumer goods | 48.7 | Selective framing 1.0 · Intensity masking 1.0\* · Specificity gap 0.71 |
| JPMorgan Chase | Financials | 40.9 | Selective framing 1.0 · Specificity gap 0.79 · Vagueness 0.62 |
| Bank of America | Financials | 36.1 | Intensity masking 1.0\* · Selective framing 1.0 · Offset dependence 0.53 |
| Microsoft | Technology | 34.1 | Intensity masking 1.0 (total emissions +23.4% vs 2020) · Specificity gap 0.82 · Vagueness 0.67 |
| Alphabet | Technology | 28.4 | Intensity masking 1.0 (ambition-based emissions +51% vs 2019) · Specificity gap 0.83 · Inconsistency 0.48 |
| Pfizer | Healthcare | 21.4 | Vagueness 1.0 · Cheap talk 0.96; targets well specified (0.33), reasonable assurance (0.10) |

\* Rests on a sub-category line because the report has no total line (Coca-Cola: franchise manufacturing; Bank of America: one financed-emissions sector). Treat as weaker evidence.

Known limitations of these numbers are in [docs/METHODOLOGY.md](docs/METHODOLOGY.md#limitations).

## Scope: 10 FY2024 reports, 5 sectors × 2 peers

| Sector | Companies |
|---|---|
| Technology | Microsoft, Alphabet |
| Energy | Shell, BP |
| Financials | JPMorgan Chase, Bank of America |
| Healthcare | Johnson & Johnson, Pfizer |
| Consumer goods | Coca-Cola, Unilever |

The full list of 151 candidate companies is in [data/esg_reports_candidates.csv](data/esg_reports_candidates.csv) (`in_scope=true` marks the 10 above). Checksums and page counts of downloaded reports are recorded in [data/report_manifest.csv](data/report_manifest.csv).

## Stack

Python 3.12 · uv · DuckDB · Gemini (via LangChain, structured output) · ChromaDB + local MiniLM embeddings · Streamlit · pytest / ruff

## Quick start

```bash
make setup                 # installs uv-managed env (core + LLM + dev)
cp .env.example .env       # add GEMINI_API_KEY (free from Google AI Studio)
make check-llm             # one tiny call to verify key + model
make fetch                 # download reports; see "Manual downloads" below
make status                # which in-scope reports are present
uv sync --extra llm --extra rag   # parsing + embeddings (pulls torch, ~1.5 GB)
uv run esg parse           # PDFs -> DuckDB pages/sections/tables/chunks (skips unchanged)
uv run esg dq              # data-quality checks
uv run esg index           # embed chunks into Chroma (incremental)
uv run esg search "carbon offsets used for neutrality claims" --firm microsoft
uv run esg extract         # Gemini claim + metric extraction (cached, rate-limited)
uv run esg score           # indicators -> mart tables + risk index
uv run esg eval all        # known cases, human-review accuracy, stability -> eval/results.json
make app                   # Streamlit dashboard
make test                  # unit + dashboard smoke tests
```

### Manual downloads

Some publishers block scripted downloads. For those rows (`download_mode=manual` in the registry), open `report_url` in a browser, save the PDF into `data/staging_drop/` under the registry's `target_filename`, and run `make fetch` again. The file is checked (PDF signature, size) before it's moved into `data/raw_reports/`.

## Layout

```
src/esg_analyzer/   ingest/ parse/ store/ rag/ extract/ score/ eval/ llm/, cli.py
app/                Streamlit dashboard (streamlit_app.py, data.py, views/)
configs/            models.yaml (LLM), scoring.yaml (weights, thresholds, severity)
eval/               known_cases.yaml (pre-registered hypotheses), gold/ labels, results.json
data/               registry + manifest (committed); PDFs, DBs, caches (ignored)
docs/               PLAN.md, METHODOLOGY.md, ARCHITECTURE.md, diagrams/, screenshots/
prototypes/         early RAG scripts kept for reference
tests/
```

An earlier prototype stored LLM-extracted triples in a Kùzu graph database. It was replaced by DuckDB because the questions this project asks are aggregations and short joins, not deep graph traversals. The reasoning is in [docs/PLAN.md §2](docs/PLAN.md).
