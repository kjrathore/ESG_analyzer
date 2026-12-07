"""Gemini chat model factory. Provider and model come from configs/models.yaml."""

from __future__ import annotations

import os

from esg_analyzer.config import load_yaml


class MissingAPIKeyError(RuntimeError):
    pass


def get_chat_model(role: str = "extraction"):
    """Return a LangChain chat model for the given role ("extraction" or "chat")."""
    from langchain_core.rate_limiters import InMemoryRateLimiter
    from langchain_google_genai import ChatGoogleGenerativeAI

    cfg = load_yaml("models")
    role_cfg = cfg[role]
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise MissingAPIKeyError("GEMINI_API_KEY is not set. Copy .env.example to .env and add it.")

    rpm = role_cfg.get("requests_per_minute")
    limiter = InMemoryRateLimiter(requests_per_second=rpm / 60) if rpm else None
    kwargs = {}
    if role_cfg.get("temperature") is not None:  # newer Gemini models ignore it; omit when null
        kwargs["temperature"] = role_cfg["temperature"]
    return ChatGoogleGenerativeAI(
        model=role_cfg["model"],
        max_retries=role_cfg.get("max_retries", 3),
        google_api_key=api_key,
        rate_limiter=limiter,
        **kwargs,
    )


def smoke_test() -> str:
    """One tiny structured-output call: proves the key, the model name and schema output."""
    from pydantic import BaseModel

    class Probe(BaseModel):
        claim_type: str
        quantified: bool

    llm = get_chat_model("extraction").with_structured_output(Probe)
    out = llm.invoke(
        "Classify this ESG sentence. claim_type is one of TARGET, ACHIEVEMENT, ASPIRATION. "
        "Sentence: 'We will cut Scope 1 emissions 50% by 2030 from a 2019 baseline.'"
    )
    return f"model={load_yaml('models')['extraction']['model']} -> {out!r}"
