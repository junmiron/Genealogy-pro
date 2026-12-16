"""Building a run's queue of searches from research gaps.

One item per distinct search: the source, the folded spellings and the year window are its
identity, and two people needing the same search share the item. The queue is deterministic - the
same database, reference year and sources produce the same items in the same order, with no model
running. Living people are never searched, an unknown status waits for the user, and a search the
log already finished is not queued again unless the user asks.
"""

from __future__ import annotations

import sqlite3
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Final

from genealogy_pro.domain.enums import ClaimStatus, ResearchItemState, TriState
from genealogy_pro.normalization.names import apply_rules
from genealogy_pro.packs.loader import PackValidationError, load_pack
from genealogy_pro.privacy.living import (
    LivingJudgement,
    PersonSnapshot,
    derive_living,
    statements_from_rows,
)
from genealogy_pro.providers.country_packs import (
    DEFAULT_PACKS_DIR,
    CountryPacksCatalog,
    OpenRegisterSource,
)
from genealogy_pro.providers.custom import CustomSourceStore
from genealogy_pro.storage.repositories import PersonRepository
from genealogy_pro.storage.research_runs import ResearchItem, ResearchRun, ResearchRunRepository

#: The span within which a migrant can arrive: from birth to sixty years later. A named constant
#: because it is a policy number, not a detail of one loop.
ARRIVAL_SPAN_YEARS: Final[int] = 60

#: The order a queue is worked in: close the person's own facts before their parentage.
GAP_ORDER: Final[Mapping[str, int]] = {
    "birth": 0,
    "death": 1,
    "parents": 2,
}

#: What a record type has to mention to answer a gap, by keyword so a pack's own suffixes
#: (`census_1869`, `parish_baptism`) still match without a vocabulary to maintain.
GAP_RECORD_KEYWORDS: Final[Mapping[str, tuple[str, ...]]] = {
    "birth": ("birth", "baptism", "nacimiento"),
    "death": ("death", "burial", "obituar", "probate", "defuncion"),
    "parents": ("birth", "baptism", "marriage", "nacimiento"),
}

#: Record types whose search is an arrival search, the only kind a year window describes.
ARRIVAL_KEYWORDS: Final[tuple[str, ...]] = ("immigration", "passenger", "manifest", "arrival")

#: Living people whose status is unknown wait for the user; the state says so on the item.
NEEDS_CONFIRMATION: Final[ResearchItemState] = ResearchItemState.NEEDS_CONFIRMATION


@dataclass(frozen=True, slots=True)
class Gap:
    """One missing fact about one person, typed so sources can be fitted to it."""

    kind: str
    person_id: str
    detail: str


@dataclass(frozen=True, slots=True)
class PlannedSearch:
    """One search before it is written: its identity, the people it serves and its clearance."""

    source_id: str
    search_key: str
    surnames: tuple[str, ...]
    person_ids: tuple[str, ...]
    year_from: int | None
    year_to: int | None
    state: ResearchItemState
    reason: str
    gap_kind: str


@dataclass(frozen=True, slots=True)
class RunPlan:
    """What a run would queue, and who it left out with the reason."""

    items: tuple[PlannedSearch, ...]
    skipped: tuple[tuple[str, str], ...]

    def item_for(self, search_key: str) -> PlannedSearch | None:
        return next((item for item in self.items if item.search_key == search_key), None)


def fold(text: str) -> str:
    """Case-, accent- and whitespace-insensitive form; the only folding the key uses."""
    spaced = " ".join(text.split()).casefold()
    decomposed = unicodedata.normalize("NFD", spaced)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def search_key(
    *,
    source_id: str,
    given_name: str,
    surnames: Sequence[str],
    year_from: int | None,
    year_to: int | None,
) -> str:
    """The one identity of a search: source, folded given name, folded surname set, year window."""
    spellings = "+".join(sorted({fold(name) for name in surnames if name.strip()}))
    window = (
        f"{year_from if year_from is not None else ''}-{year_to if year_to is not None else ''}"
    )
    if year_from is None and year_to is None:
        window = "*"
    return "|".join((source_id, fold(given_name), spellings, window))


def answers(record_type: str, gap_kind: str) -> bool:
    """Whether a record type can answer a gap kind."""
    keywords = GAP_RECORD_KEYWORDS.get(gap_kind, ())
    lowered = record_type.lower()
    return any(keyword in lowered for keyword in keywords)


