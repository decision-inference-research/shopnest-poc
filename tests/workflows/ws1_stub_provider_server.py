"""Serve the real WS1 FastAPI app with faked Jev and OpenAI providers (HQ06 consumer check).

Only the two external model APIs are replaced (httpx.MockTransport, same pattern as
tests/conftest.py). Everything WS1 does itself runs for real: request validation,
Jev answer mapping, uncertainty reasons, generation flow, grounding guards and the
result.v1 envelope. This lets the n8n orchestrator run its live path end to end
without API keys. Model versions are labelled "STUB-not-live" so nobody mistakes
these outputs for real model output.

Run (from the repo root, with the WS1 venv):
    .venv/bin/python tests/workflows/ws1_stub_provider_server.py --port 8000

Ticket text picks the faked behaviour:
    "not working" / fewer than 6 words  -> Jev: unclear, clarification needed
    "STUB:refund-claim"                 -> OpenAI draft claims a refund was processed (guard fires)
    anything else                       -> Jev: delivery_issue / status_update / check_order_status
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app import create_app  # noqa: E402
from backend.common.openai_chat import OpenAIChatModel  # noqa: E402
from backend.config import Services  # noqa: E402
from backend.decisions.jev import JevConfig, JevDecisionProvider  # noqa: E402
from backend.decisions.questions import MISSING_INFO_QUESTIONS, SIGNAL_QUESTIONS  # noqa: E402
from backend.decisions.service import DecisionService  # noqa: E402
from backend.generation.base import GenerationSettings  # noqa: E402
from backend.response.service import ResponseService  # noqa: E402
from backend.summary.service import SummaryService  # noqa: E402

JEV_MODEL = "jev-STUB-not-live"
OPENAI_MODEL = "gpt-4o-mini-STUB-not-live"


def _ticket_text(payload: dict) -> str:
    state = payload.get("state")
    if isinstance(state, dict):
        return str(state.get("support_ticket", ""))
    return str(state or "")


def _is_vague(text: str) -> bool:
    return "not working" in text.lower() or len(text.split()) < 6


def _choice(label: str, conf: float) -> dict:
    return {"type": "choice", "choice": label, "probabilities": {label: conf}, "confidence": conf}


def jev_handler(request: httpx.Request) -> httpx.Response:
    payload = json.loads(request.content)
    vague = _is_vague(_ticket_text(payload))
    nouls = {"needs_clarification": 0.92 if vague else 0.05}
    nouls.update({k: (0.9 if vague else 0.05) for k in MISSING_INFO_QUESTIONS})
    nouls.update({k: 0.05 for k in SIGNAL_QUESTIONS})
    answers = {
        "issue_type": _choice("unknown" if vague else "delivery_issue", 0.9),
        "customer_intent": _choice("unknown" if vague else "status_update", 0.9),
        "next_action": _choice("request_clarification" if vague else "check_order_status", 0.9),
    }
    answers.update({k: {"type": "noul", "noul": v} for k, v in nouls.items()})
    return httpx.Response(200, json={"model": JEV_MODEL, "answers": answers, "usage": {"input_tokens": 0, "output_tokens": 0}})


def openai_handler(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    schema = body["response_format"]["json_schema"]["name"]
    user = [m for m in body.get("messages", []) if m.get("role") == "user"]
    prompt = user[-1]["content"] if user else ""
    vague = "not working" in prompt.lower()
    if schema == "agent_summary":
        if vague:
            content = {"summary": "Customer says something is not working and asks for help, without naming the order, product or problem.", "unknowns": ["order number", "product involved", "description of the problem"]}
        else:
            content = {"summary": "Customer reports order SNX-1234 has not arrived and asks for a status update.", "unknowns": ["tracking status"]}
    else:
        if "STUB:refund-claim" in prompt:
            text = "Good news: we have processed your refund for order SNX-1234 and it will arrive within 24 hours."
        elif vague:
            text = "I'm sorry something isn't working. Could you share your order number, the product affected and what is going wrong?"
        else:
            text = "I'm sorry your order SNX-1234 hasn't arrived. Our team will look into the shipment with the carrier and update you with what we find."
        content = {"response": text, "unknowns": []}
    reply = {"model": OPENAI_MODEL, "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(content), "refusal": None}}]}
    return httpx.Response(200, json=reply)


def build_services() -> Services:
    jev = JevDecisionProvider(JevConfig(api_key="stub", model="jev-latest", transport=httpx.MockTransport(jev_handler)))
    chat = OpenAIChatModel("stub", "gpt-4o-mini", transport=httpx.MockTransport(openai_handler))
    return Services(
        decisions=DecisionService(jev),
        summaries=SummaryService(chat, GenerationSettings(0.2, 300)),
        responses=ResponseService(chat, GenerationSettings(0.4, 500)),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run(create_app(build_services()), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
