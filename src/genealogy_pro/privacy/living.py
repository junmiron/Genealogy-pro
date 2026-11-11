"""Who is still living, decided by rule and reported with the reason (Task 2.1, SPEC §4, AD-13).

SPEC §4 makes `Person.living` a derived field that the researcher may overrule, and AD-13 makes that
flag the switch every export reads. A switch nobody can argue with is a switch that quietly deletes
people from an export, so this module keeps three separate answers visible at once:

* **stored** -- what the database says, which is what an export trusts;
* **derived** -- what the rule would say from the records on hand;
* **effective** -- the stored value when a person set it, the rule's answer when nobody did.

The rule itself is pure: no database, no clock. `reference_year` is an argument. A derivation that
read `date.today()` inside the function would make the same database export different bytes in
January and in July, which is exactly what SPEC §12's "deterministic export" forbids. The CLI
supplies the year; the tests pin it.

Three things the rule refuses to do:

1. **It never overrules a person.** Once a researcher marks someone living or dead, the record says
   so and the heuristic is not consulted. The stored value is a decision; the derived value is an
   inference, and an inference does not outrank a decision (SPEC §6 rule 1).
2. **It never guesses a death from silence.** A person with no death record and no birth year is
   `unknown`, not dead. `unknown` is a state of research (SPEC §4), and the export report
   lists it so the researcher can see who redaction could not decide.
3. **It names its own evidence.** Every verdict carries the record it rested on -- "a death dated
   12 MAR 1901", "born 1931 (95 years), no death record" -- because a redaction applied without a
   reason is indistinguishable from a redaction applied by mistake.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

from genealogy_pro.domain.dates import anchor_of
from genealogy_pro.domain.enums import ClaimType, TriState
from genealogy_pro.normalization.dates import (
    DEFAULT_MONTH_VOCABULARY,
    MonthVocabulary,
    parse_date,
)

#: SPEC §4: a person with no death record and a birth inside this window counts as living. One
#: number, named, so a researcher can argue with it. Changing it is a policy change and needs an
#: ADR before it changes any file (SPEC §12).
LIVING_WINDOW_YEARS: Final[int] = 100

#: The conclusion kinds that close a life. `ClaimType` has no burial member: a `BURI` line in a
#: GEDCOM is folded into the death conclusion by the importer (mapping doc §2), so death is the only
#: type that can state that a person is gone.
DEATH_CLAIM_TYPES: Final[frozenset[ClaimType]] = frozenset({ClaimType.DEATH})

#: A date the rule can read but cannot place in a lifetime (no year) is not evidence of anything.
_UNREADABLE: Final[str] = "no year"


@dataclass(frozen=True, slots=True)
class PersonSnapshot:
    """The columns the living rule reads about one person.

    A snapshot rather than the full `Person` entity: the rule needs five fields and nothing else,
    and a rule handed the whole entity can quietly start reading fields it has no business reading.
    """

    person_id: str
    label: str
    living: TriState
    birth_year: int | None
    death_year: int | None


@dataclass(frozen=True, slots=True)
class LifeStatement:
    """One dated conclusion about a person, reduced to what the living rule needs.

    `as_written` is the string the record carries ("ABT 1902"), kept so the reason a verdict
    prints is the wording the source used rather than the year the parser anchored it to.
    """

    claim_id: str
    claim_type: ClaimType
    as_written: str | None
    year: int | None

    def citation(self) -> str:
        """The record as a researcher would quote it."""
        if self.as_written:
            return self.as_written
        return str(self.year) if self.year is not None else _UNREADABLE


@dataclass(frozen=True, slots=True)
class LivingJudgement:
    """One person's living status, with the answer and the reason beside it."""

    person_id: str
    label: str
    stored: TriState
    derived: TriState
    effective: TriState
    reason: str
    #: True when a person set the flag and the rule was never consulted.
    overridden: bool

    @property
    def redact(self) -> bool:
        """Whether an export must withhold this person's detail (AD-13).

        Only a decided `yes` redacts. `unknown` is not a verdict of death either: it is reported
        in the export's loss line so the researcher sees who the rule could not place.
        """
        return self.effective is TriState.YES


