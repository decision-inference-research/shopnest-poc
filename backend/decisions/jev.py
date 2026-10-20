"""Jev (TypeSafe System One) decision provider.

API: POST https://api.typesafe.ai/v1/systemone, Authorization: Bearer <key>,
body {model, state, questions}. See https://docs.typesafe.ai/api.md.

Raw httpx is used instead of the typesafe-sdk package so tests can inject a
fake transport and the native response mapping is explicit and unit-tested.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import httpx

from ..common.contracts import CUSTOMER_INTENTS, ISSUE_TYPES, NEXT_ACTIONS, Decision, ProviderInfo, Ticket
from ..common.envelope import ProviderError
from ..common.http_errors import post_json
from .questions import MISSING_INFO_QUESTIONS, SIGNAL_QUESTIONS, build_questions

JEV_URL = "https://api.typesafe.ai/v1/systemone"

# Routing thresholds. These are engineering choices awaiting approval (HQ02
# "label mapping" and threshold decisions), kept in one place on purpose.
CHOICE_CONFIDENCE_FLOOR = 0.60  # below this a label is reported as uncertain
SECONDARY_ISSUE_FLOOR = 0.30  # runner-up issue type at or above this is reported as a possible second issue
NOUL_YES = 0.50  # noul >= this counts as "yes"
NOUL_BORDERLINE = (0.35, 0.65)  # noul inside this band is reported as uncertain


@dataclass
class JevConfig:
    api_key: str
    model: str = "jev-latest"
    url: str = JEV_URL
    timeout: float = 20.0
    transport: Optional[httpx.BaseTransport] = field(default=None, repr=False)


class JevDecisionProvider:
    provider_id = "typesafe-jev"

    def __init__(self, config: JevConfig):
        if not config.api_key:
            raise ValueError("Jev API key is required")
        self._cfg = config
        self._headers = {"Authorization": f"Bearer {config.api_key}"}
        self._client = httpx.Client(timeout=config.timeout, transport=config.transport)

    def build_payload(self, ticket: Ticket) -> dict:
        return {
            "model": self._cfg.model,
            "state": {
                "company": "ShopNest, a large e-commerce marketplace",
                "support_ticket": ticket.support_ticket_desc,
            },
            "questions": build_questions(),
        }

    def decide(self, ticket: Ticket) -> Decision:
        body = post_json(
            self._client, self._cfg.url, headers=self._headers, payload=self.build_payload(ticket), provider="jev"
        )
        return map_jev_response(body, requested_model=self._cfg.model)


# ---------------------------------------------------------------------------
# Native response -> decision.v1
# ---------------------------------------------------------------------------


def _answer(answers: dict, key: str, kind: str) -> dict:
    ans = answers.get(key)
    if not isinstance(ans, dict):
        raise ProviderError("INVALID_PROVIDER_OUTPUT", f"jev answer '{key}' is missing")
    if ans.get("type") != kind:
        raise ProviderError("INVALID_PROVIDER_OUTPUT", f"jev answer '{key}' is not a {kind}")
    return ans


def _num(value, key: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not (0.0 <= value <= 1.0):
        raise ProviderError("INVALID_PROVIDER_OUTPUT", f"jev value for '{key}' is not a probability")
    return float(value)


def _choice(answers: dict, key: str, allowed: tuple[str, ...]) -> tuple[str, float, list[tuple[str, float]]]:
    ans = _answer(answers, key, "choice")
    label = ans.get("choice")
    if label not in allowed:
        raise ProviderError("INVALID_PROVIDER_OUTPUT", f"jev returned unknown {key} label: {label!r}")
    confidence = _num(ans.get("confidence"), f"{key}.confidence")
    probs = ans.get("probabilities") or {}
    if not isinstance(probs, dict):
        raise ProviderError("INVALID_PROVIDER_OUTPUT", f"jev probabilities for '{key}' are not an object")
    ranked = sorted(((str(k), _num(v, f"{key}.probabilities")) for k, v in probs.items()), key=lambda kv: -kv[1])
    return label, confidence, ranked


def map_jev_response(body: dict, *, requested_model: str) -> Decision:
    answers = body.get("answers")
    if not isinstance(answers, dict):
        raise ProviderError("INVALID_PROVIDER_OUTPUT", "jev response has no answers object")

    issue_type, issue_conf, issue_ranked = _choice(answers, "issue_type", ISSUE_TYPES)
    intent, intent_conf, intent_ranked = _choice(answers, "customer_intent", CUSTOMER_INTENTS)
    action, action_conf, action_ranked = _choice(answers, "next_action", NEXT_ACTIONS)

    uncertainty: list[str] = []
    for name, label, conf, ranked in (
        ("issue_type", issue_type, issue_conf, issue_ranked),
        ("customer_intent", intent, intent_conf, intent_ranked),
        ("next_action", action, action_conf, action_ranked),
    ):
        if conf < CHOICE_CONFIDENCE_FLOOR:
            runner = next(((k, p) for k, p in ranked if k != label), None)
            alt = f"; runner-up {runner[0]} p={runner[1]:.2f}" if runner else ""
            uncertainty.append(f"low {name} confidence ({conf:.2f}) for '{label}'{alt}")

    # Multi-issue tickets: report a strong runner-up issue type rather than hiding it.
    second = next(((k, p) for k, p in issue_ranked if k != issue_type), None)
    if second and second[1] >= SECONDARY_ISSUE_FLOOR and second[0] in ISSUE_TYPES:
        uncertainty.append(f"possible second issue: {second[0]} (p={second[1]:.2f})")

    missing: list[str] = []
    for key, q in MISSING_INFO_QUESTIONS.items():
        p = _num(_answer(answers, key, "noul").get("noul"), key)
        if p >= NOUL_YES:
            missing.append(q["label"])
        if NOUL_BORDERLINE[0] < p < NOUL_BORDERLINE[1]:
            uncertainty.append(f"borderline check '{key}' (p_yes={p:.2f})")

    clarify_p = _num(_answer(answers, "needs_clarification", "noul").get("noul"), "needs_clarification")
    if NOUL_BORDERLINE[0] < clarify_p < NOUL_BORDERLINE[1]:
        uncertainty.append(f"borderline check 'needs_clarification' (p_yes={clarify_p:.2f})")
    needs_clarification = clarify_p >= NOUL_YES or action == "request_clarification"

    # Signals the canonical labels cannot carry become fixed uncertainty reasons (they force review).
    for key, q in SIGNAL_QUESTIONS.items():
        p = _num(_answer(answers, key, "noul").get("noul"), key)
        if p >= NOUL_YES:
            uncertainty.append(q["reason"])
        if NOUL_BORDERLINE[0] < p < NOUL_BORDERLINE[1]:
            uncertainty.append(f"borderline check '{key}' (p_yes={p:.2f})")

    version = body.get("model")
    return Decision(
        provider=ProviderInfo(id=JevDecisionProvider.provider_id, version=version if isinstance(version, str) and version.strip() else requested_model),
        issue_type=issue_type,
        customer_intent=intent,
        next_action=action,
        needs_clarification=needs_clarification,
        missing_information=missing,
        uncertainty_reasons=uncertainty,
    )