def gaps_for_person(conn: sqlite3.Connection, person_id: str) -> tuple[Gap, ...]:
    """The gaps this project already recognises: no birth, no death, incomplete parents."""
    person = PersonRepository(conn).get(person_id)
    if person is None:
        raise LookupError(f"No se encontró la persona {person_id}")
    gaps: list[Gap] = []
    if person.birth_year is None:
        gaps.append(Gap("birth", person.id, "no birth or baptism date"))
    if person.death_year is None and person.living is not TriState.YES:
        gaps.append(Gap("death", person.id, "no death or burial record"))
    row = conn.execute(
        "SELECT count(*) AS n FROM claim c JOIN claim_role cr ON cr.claim_id = c.id"
        " WHERE c.claim_type = 'parent_child' AND cr.role = 'child' AND cr.person_id = ?"
        " AND c.tombstoned_at IS NULL",
        (person.id,),
    ).fetchone()
    parents = int(row["n"]) if row else 0
    if parents < 2:
        gaps.append(Gap("parents", person.id, f"{parents}/2 parents recorded"))
    return tuple(gaps)


def living_judgement(
    conn: sqlite3.Connection, person_id: str, *, reference_year: int
) -> LivingJudgement:
    """Effective living status with the reason beside it, read by the privacy rule."""
    person = PersonRepository(conn).get(person_id)
    if person is None:
        raise LookupError(f"No se encontró la persona {person_id}")
    statements = statements_from_rows(
        conn.execute(
            "SELECT id, claim_type, event_date FROM claim WHERE subject_person_id = ?"
            " AND tombstoned_at IS NULL AND status <> ? ORDER BY id",
            (person_id, ClaimStatus.REJECTED.value),
        )
    )
    snapshot = PersonSnapshot(
        person_id=person.id,
        label=person.display_name,
        living=person.living,
        birth_year=person.birth_year,
        death_year=person.death_year,
    )
    return derive_living(snapshot, statements, reference_year=reference_year)


def surname_spellings(conn: sqlite3.Connection, person_id: str, *, country: str) -> tuple[str, ...]:
    """The folded surname set: the surname, its recorded variants and the pack's rule outputs."""
    person = PersonRepository(conn).get(person_id)
    if person is None:
        raise LookupError(f"No se encontró la persona {person_id}")
    written = {person.surname or ""}
    for row in conn.execute(
        "SELECT variant_name FROM name_variant WHERE person_id = ? AND tombstoned_at IS NULL"
        " ORDER BY variant_name",
        (person_id,),
    ):
        written.add(str(row["variant_name"]))
    rules = pack_variant_rules(country)
    spellings = {fold(name) for name in written if name.strip()}
    spellings.update(fold(apply_rules(name, rules)) for name in written if name.strip())
    return tuple(sorted(spelling for spelling in spellings if spelling))


def pack_variant_rules(country: str) -> tuple[str, ...]:
    """The variant rule ids of every pack for one country, sorted, or none when no pack matches."""
    rules: set[str] = set()
    if not DEFAULT_PACKS_DIR.exists():
        return ()
    for path in sorted(DEFAULT_PACKS_DIR.rglob("pack.yaml")):
        try:
            pack = load_pack(path)
        except PackValidationError:
            continue
        if pack.id.split("-")[0].upper() == country.upper():
            rules.update(pack.name_variant_rules)
    return tuple(sorted(rules))


def year_window(
    person_birth: int | None, person_death: int | None, source: OpenRegisterSource
) -> tuple[int | None, int | None]:
    """The arrival window: the known life span, or none when nothing dates the person."""
    if not any(
        keyword in record.lower() for record in source.record_types for keyword in ARRIVAL_KEYWORDS
    ):
        return None, None
    if person_birth is None:
        return None, None
    end = person_birth + ARRIVAL_SPAN_YEARS
    if person_death is not None:
        end = min(end, person_death)
    return person_birth, end


def _worst(first: ResearchItemState, second: ResearchItemState) -> ResearchItemState:
    """The stricter clearance wins: an item waiting for the user never runs because another
    person on it is clear."""
    order = {
        ResearchItemState.PENDING: 0,
        NEEDS_CONFIRMATION: 1,
        ResearchItemState.WAITING_USER: 2,
    }
    return first if order.get(first, 0) >= order.get(second, 0) else second


