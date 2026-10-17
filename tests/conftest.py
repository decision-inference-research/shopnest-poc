"""Shared fakes. No test here touches the network or needs an API key."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional

import httpx
import pytest

from backend.common.contracts import Decision, GenerationRequest, OperationRequest, ProviderInfo, Ticket
from backend.common.openai_chat import OpenAIChatModel
from backend.decisions.jev import JevConfig, JevDecisionProvider
from backend.decisions.questions import MISSING_INFO_QUESTIONS

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / "ws1" / name).read_text(encoding="utf-8"))


def ticket(desc: str = "Order SNX-1234 has not arrived; please check status.", tid: str = "TKT-001") -> Ticket:
    return Ticket(schema_version="ticket.v1", support_ticket_id=tid, support_ticket_desc=desc)


def op_request(desc: str = "Order SNX-1234 has not arrived; please check status.", tid: str = "TKT-001", rid: str = "run-001") -> OperationRequest:
    return OperationRequest(schema_version="request.v1", request_id=rid, ticket=ticket(desc, tid))


def gen_request(desc: str = "Order SNX-1234 has not arrived; please check status.", tid: str = "TKT-001", rid: str = "run-001", decision: Optional[Decision] = None) -> GenerationRequest:
    return GenerationRequest(schema_version="request.v1", request_id=rid, ticket=ticket(desc, tid), decision=decision)


def decision(**overrides) -> Decision:
    base = dict(
        provider=ProviderInfo(id="typesafe-jev", version="jev-1.13.0"),
        issue_type="delivery_delay",
        customer_intent="delivery_or_status_update",
        next_action="investigate_shipment",
        needs_clarification=False,
        missing_information=[],
        uncertainty_reasons=[],
    )
    base.update(overrides)
    return Decision(**base)


# ---------------------------------------------------------------- Jev fakes


def jev_body(
    issue: str = "delivery_delay",
    issue_conf: float = 0.9,
    issue_probs: Optional[dict] = None,
    intent: str = "delivery_or_status_update",
    intent_conf: float = 0.9,
    action: str = "investigate_shipment",
    action_conf: float = 0.9,
    nouls: Optional[dict] = None,
    model: str = "jev-1.13.0",
) -> dict:
    noul_values = {"needs_clarification": 0.05, **{k: 0.05 for k in MISSING_INFO_QUESTIONS}}
    noul_values.update(nouls or {})

    def choice(label, conf, probs=None):
        return {"type": "choice", "choice": label, "probabilities": probs or {label: conf}, "confidence": conf}

    answers = {
        "issue_type": choice(issue, issue_conf, issue_probs),
        "customer_intent": choice(intent, intent_conf),
        "next_action": choice(action, action_conf),
    }
    answers.update({k: {"type": "noul", "noul": v} for k, v in noul_values.items()})
    return {"model": model, "answers": answers, "usage": {"input_tokens": 300, "output_tokens": 40}}


def transport(handler: Callable[[httpx.Request], httpx.Response], seen: Optional[list] = None) -> httpx.MockTransport:
    def wrapped(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return handler(request)

    return httpx.MockTransport(wrapped)


def json_response(body, status: int = 200) -> Callable[[httpx.Request], httpx.Response]:
    return lambda request: httpx.Response(status, json=body)


def jev_provider(handler, seen: Optional[list] = None) -> JevDecisionProvider:
    return JevDecisionProvider(JevConfig(api_key="test-key", transport=transport(handler, seen)))


# ------------------------------------------------------------- OpenAI fakes


def openai_body(content, *, model: str = "gpt-4o-mini-2024-07-18", refusal: Optional[str] = None, finish: str = "stop") -> dict:
    raw = content if isinstance(content, str) or content is None else json.dumps(content)
    return {
        "model": model,
        "choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": raw, "refusal": refusal}}],
    }


def openai_model(handler, seen: Optional[list] = None) -> OpenAIChatModel:
    return OpenAIChatModel("test-key", "gpt-4o-mini", transport=transport(handler, seen))


def raise_timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("simulated timeout", request=request)


@pytest.fixture
def seen() -> list:
    return []
