"""Strict Mode B matching for bulk document intake (v1)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PersonCandidate:
    person_id: str
    normalized_name: str
    birth_year: int | None
    places: tuple[str, ...] = ()
    dates: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ExtractedFact:
    name: str | None
    birth_year: int | None
    places: tuple[str, ...] = ()
    dates: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class MatchDecision:
    status: str  # confident | ambiguous | unmatched
    person_ids: tuple[str, ...]
    reason: str


def normalize_person_name(name: str) -> str:
    """Normalize name for matching.

    Unicode normalization, case-fold, trim/collapse spaces, remove diacritics,
    ignore punctuation.
    """
    value = unicodedata.normalize("NFKC", name or "")
    value = "".join(
        ch for ch in unicodedata.normalize("NFKD", value) if not unicodedata.combining(ch)
    )
    value = value.casefold()
    value = value.replace("-", " ")
    value = value.replace("'", " ").replace("’", " ").replace(".", " ")  # noqa: RUF001
    value = re.sub(r"[^\w\s]", " ", value, flags=re.UNICODE)
    return re.sub(r"\s+", " ", value).strip()


def _years_close(left: int | None, right: int | None, tolerance: int = 1) -> bool:
    if left is None or right is None:
        return False
    return abs(int(left) - int(right)) <= tolerance


def _has_corroborator(fact: ExtractedFact, candidate: PersonCandidate) -> bool:
    fact_places = {normalize_person_name(p) for p in fact.places if p and normalize_person_name(p)}
    cand_places = {
        normalize_person_name(p) for p in candidate.places if p and normalize_person_name(p)
    }
    if fact_places and cand_places and (fact_places & cand_places):
        return True
    fact_dates = {str(d).strip() for d in fact.dates if str(d).strip()}
    cand_dates = {str(d).strip() for d in candidate.dates if str(d).strip()}
    return bool(fact_dates and cand_dates and (fact_dates & cand_dates))


def match_existing_people(fact: ExtractedFact, candidates: list[PersonCandidate]) -> MatchDecision:
    """Strict Mode B matching. Never matches on year-only signal."""
    name = normalize_person_name(fact.name or "")
    if not name or fact.birth_year is None:
        return MatchDecision("unmatched", (), "missing name or birth year")

    name_matches: list[PersonCandidate] = []
    for cand in candidates:
        if normalize_person_name(cand.normalized_name) == name:
            name_matches.append(cand)
    if not name_matches:
        return MatchDecision("unmatched", (), "no normalized full-name match")

    confident = [
        c for c in name_matches if _years_close(fact.birth_year, c.birth_year, tolerance=1)
    ]
    if len(confident) == 1:
        c = confident[0]
        return MatchDecision(
            "confident",
            (c.person_id,),
            f"normalized full name + birth year within ±1 ({fact.birth_year} ~ {c.birth_year})",
        )
    if len(confident) > 1:
        # multiple year-close candidates - ambiguous but no decisive difference by this rule
        top2 = confident[:2]
        return MatchDecision(
            "ambiguous",
            tuple(c.person_id for c in top2),
            "multiple candidates matched name and birth year within ±1",
        )

    # name matches exist but year not decisive/confident; check ambiguous corroborator rule
    corroborated = [c for c in name_matches if _has_corroborator(fact, c)]
    if len(corroborated) >= 2:
        top2 = corroborated[:2]
        return MatchDecision(
            "ambiguous",
            tuple(c.person_id for c in top2),
            "top candidates matched name and corroborator (place/date) with no decisive difference",
        )
    return MatchDecision(
        "unmatched", (), "name matched but no confident birth-year/corroborator rule"
    )
