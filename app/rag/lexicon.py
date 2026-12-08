"""A small, finance-flavoured tone lexicon (in the spirit of Loughran-McDonald).

It gives a deterministic, explainable tone score per transcript. We report it next
to the LLM's sentiment label. If the two point in opposite directions, the agent
is told to say so rather than pick one silently.
"""

from __future__ import annotations

import re

POSITIVE = {
    "strong", "growth", "grew", "robust", "healthy", "confident", "confidence", "momentum", "record",
    "improve", "improved", "improving", "expansion", "expanded", "win", "wins", "won", "resilient",
    "opportunity", "opportunities", "optimistic", "accelerate", "recovery", "demand", "best", "solid",
}
NEGATIVE = {
    "decline", "declined", "weak", "weakness", "slowdown", "pressure", "headwind", "headwinds", "cautious",
    "uncertainty", "uncertain", "delay", "delays", "delayed", "softness", "soft", "cut", "cuts", "risk",
    "risks", "volatility", "challenging", "challenges", "impact", "impacted", "deferral", "tariffs", "loss",
}


def tone_score(text: str) -> float:
    """(pos - neg) / (pos + neg), in [-1, 1]; 0 if no tone words."""
    words = re.findall(r"[a-z]+", text.lower())
    pos = sum(w in POSITIVE for w in words)
    neg = sum(w in NEGATIVE for w in words)
    return round((pos - neg) / (pos + neg), 3) if pos + neg else 0.0
