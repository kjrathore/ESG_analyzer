.PHONY: setup setup-all test lint fmt status fetch check-llm pipeline app

setup:            ## core + LLM + dev tools
	uv sync --extra llm

setup-all:        ## everything incl. parsing/embeddings and dashboard (large: pulls torch)
	uv sync --all-extras

test:
	uv run pytest -q

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests

fmt:
	uv run ruff check --fix src tests
	uv run ruff format src tests

status:           ## which in-scope reports are present
	uv run esg status

fetch:            ## download auto reports, ingest manual ones from data/staging_drop/
	uv run esg fetch

check-llm:        ## one tiny Gemini call to verify key + model
	uv run esg check-llm

pipeline:         ## parse -> dq -> index -> extract -> score -> eval (cached, resumable)
	uv run esg parse
	uv run esg dq
	uv run esg index
	uv run esg extract
	uv run esg score
	uv run esg eval all

app:              ## launch the dashboard
	uv run streamlit run app/streamlit_app.py
