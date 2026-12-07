# ESG Greenwashing Analyzer: Project Plan

_Last updated: 2026-12-05_

## 1. Goal

Build a tool that reads corporate ESG / sustainability reports, finds **greenwashing risk signals** (claims that are vague, unsupported, selectively framed, or contradicted by the company's own numbers), and shows them in an **interactive dashboard**. Every flag links back to the exact page of the source PDF.

Two principles shape every design choice below:

1. **Evidence over verdicts.** The system never says "Company X is greenwashing". It says "this claim on page 34 has no baseline year, and the target relies on offsets for 60% of reductions (p. 71)". A person reviewing the flags makes the final judgment.
2. **Transparent and measurable.** The scoring method is documented, its weights can be changed in the dashboard, and the extraction pipeline is checked against a hand-labelled test set. A model that "seems to work" isn't enough.

### Success criteria (portfolio "done")

- 10 reports processed from start to finish, with structured claims and metrics stored in a database.
- A Greenwashing Risk Index made of explainable sub-indicators, each backed by page citations.
- A deployed dashboard (portfolio overview → company drill-down → claim-level evidence, plus a Q&A chat with citations).
- An evaluation report: extraction precision/recall on a hand-labelled set, plus a check of whether the system flags issues that have already been widely reported.
- A README, architecture diagram, methodology write-up and a short demo GIF or video.

---

## 2. Current state review

### What exists

| Component | File | Status |
|---|---|---|
| Report registry (151 companies, 6 sectors, 3 size tiers) | [data/esg_reports_candidates.csv](../data/esg_reports_candidates.csv) | Done, but most URLs are landing pages (see below) |
| Downloader with PDF checks (HEAD pre-check, `%PDF-` header check, manual staging folder, verification log) | [data/scripts/fetch_reports.py](../data/scripts/fetch_reports.py) | Works, with one bug |
| PDF → chunks → local embeddings (MiniLM) → ChromaDB | [data/scripts/prepare_vector_storage.py](../data/scripts/prepare_vector_storage.py) | Works for prototyping |
| Retrieval smoke test | [data/scripts/audit_retrieval.py](../data/scripts/audit_retrieval.py) | Works |
| LLM entity/relationship extraction → Kùzu graph | [data/scripts/build_knowledge_graph.py](../data/scripts/build_knowledge_graph.py) | Proof of concept only (8 chunks, 1 company) |
| Committed graph DB | `data/graph_store/esg_graph.kuzu` | ~16 KB, effectively empty; should not be in git |

So far the project has an **ingestion and retrieval skeleton**. None of the greenwashing-specific logic (claims, indicators, scoring, evaluation, dashboard) exists yet.

### Issues found

**Data registry**
- Only 16 of 151 URLs point directly at a PDF. A check on 2026-12-05 found that only **6 still download automatically** (Apple, Microsoft, Alphabet, NVIDIA, JPMorgan Chase, Nike). The rest return 403 (bot blocking) or 404 (moved), or are HTML landing pages.
- There's no `report_year` column, so reports from 2023, 2024 and 2025 are mixed together. Comparisons across companies need the same reporting year.
- Nike's URL points to a data appendix, not the full narrative report.

**`fetch_reports.py`**
- `init_environment()` doesn't create `data/logs/`, so `write_verification_log` crashes on a fresh machine.

**`prepare_vector_storage.py`**
- The firm name comes from `filename.split("_")[0]`, so `duke_energy_esg.pdf` becomes `duke`. The firm ID should come from the registry instead.
- `Chroma.from_documents` with no stable IDs adds duplicate chunks every time the script re-runs.
- `pypdf` flattens tables, and ESG reports put most of their important numbers in tables.
- Metadata has no section or heading context, which claim classification needs.

**`build_knowledge_graph.py`**
- Entity IDs are global rather than scoped to a company, so "Scope 1 Emissions" from Apple and Microsoft merge into one node.
- Cypher queries are built with f-strings and manual quote escaping. That breaks easily and is open to injection; it should use parameterised queries.
- `try/except: pass` on schema creation hides real errors.
- A `CONTRADICTS` relation is defined, but nothing actually detects contradictions.
- The model name is hard-coded; it should come from config, with availability checked.

**Project hygiene**
- `pandas` is needed (`get_as_df`) but isn't in `requirements.txt`. No dependencies are pinned.
- No package structure, tests, `.env.example` or config file. The README is two commands.

### Decision on the knowledge graph

**Decided: DuckDB replaces Kùzu as the store.**

A generic entity/relation graph doesn't answer the greenwashing question well. The core data here is **claims, metrics and the evidence links between them**. The questions asked of that data are about tables: aggregations (risk per company), trends (metric year over year) and short joins (claim → supporting metric → page). None of them need traversal several links deep, which is where a graph database earns its place.

DuckDB is also the better fit for the rest of the stack:
- It's a single embedded file that reads directly into pandas, Polars and Streamlit and ships with the deployed app.
- It shows mainstream data engineering skills: SQL, staged data layers and data-quality tests.
- It's actively maintained, while Kùzu's repo appears to have been archived in late 2025 (to be confirmed).

The Kùzu prototype stays in git history and is mentioned in the README as an approach that was tried and replaced. The "claim → evidence" graph becomes a *view* in the dashboard, built from DuckDB joins. If deeper graph queries are ever needed, DuckDB's DuckPGQ community extension adds SQL/PGQ graph syntax without a second database.

---

## 3. Report selection (10 reports)

**Decided: 5 sectors × 2 peers.** Each company has one peer in the same sector, which keeps comparisons fair: an oil major and a bank have very different emissions profiles, so scores are normalised within the sector. Several picks also have **widely reported public controversies**, which gives a built-in sanity check: does the system flag what journalists and regulators already raised?

| # | Company | Sector | Document (FY2024 data) | Pages | Download | Validation hypothesis |
|---|---|---|---|---|---|---|
| 1 | Microsoft | Technology | 2025 Environmental Sustainability Report | 90 | ✅ auto | "Carbon negative by 2030" target while total emissions rose with data-centre growth |
| 2 | Alphabet | Technology | Google 2025 Environmental Report | 120 | ✅ auto | Emissions up vs 2019; dropped its operational carbon-neutrality claim |
| 3 | Shell | Energy | Annual Report 2024, sustainability statements (pp. ~341–440) | — | manual | Weakened its 2030 carbon-intensity target |
| 4 | BP | Energy | bp Sustainability Report 2024 | — | manual | Scaled back its transition and renewables targets |
| 5 | JPMorgan Chase | Financials | Sustainability Report 2024 | 66 | ✅ auto | Financed emissions; left the Net-Zero Banking Alliance |
| 6 | Bank of America | Financials | Sustainability at Bank of America (Dec 2025) | 62 | ✅ auto | Financed emissions scope; climate commitment changes |
| 7 | Johnson & Johnson | Healthcare | 2024 Health for Humanity Report | — | manual | A healthcare comparison: supply-chain (Scope 3) heavy footprint |
| 8 | Pfizer | Healthcare | 2024 Impact Report | 82 | ✅ auto | Peer for J&J; Scope 3 and offset use |
| 9 | Coca-Cola | Consumer goods | 2024 Environmental Update | 14 | ✅ auto | Revised its packaging and recycled-content goals downward |
| 10 | Unilever | Consumer goods | Annual Report and Accounts 2024 (sustainability sections) | — | manual | Large volume of sustainability marketing; tests how vague claims are scored |

**Notes and rules:**
- **Different document types.** Shell no longer publishes a standalone sustainability report, and Unilever's is part of its annual report. For these, the registry's `page_range` column limits parsing to the sustainability sections. The other companies publish standalone reports. Coca-Cola's report is only 14 pages; that shortness is itself a disclosure signal, but it limits how much can be extracted. The dashboard should show the document type next to every score.
- **Manual downloads.** For `download_mode=manual` rows, save the PDF from `report_url` into `data/staging_drop/` under its `target_filename`, then run `make fetch`.
- **Registry columns (done).** `firm_id`, `report_year`, `report_title`, `in_scope`, `download_mode`, `page_range` and `notes`. Checksums and page counts go in a generated, committed `data/report_manifest.csv`.
- **Verify reporting year.** Confirm BofA's December 2025 edition covers FY2024 data.
- The "validation hypothesis" column is **for checking results only**, never an input to the model. The pipeline never sees it.

---

## 4. How greenwashing is evaluated

### 4.1 Grounding

The indicators are based on established frameworks rather than invented, so each flag can be explained by pointing to an outside standard:

- **TerraChoice "Sins of Greenwashing"**: no proof, vagueness, hidden trade-off, irrelevance, lesser of two evils, false labels, fibbing.
- **EU Directive 2024/825 (Empowering Consumers for the Green Transition)**: bans generic environmental claims and neutrality claims based on offsetting.
- **UK CMA Green Claims Code** and **ESMA's greenwashing definition** (misleading through omission, selective disclosure and cherry-picking).
- **Bingler et al., "Cheap talk and cherry-picking" (ClimateBERT)**: measures commitment talk vs specific disclosure.
- **GHG Protocol**: Scope 1/2/3 boundaries, market-based vs location-based Scope 2.

### 4.2 Unit of analysis: the claim

The pipeline breaks each report into **atomic claims**. Each claim is stored with:

```
claim_id, company, report_year, page, section, text,
claim_type      : TARGET | ACHIEVEMENT | COMMITMENT | ASPIRATION | METRIC_STATEMENT | PRODUCT_CLAIM
topic           : emissions | energy | water | waste/packaging | biodiversity | supply_chain | social | governance
quantified      : bool        (number + unit present)
has_baseline    : bool        (base year stated)
has_deadline    : bool        (target year stated)
scope_coverage  : [S1, S2, S3, none, unclear]
relies_on_offsets: yes | no | partial | unclear
evidence_refs   : [page refs to supporting data in the same report]
```

Metrics are extracted separately (from tables and text) into a `metrics` table: `company, year, metric, scope, value, unit, basis (absolute/intensity, market/location), page`.

### 4.3 Indicators

Each indicator is scored 0–1 (higher means more risk), and each comes with the evidence that triggered it.

| # | Indicator | What it measures | Method |
|---|---|---|---|
| I1 | **Vagueness** | Share of environmental claims using generic terms ("eco-friendly", "green", "sustainable", "planet-positive") with no number attached | Lexicon + LLM classifier |
| I2 | **Specificity gap** | Targets missing a baseline, deadline, scope or unit | Rule check on extracted fields |
| I3 | **Cheap talk** | Ratio of COMMITMENT/ASPIRATION to ACHIEVEMENT/METRIC claims | Claim-type distribution (ClimateBERT-style) |
| I4 | **Unsupported claims** | Claims with no supporting data anywhere in the report | Claim → metric linking (retrieval + LLM check) |
| I5 | **Scope 3 omission** | Scope 3 missing, partial, or excluded from targets when it dominates the footprint | Metrics table + sector expectation |
| I6 | **Intensity masking** | Reports only intensity improvements while absolute emissions rose | Year-over-year from metrics table |
| I7 | **Offset dependence** | Neutrality or net-zero claims that rely on offsets/RECs; market-based vs location-based Scope 2 gap | Claim fields + metric comparison |
| I8 | **Selective framing** | Metrics that got worse but are left out of the narrative, or downplayed | Compare metric trends with narrative mentions |
| I9 | **Internal inconsistency** | The same metric reported with different values in different sections | Metric de-duplication with tolerance check |
| I10 | **Assurance weakness** | No third-party assurance, limited (not reasonable) assurance, or narrow coverage | Extraction from assurance statement |
| I11 | **Tone–substance gap** | Positive sentiment density vs quantitative density per page | Sentiment model + numeric-token density |

**Optional stretch: external checks.** Compare targets with the public SBTi target dashboard, and emissions with CDP data where available. These are clearly marked as external and are not part of the core index.

### 4.4 Composite Greenwashing Risk Index

- `GRI = Σ wᵢ · Iᵢ`. Default weights are documented in `configs/scoring.yaml`, and **users can adjust them in the dashboard**, so they can see how sensitive the ranking is to the weights.
- Scores are shown **raw and normalised within the peer group**, because an oil major shouldn't be ranked against a software company on raw emissions indicators.
- Every number in the dashboard drills down to the claims that produced it, and from each claim to the PDF page.
- Language throughout: "risk signals", "needs review", and never "greenwashing detected".

### 4.5 Human-in-the-loop

The dashboard lets a reviewer mark each flag as **confirmed / dismissed / unsure**, with a note. These labels are stored, add to the evaluation set over time, and are reported as the reviewer agreement rate per indicator.

---

## 5. Evaluating the system itself

| What | How | Target |
|---|---|---|
| Claim extraction | Hand-label ~150 claims from 3 reports (one each from tech, energy and consumer); measure precision and recall | P ≥ 0.85, R ≥ 0.75 |
| Claim-type and field accuracy | Per-field accuracy on the same labelled set | ≥ 0.80 |
| Metric extraction | Compare 30 key metrics (Scope 1/2/3, energy) against the report tables by hand | ≥ 0.90 exact-match |
| Known-case validation | Do the Section 3 hypotheses show up as top-ranked flags for those companies? | Qualitative, written up |
| Stability | Re-run extraction twice at temperature 0; measure agreement | ≥ 0.95 |
| Cost and latency | Tokens and time per report, logged per run | Reported in README |

The labelled set lives in `eval/gold/`, and `make eval` reproduces the numbers.

---

## 6. Architecture

> Rendered high-level and component diagrams, with build status: [ARCHITECTURE.md](ARCHITECTURE.md).

```mermaid
flowchart LR
    A[Registry CSV] --> B[Fetch + verify PDFs]
    B --> C[Parse: text, tables, sections\nPyMuPDF / Docling]
    C --> D[(Chunks + embeddings\nChromaDB)]
    C --> E[LLM structured extraction\nclaims + metrics]
    D --> E
    E --> F[(DuckDB\nclaims, metrics, evidence)]
    F --> G[Indicator engine\nI1..I11 + GRI]
    G --> F
    F --> H[Dashboard\nStreamlit]
    D --> I[Q&A chat with citations\nLangGraph RAG]
    I --> H
    J[Gold labels] --> K[Eval harness]
    F --> K
```

**Technology choices**
- **Parsing:** switch to PyMuPDF (fast, keeps the page layout) plus Docling or `pdfplumber` for tables. Keep page numbers on every record.
- **Embeddings:** keep local `all-MiniLM-L6-v2` (free, works offline); consider `bge-small` if retrieval quality is too low.
- **LLM: Gemini** (decided), through `langchain-google-genai` with `with_structured_output` and Pydantic schemas.
  - Setup: get a free API key from Google AI Studio and set `GEMINI_API_KEY` in `.env`. A `.env.example` is committed; `.env` is not.
  - The model name lives in `configs/models.yaml`: **`gemini-3.5-flash-lite`**, checked with `make check-llm` on 2026-12-06. `gemini-2.5-flash` is no longer available to new keys. Gemini 3.x ignores `temperature`, so reproducibility relies on the response cache and the Phase 4 stability check.
  - **Free-tier rules:** calls run one at a time with a client-side rate limit (10 requests/minute). Every response is cached before moving on, so hitting a daily quota means resuming the next day, not starting again. Each run logs its token counts. Prompts and responses may be used by Google, which is acceptable because only public report text is sent; nothing private goes into prompts. Extraction is tested on one report before running all 10.
  - Free-tier rate limits are handled with a request throttle and retry with exponential backoff.
  - Responses are cached on disk by `(chunk_hash, prompt_version, model)`, so re-runs and prompt experiments on unchanged chunks cost nothing.
  - Free-tier data may be used by Google. That's acceptable because the inputs are public reports.
  - The code calls the model through LangChain only, so switching to OpenAI or a local Ollama model is a config change, not a rewrite.
- **Storage: DuckDB** (decided) for structured data, organised in layers:
  - `raw_*`: parsed pages and tables as extracted
  - `stg_*`: cleaned and typed, with units normalised
  - `mart_*`: claims, metrics, indicators and the risk index, which is what the dashboard reads

  Data-quality checks (row counts, null rates, unit validity, page references that resolve) run after each stage. Chroma stays for vectors.
- **Dashboard: Streamlit** (decided). It's the quickest route to a polished, deployable app, and `.streamlit/` is already in `.gitignore`. The app reads only precomputed DuckDB marts, so viewing it needs no LLM calls; only the chat feature calls Gemini. Charts follow one palette with peer-group colours used consistently. See the [overview mockup](mockups/dashboard_overview.png).
- **Tooling:** `uv` for environment and dependency locking, `ruff` for linting and formatting, `pytest` for tests. Polars is available alongside DuckDB for dataframe work.
- **Orchestration:** a plain CLI pipeline (`esg fetch | parse | extract | score | eval`). LangGraph is used only for the chat agent, where its step-by-step flow is actually useful.

### Target repo layout

```
src/esg_analyzer/
  ingest/      fetch.py, registry.py
  parse/       pdf.py, tables.py, sections.py
  extract/     schemas.py, claims.py, metrics.py, cache.py
  score/       indicators.py, index.py
  rag/         retriever.py, chat_graph.py
  eval/        gold.py, metrics.py
  cli.py
app/           streamlit_app.py, pages/
configs/       models.yaml, scoring.yaml, lexicons/
data/          esg_reports_candidates.csv  (raw/, staging_drop/, vector_store/, esg.duckdb ignored)
eval/gold/
docs/          PLAN.md, METHODOLOGY.md, ARCHITECTURE.md
tests/
```

---

## 7. Dashboard design

![Dashboard overview mockup (illustrative, anonymised data)](mockups/dashboard_overview.png)

_Mockup of the Overview page. The companies are anonymised and the scores are made up; the image shows layout, not findings. Source: [mockups/dashboard_overview.html](mockups/dashboard_overview.html)._

| Page | Purpose | Key interactions |
|---|---|---|
| **Overview** | Compare risk across the 10 companies | Heatmap of companies × indicators; GRI bar chart by peer group; weight sliders that re-rank live |
| **Company drill-down** | Why this company scored what it did | Indicator breakdown; claim table filterable by type, topic and flag; side-by-side PDF page viewer at the cited page |
| **Claim explorer** | Search all claims across companies | Full-text and semantic search; filters; "show supporting evidence" |
| **Metrics & trends** | Numbers behind the narrative | Scope 1/2/3 absolute vs intensity; market vs location Scope 2; flagged inconsistencies highlighted |
| **Peer compare** | Two or three companies side by side | Indicator radar; matching targets compared (e.g. each company's net-zero target) |
| **Ask the report** | Natural-language Q&A | Answers always cite pages; refuses when the evidence isn't in the report |
| **Review queue** | Human-in-the-loop | Confirm or dismiss flags; agreement stats |
| **Methodology** | Trust and transparency | Indicator definitions, sources, limitations, evaluation results |

---

## 8. Phased roadmap

| Phase | Deliverable | Done when |
|---|---|---|
| **0. Repo setup** | Package layout, `pyproject.toml` + `uv.lock`, `.env.example`, `Makefile`; swap `kuzu` for `duckdb`; remove committed Kùzu file; fix `data/logs` bug; Gemini key smoke test | `make setup && make test` passes on a clean machine |
| **1. Data** | 10 FY2024 reports in `data/raw_reports/` (5 automatic, 5 manual), registry with new columns | Verification log is all `ok`; checksums recorded |
| **2. Parse & index** | Page-level text, tables and sections; Chroma index with stable IDs and registry-based firm IDs | Re-running is idempotent; tables from 3 sample pages look right when checked by hand |
| **3. Extraction** | Claims + metrics in DuckDB with page citations, cached LLM calls, versioned prompts | All 10 reports extracted; cost logged |
| **4. Gold set & eval** | ~150 labelled claims, 30 labelled metrics, `make eval` | Metrics in Section 5 reported (and prompts improved until targets are met) |
| **5. Indicators & index** | I1–I11, GRI, peer normalisation, `scoring.yaml` | Every score traceable to claims; unit tests per indicator |
| **6. Dashboard** | Pages from Section 7 | Usable locally on precomputed data |
| **7. Chat** | LangGraph RAG with citations and refusal | 20 test questions answered with correct citations |
| **8. Portfolio polish** | README, architecture diagram, METHODOLOGY.md, demo GIF, deploy to Streamlit Community Cloud | Public link works; README findings section written |

Phases 4 and 5 can overlap. Phase 4 comes **before** indicators are finalised on purpose: tuning indicators on extraction you haven't measured hides errors.

---

## 9. Risks and limitations (to be written up honestly in the README)

- **Not legal judgments.** These are risk signals from one document. A company can report vaguely and still perform well.
- **The report is the only source.** Omission can only be measured against sector norms and the report itself, unless external data is added.
- **LLM errors.** Measured in Phase 4 and shown in the dashboard; every flag shows its evidence so errors can be seen.
- **Table parsing** of designed PDFs is the hardest technical risk. Fallback: page-image extraction with a vision-capable model, used only for key data tables.
- **PDF licensing.** Reports are publicly published but copyrighted. The deployed demo shows short excerpts with page citations and links to the original PDFs instead of redistributing them.

---

## 10. Decisions

| Decision | Choice | Reason |
|---|---|---|
| Structured store | **DuckDB** (replaces Kùzu) | The questions are about tables, not networks; it's an embedded file that's easy to deploy and shows mainstream data engineering skills. See Section 2. |
| LLM | **Gemini** via LangChain | Free API key, already in the codebase, supports structured output; switching providers is a config change |
| Dashboard | **Streamlit** | Quickest path to a deployable, interactive app; free hosting on Community Cloud |
| Report list | **5 sectors × 2 peers** (Section 3) | Wider sector coverage while keeping one peer per company for fair comparison |

## 11. Optional appendix: performance benchmark (Rust-backed tools)

Much Python data tooling now runs on Rust (Polars, `uv`, `ruff`, Hugging Face `tokenizers`, `pydantic-core`). This pipeline is limited by LLM response time, not CPU, so rewriting parts in Rust isn't justified. A small, honest benchmark is still a useful portfolio piece:

- **PDF parsing:** pypdf (pure Python) vs PyMuPDF (C) on all 151 candidate reports, where they can be downloaded.
- **Transforms:** the same metric-normalisation step in pandas, Polars (Rust) and DuckDB SQL.
- **End to end:** a breakdown of where time goes per report. The expected finding, to be confirmed, is that LLM calls dominate, so caching and concurrency matter more than a faster language.

Write the results up in `docs/BENCHMARK.md`. This is done after Phase 6, only if time allows.

## 12. Immediate next steps

1. ~~Phase 0 repo setup and bug fixes~~ **Done 2026-12-06**: `uv` project, `esg` CLI (`status`, `fetch`, `check-llm`), registry migration, manifest, 8 passing tests. Gemini key verified with `make check-llm`.
2. ~~Download the automatic reports~~ **Done**: Microsoft, Alphabet, JPMorgan Chase, Bank of America, Pfizer, Coca-Cola. Remaining: download Shell, BP, Johnson & Johnson and Unilever in a browser into `data/staging_drop/`, then run `make fetch`.
3. ~~Phase 2 parsing~~ **Done for the 6 downloaded reports (2026-12-06):** `esg parse` → DuckDB (`raw_toc`, `raw_pages`, `raw_tables`, `stg_chunks`, `parse_runs`); `esg dq` checks; `esg index` / `esg search` (Chroma + MiniLM, incremental by chunk ID). 434 pages → 1,517 chunks; re-runs skip unchanged PDFs.
   - **Parser decisions:**
     - Sections come from each PDF's outline (all 6 have one); there's a font-size fallback for PDFs without one.
     - Headers, footers and nav bars are removed only when a line is **both** in the top/bottom page band **and** repeats on at least 40% of pages. Unique footnotes, such as Coca-Cola's data-revision note, are kept.
     - Table cells are re-read with the page-text extractor, which avoids a ligature bug in the table extractor.
     - Chunks never cross pages, so citations stay exact.
   - **Known issues:**
     - (a) Semantic search is weak on finance terms ("financed emissions" returns tech Scope 3 pages). Planned fix: hybrid search, adding DuckDB full-text (BM25) and fusing ranks.
     - (b) Coca-Cola text has letter-spacing breaks ("se ction"). Needs a de-spacing pass or a different extraction mode for that file.
     - (c) Chart axis labels ("18M", "FY23") remain in the page text. The claim extractor must tolerate them.
     - (d) Only 4 tables were detected for Microsoft; its data tables are in a separate Data Fact Sheet. Consider adding that as a second document.
   - **Early validation signals:** Microsoft p. 5 states total emissions are up 23.4% vs its 2020 baseline (relevant to I6). Alphabet reports an "ambition-based" emissions figure alongside the standard inventory (relevant to I8, selective framing).
4. ~~Hybrid search~~ **Done**: DuckDB FTS (BM25) + Chroma fused with RRF (k=60); fixes known issue (a).
5. ~~Phase 3 extraction~~ **Done for 6 reports**: prompt `claims-v3` (v1→v3 fixed: % changes recorded as intensity, GW recorded as a share, dropped magnitude words); 183 batches, 0.77M tokens, disk-cached by prompt version. 598 verified claims, 1,510 metrics.
6. ~~Phase 5 indicators~~ **Done**: I1–I11, insufficient-evidence rule (min 3 observations), GRI, severity per flag. Fixes found by reading outputs: I9 compared sibling line items (now grouped by label); I6 mixed sub-categories, targets and $ units (now headline lines, filters and sign correction).
7. ~~Phase 4 eval (automatic parts)~~ **Done**: known cases 5/6 (see METHODOLOGY), stability 0.74 / 0.96. **Open:** human gold-set labelling in the Review queue.
8. ~~Phase 6–7 dashboard and chat~~ **Done**: 8 Streamlit pages (overview, drill-down with PDF highlight, claims, metrics, peer compare, cited chat with refusal, review queue, methodology), AppTest smoke tests.
9. **Remaining:**
   - Download Shell, BP, J&J and Unilever manually, then run `make pipeline`.
   - Label the gold set and report precision.
   - Phase 8 polish: demo GIF, deployment.
