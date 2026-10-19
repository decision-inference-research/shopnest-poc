"""Deterministic grounding checks shared by the summary and response generators.

These never rewrite model output. They only add review reasons, so a human
agent looks at anything that might state a fact the ticket does not support.
"""

from __future__ import annotations

import re

ORDER_ID_RE = re.compile(r"\bSNX-?(\d+)\b", re.IGNORECASE)


def order_ids(text: str) -> set[str]:
    """Normalized ShopNest order numbers found in text (SNX4421 and snx-4421 both -> SNX-4421)."""
    return {f"SNX-{m.group(1)}" for m in ORDER_ID_RE.finditer(text)}


def unsupported_order_ids(generated: str, ticket_text: str) -> set[str]:
    """Order numbers the model wrote that do not appear in the ticket."""
    return order_ids(generated) - order_ids(ticket_text)


# Legal, regulatory or payment-dispute threats always get priority human review,
# whatever the decision provider said (live: ticket 11 bank dispute was not escalated).
THREAT_RE = re.compile(
    r"\b(?:bank\s+dispute|charge\s?backs?|dispute\s+(?:the|this|that|my|a)?\s*(?:charge|transaction|payment)s?"
    r"|dispute\b[^.?!]{0,40}\bbank|attorneys?|lawyers?|su(?:e|ed|ing)|legal\s+action|FTC|BBB"
    r"|better\s+business\s+bureau|consumer\s+(?:protection|rights)|attorney\s+general)\b",
    re.IGNORECASE,
)


def mentions_threat(ticket_text: str) -> bool:
    return bool(THREAT_RE.search(ticket_text))


# Safety language in a ticket (live: ticket 22 "scared ... causes an injury"). Only electric-shock
# phrasing counts as a shock: "genuinely shocking" service is not a hazard (live: ticket 10).
# Widened after review (PR #4 finding P1-1): hurt, hospital, overheating, melting, electrocution,
# explosions (not "explore"/"exploit"), "shocks me", scalds, "cut me", bleeding, choking.
# Common injury descriptions (PR #4 round 3, P1): "a broken wrist", "broke my arm", "my ankle is sprained",
# concussions, lacerations, stitches, emergency care. "Broken" only counts next to a body part, so a broken
# link, lid, promise or tracking page never arms the gate; parts that also name object pieces (leg, arm,
# hand, back, teeth, ...) only count after a person's possessive ("broke my leg", not "a broken table leg").
_BODY = (
    r"wrists?|ankles?|fingers?|thumbs?|toes?|ribs?|nose|tooth|teeth|knees?|hips?|jaw|collarbones?|shoulders?|elbows?"
    r"|skull|arms?|legs?|foot|feet|hands?|back|neck|head|face|eyes?|bones?"
)
_PERSON_ONLY_BODY = r"wrists?|ankles?|fingers?|toes?|ribs?|nose|knees?|hips?|collarbones?|skull"  # rarely an object part
_HURT_VERB = r"broke|broken|fractur\w*|sprain\w*|dislocat\w*|twist(?:ed)?|bruis\w*|gash\w*|slic(?:e|ed)|smash\w*|crush\w*|pinch\w*|jammed"
_POSSESSIVE = r"(?:my|his|her|their|our|your)\s+(?:(?:left|right|little|big)\s+)?"
_INJURY_TERMS = (
    rf"(?:{_HURT_VERB})\s+{_POSSESSIVE}(?:{_BODY})"  # broke my wrist, sprained her ankle
    rf"|(?:broken|fractured|sprained|dislocated|bruised)\s+(?:(?:left|right)\s+)?(?:{_PERSON_ONLY_BODY})"
    r"(?!\s+(?:straps?|bands?|rests?|guards?|supports?|braces?|caps?|cones?|pads?|pieces?|joints?|covers?))"  # a broken wrist
    rf"|{_POSSESSIVE}(?:{_BODY})\s+(?:(?:is|was|were|are|got|has\s+been|had\s+been)\s+(?:\w+\s+)?|(?:may|might|could)\s+(?:be|have\s+been)\s+)"
    r"(?:broken|fractured|sprained|dislocated|bruised|swollen|cut)"  # my ankle is sprained
    # Body part as the subject (PR #4 round 4, P1): "my wrist broke", "his arm snapped", "my finger is bleeding".
    # The verb must follow the body part directly, so "my hand mixer broke" / "my back panel cracked" never match.
    rf"|{_POSSESSIVE}(?:{_BODY})\s+(?:(?:is|was|has|had|just|got|started|kept)\s+)?"
    r"(?:broke|snapped|cracked|fractured|twisted|dislocated|bled|bleeding|swelled|swollen)"
    r"|concuss\w*|lacerat\w*|sprain(?:s|ed)?|(?:needed|need|needs|got|getting|required|requires)\s+stitches"
    r"|emergency\s+room|urgent\s+care|ambulance|paramedics?|black\s+eye"
    r"|(?:went|go|going|taken|rushed)\s+to\s+(?:the\s+)?(?:doctor|ER)"
)
SAFETY_TERMS = (
    r"injur\w*|scared|unsafe|smok\w*|spark\w*|burn\w*|fire"
    r"|hurt\w*|hospital\w*|overheat\w*|melt\w*|electrocut\w*|explo(?:d|s)\w*|scald\w*|bleed\w*|bled|chok\w*"
    r"|electric(?:al)?\s+shocks?|(?:gave|gives|give|got|get|getting)\s+(?:me\s+)?(?:an?\s+)?(?:electric\s+)?shocks?"
    r"|shock(?:s|ed)\s+(?:me|us|my)|got\s+shocked|cut\s+(?:me|my)"
    rf"|{_INJURY_TERMS}"
)
SAFETY_RE = re.compile(rf"\b(?:{SAFETY_TERMS})\b", re.IGNORECASE)


def mentions_safety_risk(ticket_text: str) -> bool:
    return bool(SAFETY_RE.search(ticket_text))


# Fixed decision.v1 uncertainty reasons for signals the canonical labels cannot carry. The decision
# provider writes them; downstream guards match them exactly. Any uncertainty reason forces review.
ESCALATION_REASON = "Escalation recommended: legal, regulatory, payment-dispute, safety or repeated-contact signal."
OUT_OF_SCOPE_REASON = "Ticket may not be about a ShopNest order."


def word_count(text: str) -> int:
    return len(text.split())
