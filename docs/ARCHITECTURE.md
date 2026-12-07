# Architecture

Two views of the pipeline. Green boxes are **built**; amber boxes are **in progress** (human gold-set labelling). Roadmap: [PLAN.md §8](PLAN.md).

## 1. High-level workflow

![High-level workflow](diagrams/workflow_high_level.png)

```mermaid
flowchart TB
    subgraph FOUND["① Data foundation"]
        direction LR
        A["Sustainability reports (PDF)<br/>FY2024 · 5 sectors"] --> B["Ingest<br/>download + verify"] --> C["Parse<br/>pages · sections · tables"] --> D[("DuckDB<br/>+ hybrid search index")]
    end
    subgraph ANA["② Analysis"]
        direction LR
        E["Extract<br/>claims + metrics (Gemini)<br/>quotes verified on the page"] --> F["Score<br/>11 risk indicators<br/>→ risk index"] --> G["Dashboard<br/>explore · compare · ask"] --> H["Human review<br/>confirm / dismiss"]
        H -. "labels" .-> I["Evaluate<br/>known cases · stability<br/>precision · recall"]
        I -. "tune prompts" .-> E
    end
    FOUND ==> ANA

    classDef done fill:#e6f4ea,stroke:#1e7b34,color:#0d3d1a;
    classDef wip fill:#fff6e0,stroke:#b7791f,color:#5a3d0a;
    class A,B,C,D,E,F,G,I done;
    class H wip;
```

**In one line:** reports are downloaded and checked, split into cited chunks, mined for claims and metrics, scored against transparent greenwashing indicators, and explored in a dashboard where a person makes the final call.

## 2. Component detail

![Component workflow](diagrams/workflow_components.png)

```mermaid
flowchart TB
    subgraph SRC["Sources"]
        direction LR
        REG["Registry CSV<br/>151 candidates · 10 in scope"]
        WEB["Publisher URLs<br/>auto download"]
        STG["data/staging_drop/<br/>manual downloads"]
        REG ~~~ WEB ~~~ STG
    end

    subgraph ING["Ingest · esg fetch"]
        direction LR
        DL["Download<br/>atomic .part write"] --> VER["Verify<br/>%PDF- signature · size"] --> MAN[("report_manifest.csv<br/>sha256 · pages")]
    end

    subgraph PAR["Parse · esg parse  →  DuckDB raw / stg layers"]
        direction LR
        PDF["PyMuPDF<br/>page text"] --> SEC["Sections<br/>PDF outline → breadcrumbs"] --> BOIL["Header/footer removal<br/>edge band ∧ repeats ≥40%"] --> CHK["Chunks ≤1,200 chars<br/>never cross a page"] --> RAW[("raw_pages · raw_tables<br/>stg_chunks · parse_runs")] --> DQ{"esg dq<br/>quality checks"}
    end

    subgraph RET["Retrieval · esg index / search"]
        direction LR
        EMB["MiniLM embeddings<br/>local · free"] --> CHR[("Chroma<br/>id = chunk_id")] --> HYB["Hybrid ranking<br/>+ DuckDB BM25"]
    end

    subgraph EXT["Extraction · Phase 3"]
        direction LR
        RL["Rate limiter 10 rpm<br/>retries + backoff"] --> LLM["Gemini 3.5 Flash-Lite<br/>structured output"] --> CACHE["Response cache<br/>chunk · prompt · model"] --> CLM[("stg_claims<br/>stg_metrics")]
    end

    subgraph SCO["Scoring · Phase 5"]
        direction LR
        W["scoring.yaml weights<br/>peer-group normalisation"] --> IND["Indicators I1–I11<br/>vagueness · offsets<br/>Scope 3 omission …"] --> MART[("mart_indicators<br/>mart_index")]
    end

    subgraph APP["Streamlit app · Phase 6–7"]
        direction LR
        OV["Overview<br/>heatmap · weight sliders"] --> DRL["Company drill-down<br/>cited PDF pages"] --> CHAT["Ask the report<br/>LangGraph RAG"] --> RQ["Review queue<br/>confirm / dismiss"]
    end

    subgraph EVA["Evaluation · Phase 4"]
        direction LR
        GOLD["Gold set<br/>~150 labelled claims"] --> MET["Precision · recall<br/>stability · known cases"]
    end

    SRC --> ING --> PAR
    PAR --> RET
    PAR -- "chunks" --> EXT
    RET -. "evidence lookup" .-> EXT
    EXT --> SCO --> APP
    RET -- "retrieval for chat" --> APP
    APP -. "review labels" .-> EVA
    EVA -. "prompt tuning" .-> EXT

    classDef done fill:#e6f4ea,stroke:#1e7b34,color:#0d3d1a;
    classDef wip fill:#fff6e0,stroke:#b7791f,color:#5a3d0a;
    class REG,WEB,STG,DL,VER,MAN,PDF,SEC,BOIL,CHK,RAW,DQ,EMB,CHR done;
    class HYB,RL,LLM,CACHE,CLM,W,IND,MART,OV,DRL,CHAT,MET done;
    class RQ,GOLD wip;
```

### Component notes

| Component | Key design choice | Why |
|---|---|---|
| Ingest | Checksums and page counts committed in `report_manifest.csv` | Reproducible: anyone can confirm they're analysing the same PDFs |
| Parse | Header/footer removal needs a line to be **both** in a top/bottom page band **and** repeated on many pages | Removes navigation bars without dropping unique footnotes (e.g. data revisions) |
| Parse | Chunks never cross a page | Every claim cites one exact page |
| Store | DuckDB in `raw → stg → mart` layers | Tabular questions (aggregates, trends, joins); one embedded file ships with the app |
| Retrieval | Chroma IDs = DuckDB chunk IDs | Incremental, idempotent indexing; vectors and rows always join |
| Retrieval | Hybrid BM25 + embeddings, fused with RRF | Small local embeddings miss domain terms like "financed emissions" |
| Extraction | Cache keyed by chunk, prompt version and model | Free-tier quota: re-runs cost nothing; a quota stop resumes where it left off |
| Scoring | Weights in config, adjustable in the UI | The ranking's sensitivity to the weights is visible, not hidden |
| Evaluation | Gold labels before indicator tuning | Tuning on unmeasured extraction would hide errors |