def plan_run(  # noqa: PLR0913 - the options are what a run is planned from
    conn: sqlite3.Connection,
    person_ids: Sequence[str],
    *,
    catalog: CountryPacksCatalog | None = None,
    custom_store: CustomSourceStore | None = None,
    reference_year: int | None = None,
    force: bool = False,
) -> RunPlan:
    """Build the queue for the chosen people without writing anything."""
    if not person_ids:
        raise ValueError("a run needs at least one person")
    catalog = catalog or CountryPacksCatalog()
    store = custom_store or CustomSourceStore(conn)
    sources = catalog.get_all_sources(store)
    year = reference_year if reference_year is not None else date.today().year
    repository = ResearchRunRepository(conn)

    merged: dict[str, PlannedSearch] = {}
    skipped: list[tuple[str, str]] = []
    for person_id in sorted(set(person_ids)):
        judgement = living_judgement(conn, person_id, reference_year=year)
        if judgement.effective is TriState.YES:
            skipped.append((person_id, f"living: {judgement.reason}"))
            continue
        state = (
            NEEDS_CONFIRMATION
            if judgement.effective is TriState.UNKNOWN
            else ResearchItemState.PENDING
        )
        reason = f"living status unknown: {judgement.reason}" if state is NEEDS_CONFIRMATION else ""
        person = PersonRepository(conn).get(person_id)
        assert person is not None  # living_judgement raised otherwise
        for gap in gaps_for_person(conn, person_id):
            for source in sources:
                if not any(answers(record, gap.kind) for record in source.record_types):
                    continue
                spellings = surname_spellings(conn, person_id, country=source.country)
                year_from, year_to = year_window(person.birth_year, person.death_year, source)
                key = search_key(
                    source_id=source.id,
                    given_name=person.given_name or "",
                    surnames=spellings,
                    year_from=year_from,
                    year_to=year_to,
                )
                existing = merged.get(key)
                if existing is None:
                    merged[key] = PlannedSearch(
                        source_id=source.id,
                        search_key=key,
                        surnames=spellings,
                        person_ids=(person_id,),
                        year_from=year_from,
                        year_to=year_to,
                        state=state,
                        reason=reason,
                        gap_kind=gap.kind,
                    )
                else:
                    merged[key] = replace(
                        existing,
                        person_ids=tuple(sorted({*existing.person_ids, person_id})),
                        state=_worst(existing.state, state),
                        reason=existing.reason or reason,
                    )

    ordered = sorted(
        merged.values(),
        key=lambda item: (
            GAP_ORDER.get(item.gap_kind, len(GAP_ORDER)),
            next((s.tier for s in sources if s.id == item.source_id), 99),
            item.source_id,
            item.search_key,
        ),
    )
    queued = tuple(item for item in ordered if force or not repository.is_finished(item.search_key))
    return RunPlan(items=queued, skipped=tuple(sorted(skipped)))


def start_run(  # noqa: PLR0913 - the options are the plan's inputs, passed through
    conn: sqlite3.Connection,
    person_ids: Sequence[str],
    *,
    note: str = "",
    catalog: CountryPacksCatalog | None = None,
    custom_store: CustomSourceStore | None = None,
    reference_year: int | None = None,
    force: bool = False,
) -> tuple[ResearchRun, tuple[ResearchItem, ...]]:
    """Plan the queue and write it as one run; the skips are written with their reasons."""
    plan = plan_run(
        conn,
        person_ids,
        catalog=catalog,
        custom_store=custom_store,
        reference_year=reference_year,
        force=force,
    )
    repository = ResearchRunRepository(conn)
    run = repository.create_run(note=note)
    written: list[ResearchItem] = []
    for planned in plan.items:
        written.append(
            repository.add_item(
                run.id,
                source_id=planned.source_id,
                search_key=planned.search_key,
                surnames=planned.surnames,
                person_ids=planned.person_ids,
                year_from=planned.year_from,
                year_to=planned.year_to,
                state=planned.state,
                reason=planned.reason,
            )
        )
    for person_id, reason in plan.skipped:
        written.append(
            repository.add_item(
                run.id,
                source_id="skipped",
                search_key=f"skip|{person_id}",
                surnames=(),
                person_ids=(person_id,),
                state=ResearchItemState.SKIPPED,
                reason=reason,
            )
        )
    return run, tuple(written)
