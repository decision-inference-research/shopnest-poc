"""Shared WS1 fakes. No test here touches the network or needs an API key.

HQ27 policy (tests/contracts/test_workflow_policy.py): importing the test suite
must not import real provider modules or load .env. So nothing here imports
backend.config, backend.decisions.jev or dotenv at module level; the Jev client is
imported lazily inside jev_provider(), and HTTP tests build the shared host with
injected fake services.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional

import httpx
import pytest

from backend.common import contract_v1
from backend.common.contracts import Decision, GenerationRequest, OperationRequest, ProviderInfo, Ticket
from backend.common.openai_chat import OpenAIChatModel
from backend.decisions.questions import MISSING_INFO_QUESTIONS, SIGNAL_QUESTIONS

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / "ws1" / name).read_text(encoding="utf-8"))


def ticket(desc: str = "Order SNX-1234 has not arrived; please check status.", tid: str = "TKT-001") -> Ticket:
    return Ticket(schema_version="ticket.v1", support_ticket_id=tid, support_ticket_desc=desc)


def op_request(desc: str = "Order SNX-1234 has not arrived; please check status.", tid: str = "TKT-001", rid: str = "run-001") -> OperationRequest:
    return OperationRequest(schema_version="request.v1", request_id=rid, ticket=ticket(desc, tid))


def decision(**overrides) -> Decision:
    base = dict(
        provider=ProviderInfo(id="typesafe-jev", version="jev-1.13.0"),
        issue_type="delivery_issue",
        customer_intent="status_update",
        next_action="check_order_status",
        needs_clarification=False,
        missing_information=[],
        uncertainty_reasons=[],
    )
    base.update(overrides)
    return Decision(**base)


_clean_decision = decision  # gen_request's `decision` parameter shadows the helper


def gen_request(
    desc: str = "Order SNX-1234 has not arrived; please check status.",
    tid: str = "TKT-001",
    rid: str = "run-001",
    decision: Optional[Decision] = None,
) -> GenerationRequest:
    """HQ27 requires a decision on generation requests; default to a clean one."""
    return GenerationRequest(schema_version="request.v1", request_id=rid, ticket=ticket(desc, tid), decision=decision or _clean_decision())


def assert_conforms(operation: str, request, result) -> None:
    """Run a real WS1 result through HQ27's validate_result (raises ContractViolation if not)."""
    req = request.model_dump(mode="json") if hasattr(request, "model_dump") else request
    res = result.model_dump(mode="json") if hasattr(result, "model_dump") else result
    contract_v1.validate_result(operation, req, res)


# ---------------------------------------------------------------- Jev fakes


def jev_body(
    issue: str = "delivery_issue",
    issue_conf: float = 0.9,
    issue_probs: Optional[dict] = None,
    intent: str = "status_update",
    intent_conf: float = 0.9,
    action: str = "check_order_status",
    action_conf: float = 0.9,
    nouls: Optional[dict] = None,
    model: str = "jev-1.13.0",
) -> dict:
    noul_values = {"needs_clarification": 0.05, **{k: 0.05 for k in {**MISSING_INFO_QUESTIONS, **SIGNAL_QUESTIONS}}}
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


def jev_provider(handler, seen: Optional[list] = None):
    from backend.decisions.jev import JevConfig, JevDecisionProvider  # lazy: see module docstring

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
