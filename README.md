# ESG Greenwashing Analyzer

Reads corporate sustainability reports, extracts their environmental claims and metrics, and flags **greenwashing risk signals**: vague claims, unsupported targets, offset-heavy neutrality claims, intensity metrics that hide rising absolute emissions, and internal inconsistencies. Every flag links back to the page it came from. Results are explored in an interactive dashboard.

> It reports risk signals for a person to review, not verdicts. See [docs/PLAN.md](docs/PLAN.md) for the methodology, the indicator definitions and the roadmap.

![Dashboard overview mockup](docs/mockups/dashboard_overview.png)
<sub>Mockup with anonymised, illustrative data.</sub>

## How it works

![High-level workflow](docs/diagrams/workflow_high_level.png)

Component-level detail (modules, DuckDB layers, retrieval, extraction, scoring, evaluation): [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Status

Phase 0 (setup) is done. Phase 1 (data) is in progress: 6 of 10 reports downloaded. Phase 2 (parsing and indexing) is done for the downloaded reports: 862 pages → 1,517 cited chunks in DuckDB and Chroma.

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
make test                  # unit tests
```

### Manual downloads

Some publishers block scripted downloads. For those rows (`download_mode=manual` in the registry), open `report_url` in a browser, save the PDF into `data/staging_drop/` under the registry's `target_filename`, and run `make fetch` again. The file is checked (PDF signature, size) before it's moved into `data/raw_reports/`.

## Layout

```
src/esg_analyzer/   pipeline package (ingest/, llm/, cli.py, config.py)
configs/            models.yaml (LLM), scoring.yaml (index weights)
data/               registry + manifest (committed); PDFs, DBs, caches (ignored)
docs/               PLAN.md, ARCHITECTURE.md, diagrams/, mockups/
prototypes/         early RAG scripts kept for reference (replaced in Phase 2)
tests/
```

An earlier prototype stored LLM-extracted triples in a Kùzu graph database. It was replaced by DuckDB because the questions this project asks are aggregations and short joins, not deep graph traversals. The reasoning is in [docs/PLAN.md §2](docs/PLAN.md).
