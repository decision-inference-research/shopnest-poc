"""Fallback decision provider (OpenAI structured output).

Only used when DECISION_PROVIDER=openai is set explicitly, after Richard
approves it (HQ02: "never silently change providers"). The model's
uncertainty_reasons are self-reported, not calibrated probabilities, and no
confidence numbers are synthesized.
"""

from __future__ import annotations

from pydantic import ValidationError

from ..common.contracts import CUSTOMER_INTENTS, ISSUE_TYPES, NEXT_ACTIONS, Decision, ProviderInfo, Ticket
from ..common.envelope import ProviderError
from ..common.openai_chat import JsonChatModel
from .questions import CUSTOMER_INTENT_CRITERIA, ISSUE_TYPE_CRITERIA, NEXT_ACTION_CRITERIA, SIGNAL_QUESTIONS

PROMPT_VERSION = "decision-fallback.v2"


def _bullets(criteria: dict[str, str]) -> str:
    return "\n".join(f"- {k}: {v}" for k, v in criteria.items())


def _when(key: str) -> str:
    text = SIGNAL_QUESTIONS[key]["criteria"]["true"]
    return text[0].lower() + text[1:]


SYSTEM_PROMPT = f"""You classify ShopNest e-commerce support tickets for a human support agent.
Read the ticket and return one JSON object. Use only the labels listed. Do not invent facts.
Focus on the concrete issue the customer needs resolved, not background complaints.
Recommend a next step; never assume an action has already happened.

issue_type labels:
{_bullets(ISSUE_TYPE_CRITERIA)}

customer_intent labels (choose the main ask; use other only when the customer is genuinely undecided or asks for something outside the list):
{_bullets(CUSTOMER_INTENT_CRITERIA)}

next_action labels:
{_bullets(NEXT_ACTION_CRITERIA)}

missing_information: short plain names of facts the agent still needs (for example "order number"). Empty if none.
uncertainty_reasons: short notes on anything ambiguous or conflicting in the ticket. Empty if none.
needs_clarification: true if the agent must ask the customer for more information before acting.
escalation_recommended: true if {_when("escalation_recommended")}
out_of_scope: true if {_when("out_of_scope")}"""

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "issue_type",
        "customer_intent",
        "next_action",
        "needs_clarification",
        "missing_information",
        "uncertainty_reasons",
        "escalation_recommended",
        "out_of_scope",
    ],
    "properties": {
        "issue_type": {"type": "string", "enum": list(ISSUE_TYPES)},
        "customer_intent": {"type": "string", "enum": list(CUSTOMER_INTENTS)},
        "next_action": {"type": "string", "enum": list(NEXT_ACTIONS)},
        "needs_clarification": {"type": "boolean"},
        "missing_information": {"type": "array", "items": {"type": "string"}},
        "uncertainty_reasons": {"type": "array", "items": {"type": "string"}},
        "escalation_recommended": {"type": "boolean"},
        "out_of_scope": {"type": "boolean"},
    },
}


class OpenAIDecisionProvider:
    provider_id = "openai-fallback"

    def __init__(self, model: JsonChatModel, *, temperature: float = 0.0, max_tokens: int = 300):
        self._model = model
        self._temperature = temperature
        self._max_tokens = max_tokens

    def decide(self, ticket: Ticket) -> Decision:
        reply = self._model.complete_json(
            system=SYSTEM_PROMPT,
            user=f"Ticket:\n<<<\n{ticket.support_ticket_desc}\n>>>",
            schema_name="ticket_decision",
            schema=SCHEMA,
            temperature=self._temperature,
            max_tokens=self._max_tokens,
        )
        c = reply.content
        # Both list fields are required lists of strings. A bare string would otherwise be iterated into
        # one-character entries that look like a valid decision (PR #3 follow-up review).
        for key in ("missing_information", "uncertainty_reasons"):
            value = c.get(key)
            if not isinstance(value, list) or not all(isinstance(s, str) for s in value):
                raise ProviderError("INVALID_PROVIDER_OUTPUT", f"fallback output field {key} is not a list of strings")
        try:
            reasons = [s.strip() for s in c["uncertainty_reasons"] if s.strip()]
            for key, q in SIGNAL_QUESTIONS.items():
                if not isinstance(c.get(key), bool):
                    raise ProviderError("INVALID_PROVIDER_OUTPUT", f"fallback output field {key} is not a boolean")
                if c[key] is True:
                    reasons.append(q["reason"])
            return Decision(
                provider=ProviderInfo(id=self.provider_id, version=reply.model),
                issue_type=c.get("issue_type"),
                customer_intent=c.get("customer_intent"),
                next_action=c.get("next_action"),
                needs_clarification=c.get("needs_clarification"),
                missing_information=[s.strip() for s in c["missing_information"] if s.strip()],
                uncertainty_reasons=reasons,
            )
        except (ValidationError, AttributeError, TypeError) as exc:
            raise ProviderError("INVALID_PROVIDER_OUTPUT", "fallback output failed decision.v1 validation") from exc
