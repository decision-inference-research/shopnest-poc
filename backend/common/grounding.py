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
    r"|skull|arms?|legs?|foot|feet|hands?|back|neck|head|face|eyes?|bones?|lips?|chin|forehead|palms?|shins?"
)
_PERSON_ONLY_BODY = r"wrists?|ankles?|fingers?|toes?|ribs?|nose|knees?|hips?|collarbones?|skull"  # rarely an object part
# Object parts named after body parts: "a broken wrist strap" is not an injury.
_NOT_OBJECT = r"(?!\s+(?:straps?|bands?|rests?|guards?|supports?|braces?|caps?|cones?|pads?|pieces?|joints?|covers?))"
_HURT_VERB = (
    r"broke|broken|fractur\w*|sprain\w*|dislocat\w*|twist(?:ed)?|bruis\w*|gash\w*|slic(?:e|ed)|smash\w*|crush\w*|pinch\w*"
    r"|jammed|cracked|cut|split"
)
# A person's possessive, including a named relation (PR #4 round 5, Leo P1): "my wrist", "my son's wrist".
_RELATION = (
    r"son|daughter|child|kid|baby|toddler|boy|girl|husband|wife|partner|mom|mum|mother|dad|father|brother|sister"
    r"|grandson|granddaughter|grandmother|grandfather|grandma|grandpa|niece|nephew|friend|neighbou?r"
)
_POSSESSIVE = rf"(?:my|his|her|their|our|your)\s+(?:(?:{_RELATION})['’]s\s+)?(?:(?:left|right|little|big)\s+)?"
# One rule for a body part in an injured state (PR #4 round 5, Leo P1; replaces two drifting branches):
# possessive + body part + optional auxiliary or modal + up to two adverbs + one shared participle set.
# "my wrist broke", "my son's arm is broken", "my wrist might be badly broken", "may have broken", "is now cracked".
# The auxiliary or participle must follow the body part directly, so "my hand mixer broke" never matches,
# and only a participle counts, so "my wrist could break" (possible future harm) does not.
_AUX = r"(?:(?:is|was|were|are|am|has|had|have)(?:\s+been)?|gets?|got|started|kept|(?:may|might|could|must)\s+(?:be|have(?:\s+been)?))"
_ADVERB = r"(?:\w+ly|now|also|still|very|so|quite|already|even|just|all)"
_STATE = (
    r"broken|broke|fractured|sprained|dislocated|bruised|swollen|swelled|cut|cracked|split|snapped|twisted"
    r"|bled|bleeding|burned|burnt|scalded|crushed|smashed|gashed|injured"
)
_INJURY_TERMS = (
    rf"(?:{_HURT_VERB})\s+{_POSSESSIVE}(?:{_BODY})"  # broke my wrist, cut her finger, cracked my head
    rf"|(?:{_HURT_VERB})\s+(?:a|an|one|two|three|four|five|several|both|some|\d+)\s+(?:(?:left|right)\s+)?"
    rf"(?:{_PERSON_ONLY_BODY}|bones?){_NOT_OBJECT}"  # I broke a rib, fractured two toes
    rf"|(?:broken|fractured|sprained|dislocated|bruised)\s+(?:(?:left|right)\s+)?(?:{_PERSON_ONLY_BODY}){_NOT_OBJECT}"  # a broken wrist
    rf"|{_POSSESSIVE}(?:{_BODY})\s+(?:{_AUX}\s+)?(?:{_ADVERB}\s+){{0,2}}(?:{_STATE})"
    # The noun: "a hairline fracture in my wrist", "a fracture of the wrist", "my wrist fracture".
    rf"|fractures?\s+(?:in|of|to|on)\s+(?:{_POSSESSIVE}(?:{_BODY})|(?:the|a|an)\s+(?:{_PERSON_ONLY_BODY}){_NOT_OBJECT})"
    rf"|{_POSSESSIVE}(?:{_BODY})\s+(?:fractures?|breaks?|sprains?)"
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


# Someone was actually hurt, as opposed to a hazard or a fear of harm ("scared it causes an injury"). When the
# ticket reports an injury, a hazard word alone ("caught fire") does not surface it (PR #4 round 5, Leo P2).
_PERSON_OBJECT = rf"me|him|her|them|us|myself|himself|herself|themselves|{_POSSESSIVE}(?:{_BODY}|{_RELATION})\b"
INJURY_TERMS = (
    rf"{_INJURY_TERMS}"
    r"|injured|hospital\w*|bleed\w*|bled|scald\w*|electrocuted"
    r"|(?:was|were|got|been|is|are|am|badly|seriously|severely)\s+(?:hurt|burned|burnt)"
    rf"|(?:hurt|burned|burnt|cut|scalded|shocked)\s+(?:{_PERSON_OBJECT})"
)
INJURY_RE = re.compile(rf"\b(?:{INJURY_TERMS})\b", re.IGNORECASE)


def mentions_injury(ticket_text: str) -> bool:
    return bool(INJURY_RE.search(ticket_text))


# Fixed decision.v1 uncertainty reasons for signals the canonical labels cannot carry. The decision
# provider writes them; downstream guards match them exactly. Any uncertainty reason forces review.
ESCALATION_REASON = "Escalation recommended: legal, regulatory, payment-dispute, safety or repeated-contact signal."
OUT_OF_SCOPE_REASON = "Ticket may not be about a ShopNest order."


def word_count(text: str) -> int:
    return len(text.split())
