"""Minimal evidence-first extraction for bulk intake v1."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ExtractedClaim:
    claim_type: str
    value: str
    event_date: str
    quote: str


_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|[12]\d{3})\b")
_TYPE_HINTS = {
    "BIRTH": ("birth", "nacimiento", "nac", "baut"),
    "DEATH": ("death", "defunc", "obito", "fallec"),
    "MARRIAGE": ("marriage", "matrimon", "casam", "boda"),
}


def detect_claim_type(text: str, *, default: str = "BIRTH") -> str:
    lowered = text.lower()
    for claim_type, hints in _TYPE_HINTS.items():
        if any(h in lowered for h in hints):
            return claim_type
    return default


def extract_claims(text: str, *, default_claim_type: str = "BIRTH") -> list[ExtractedClaim]:
    claim_type = detect_claim_type(text, default=default_claim_type)
    claims: list[ExtractedClaim] = []
    for m in _DATE_RE.finditer(text):
        value = m.group(1)
        start = max(0, m.start() - 60)
        end = min(len(text), m.end() + 60)
        quote = " ".join(text[start:end].split())
        claims.append(
            ExtractedClaim(claim_type=claim_type, value=value, event_date=value, quote=quote)
        )
    if not claims and text.strip():
        quote = " ".join(text[:200].split())
        claims.append(ExtractedClaim(claim_type=claim_type, value="", event_date="", quote=quote))
    # dedupe by type+value+date
    seen: set[tuple[str, str, str]] = set()
    out: list[ExtractedClaim] = []
    for c in claims:
        key = (c.claim_type, c.value, c.event_date)
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out