def statements_from_rows(
    rows: Iterable[Sequence[object]], *, vocabulary: MonthVocabulary = DEFAULT_MONTH_VOCABULARY
) -> tuple[LifeStatement, ...]:
    """Turn claim rows (`id, claim_type, event_date`) into dated statements.

    Parsing happens here and nowhere else, so a verdict can be recomputed from the same rows by a
    test without a database. The anchor year is used only to measure a lifetime against the window;
    it is never written back to a record or printed as the event's date (domain/dates.py is explicit
    that an anchor is an ordering key).
    """
    statements: list[LifeStatement] = []
    for row in rows:
        claim_id = str(row[0])
        claim_type = ClaimType(str(row[1]))
        raw = row[2]
        if raw is None:
            statements.append(LifeStatement(claim_id, claim_type, None, None))
            continue
        written = str(raw)
        anchor = anchor_of(parse_date(written, vocabulary=vocabulary))
        statements.append(
            LifeStatement(claim_id, claim_type, written, anchor.year if anchor else None)
        )
    return tuple(statements)


def judgement_from_record(person_id: str, label: str, stored: TriState) -> LivingJudgement:
    """The verdict an export may trust: what the row says, and nothing inferred from it.

    A redaction that depends on the calendar is not a deterministic export (SPEC §12), so the writer
    reads the stored flag and stops there. `derive_living` is the inference a researcher reviews;
    this is the decision the file obeys.
    """
    return LivingJudgement(
        person_id,
        label,
        stored,
        stored,
        stored,
        f"the record says {stored.value}",
        stored is not TriState.UNKNOWN,
    )


def _decide(
    snapshot: PersonSnapshot, statements: Sequence[LifeStatement], reference_year: int
) -> tuple[TriState, str]:
    """SPEC §4's derivation, as four ordered rules.

    The order is the rule: a death record outranks every inference, a birth inside the window
    decides a life that a bare name cannot, and nothing at all returns `unknown` by default.
    """
    deaths = [
        statement
        for statement in statements
        if statement.claim_type in DEATH_CLAIM_TYPES and statement.year is not None
    ]
    if snapshot.death_year is not None or deaths:
        stated = snapshot.death_year
        detail = f"death year {stated}" if stated is not None else deaths[0].citation()
        return TriState.NO, f"a death record exists ({detail})"

    if snapshot.birth_year is not None:
        age = reference_year - snapshot.birth_year
        if 0 <= age <= LIVING_WINDOW_YEARS:
            return TriState.YES, f"born {snapshot.birth_year} ({age} years), no death record"
        if age > LIVING_WINDOW_YEARS:
            return (
                TriState.NO,
                f"born {snapshot.birth_year}: {age} years, outside the "
                f"{LIVING_WINDOW_YEARS}-year window, and no death record",
            )
        # A birth year after the reference year is bad data, not a verdict: the rule reports the
        # contradiction instead of deciding a life from it.
        return (
            TriState.UNKNOWN,
            f"born {snapshot.birth_year}, later than the reference year {reference_year}",
        )

    recent = [
        statement
        for statement in statements
        if statement.year is not None
        and 0 <= reference_year - statement.year <= LIVING_WINDOW_YEARS
    ]
    if recent:
        return (
            TriState.YES,
            f"no birth year and no death record, but {recent[0].claim_type.value} is dated "
            f"{recent[0].citation()} -- evidence of recent life",
        )
    return (
        TriState.UNKNOWN,
        "no birth year, no death record, and nothing dated inside the living window",
    )


def derive_living(
    snapshot: PersonSnapshot,
    statements: Sequence[LifeStatement],
    *,
    reference_year: int,
) -> LivingJudgement:
    """One person's living status: the person's word if they gave one, the rule otherwise."""
    if snapshot.living is not TriState.UNKNOWN:
        return judgement_from_record(snapshot.person_id, snapshot.label, snapshot.living)
    derived, reason = _decide(snapshot, statements, reference_year)
    return LivingJudgement(
        snapshot.person_id,
        snapshot.label,
        snapshot.living,
        derived,
        derived,
        reason,
        False,
    )


def render_living_report(judgements: Sequence[LivingJudgement], headline: str) -> str:
    """One line per person: the verdict, then the record that produced it.

    The verdict comes before the reason because a researcher scanning the list is looking for the
    people, not the explanation; the explanation is on the same line so no verdict is ever
    unaccounted for (SPEC §4: a person page must show its reasoning next to the conclusion).
    """
    if not judgements:
        return f"{headline}\n  no people in this database"
    lines = [headline]
    for judgement in judgements:
        lines.append(
            f"  {judgement.person_id}  {judgement.label:<34}  {judgement.effective.value:<9}  "
            f"{judgement.reason}"
        )
    return "\n".join(lines)
