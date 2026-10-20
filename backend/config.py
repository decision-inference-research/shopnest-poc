"""Build the real WS1 services from environment variables (.env is loaded when called).

Only backend.app's live factory and scripts/live_smoke.py call this; importing the
shared host or the components never loads .env or provider clients. A missing key
never crashes the app: the affected operation returns PROVIDER_UNAVAILABLE.
Provider choice is explicit (DECISION_PROVIDER); nothing switches silently.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

from .common.openai_chat import OpenAIChatModel
from .components import Services
from .decisions.jev import JevConfig, JevDecisionProvider
from .decisions.openai_fallback import OpenAIDecisionProvider
from .decisions.service import DecisionService
from .generation.base import GenerationSettings
from .response.service import ResponseService
from .summary.service import SummaryService


def _f(name: str, default: float) -> float:
    return float(os.getenv(name, default))


def _i(name: str, default: int) -> int:
    return int(os.getenv(name, default))


def services_from_env() -> Services:
    load_dotenv()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    openai_model_name = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
    openai_timeout = _f("OPENAI_TIMEOUT_SECONDS", 30.0)
    openai_model = OpenAIChatModel(openai_key, openai_model_name, timeout=openai_timeout) if openai_key else None
    no_openai = "OPENAI_API_KEY is not set"

    provider_name = os.getenv("DECISION_PROVIDER", "jev").strip().lower()
    if provider_name == "jev":
        jev_key = os.getenv("TYPESAFE_API_KEY", "").strip()
        provider = (
            JevDecisionProvider(
                JevConfig(
                    api_key=jev_key,
                    model=os.getenv("JEV_MODEL", "jev-latest").strip(),
                    timeout=_f("JEV_TIMEOUT_SECONDS", 20.0),
                )
            )
            if jev_key
            else None
        )
        decisions = DecisionService(provider, not_configured_reason="TYPESAFE_API_KEY is not set")
    elif provider_name == "openai":
        provider = OpenAIDecisionProvider(openai_model) if openai_model else None
        decisions = DecisionService(provider, not_configured_reason=no_openai)
    else:
        decisions = DecisionService(None, not_configured_reason=f"unknown DECISION_PROVIDER '{provider_name}'")

    summaries = SummaryService(
        openai_model,
        GenerationSettings(_f("SUMMARY_TEMPERATURE", 0.2), _i("SUMMARY_MAX_TOKENS", 300)),
        not_configured_reason=no_openai,
    )
    responses = ResponseService(
        openai_model,
        GenerationSettings(_f("RESPONSE_TEMPERATURE", 0.4), _i("RESPONSE_MAX_TOKENS", 500)),
        not_configured_reason=no_openai,
    )
    return Services(decisions=decisions, summaries=summaries, responses=responses)
