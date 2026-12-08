"""Single place where chat models are built, so the provider is a config switch."""

from __future__ import annotations

from functools import lru_cache

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from app.core.config import get_settings


@lru_cache
def get_chat_model() -> BaseChatModel:
    s = get_settings()
    return init_chat_model(
        s.llm_model,
        model_provider=s.llm_provider,
        temperature=s.llm_temperature,
        timeout=s.llm_timeout_s,
        max_retries=s.llm_max_retries,
    )


def model_name() -> str:
    s = get_settings()
    return f"{s.llm_provider}:{s.llm_model}"
