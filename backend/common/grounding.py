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


def word_count(text: str) -> int:
    return len(text.split())
