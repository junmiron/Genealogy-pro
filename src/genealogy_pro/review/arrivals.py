"""Arrival records: a results table read row by row, and the rows that become one person's
migration proposals.

An arrival page is a list of passengers, not a paragraph about one person. Reading it as a page
of prose loses exactly what makes it useful: which value belongs to which passenger. So the row
is the unit here, and a value is only ever taken from the row it sits in -- or, for the fields a
table's heading states once (destination, ship, arrival date, departure port), from a heading
quoted from the same text.

Two readers share this module's vocabulary:

* a delimited results table (tab, semicolon or comma with a header row) is read with no model at
  all, because a copied table already is structured text;
* free text and images go through a model (``ai/arrivals.py``), with every value checked here.

Nothing in this module writes to the database. Proposals are returned for the caller to record
through ``ProposalRepository``, which refuses anything not pending.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from genealogy_pro.domain.entities import Person, ProposedEvidence
from genealogy_pro.domain.enums import ClaimType
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.normalization.names import MIN_PAIR_SIMILARITY, compare_names

#: The record types that carry a passenger list. Declared once, so the web upload and the CLI
#: cannot disagree about which types are arrival records.
ARRIVAL_RECORD_TYPES: Final[frozenset[str]] = frozenset(
    {"immigration_record", "passenger_manifest", "immigration_manifest"}
)

#: The parser's name, recorded as a proposal's ``model_id``: a reader can tell a table parsed
#: without a model from a model's reading of the same text.
PARSER_ID: Final[str] = "arrivals-delimited-v1"

#: Header spellings, Spanish first (CEMLA's page) and the English ones a CSV export uses. The
#: value is the field a column fills. Unknown columns are ignored -- a column nobody asked for is
#: not a value to guess at.
HEADER_ALIASES: Final[dict[str, str]] = {
    "apellido": "surname",
    "apellidos": "surname",
    "surname": "surname",
    "last name": "surname",
    "family name": "surname",
    "nombre": "given_name",
    "nombres": "given_name",
    "given name": "given_name",
    "given names": "given_name",
    "first name": "given_name",
    "nombre y apellido": "name",
    "nombre completo": "name",
    "name": "name",
    "full name": "name",
    "pasajero": "name",
    "passenger": "name",
    "edad": "age",
    "age": "age",
    "procedencia": "origin",
    "origen": "origin",
    "origin": "origin",
    "provenance": "origin",
    "lugar de nacimiento": "birth_place",
    "nacimiento": "birth_place",
    "birth place": "birth_place",
    "birthplace": "birth_place",
    "place of birth": "birth_place",
    "puerto": "departure_port",
    "puerto de embarque": "departure_port",
    "puerto de salida": "departure_port",
    "port": "departure_port",
    "port of departure": "departure_port",
    "departure port": "departure_port",
    "barco": "ship",
    "buque": "ship",
    "vapor": "ship",
    "ship": "ship",
    "vessel": "ship",
    "steamship": "ship",
    "fecha de arribo": "arrival_date",
    "fecha de llegada": "arrival_date",
    "arrival date": "arrival_date",
    "date of arrival": "arrival_date",
    "destino": "destination",
    "destination": "destination",
}

#: The parser's provenance: a hash of the alias list, recorded as a proposal's ``prompt_hash``.
#: Changing what a header may say changes this hash, so old proposals keep pointing at the
#: vocabulary that read them.
ALIAS_HASH: Final[str] = hashlib.sha256(
    "\n".join(sorted(HEADER_ALIASES)).encode("utf-8")
).hexdigest()

_DELIMITERS: Final[tuple[str, ...]] = ("\t", ";", ",")

#: CEMLA introduces its database as "arribos de inmigrantes a la Argentina": the one sentence on
#: the page that states a destination a table row does not repeat.
_HEADING: Final[re.Pattern[str]] = re.compile(
    r"arribos?\s+de\s+inmigrantes\s+a\s+(?:la\s+|el\s+)?([\w\u00C0-\u024F .'-]+)",
    re.IGNORECASE,
)

#: "Se obtuvieron 12 resultados" -- the page's own count, which pagination can make larger than
#: what was copied.
_TOTAL: Final[re.Pattern[str]] = re.compile(r"se\s+obtuvieron\s+(\d+)\s+resultados?", re.IGNORECASE)


def _fold(text: str) -> str:
    """Casefold, strip accents, collapse whitespace -- the same reading of a name everywhere."""
    spaced = " ".join(text.split()).casefold()
    decomposed = unicodedata.normalize("NFD", spaced)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _header_key(cell: str) -> str:
    return _fold(cell.rstrip(":. "))


@dataclass(frozen=True, slots=True)
class ArrivalRow:
    """One passenger line, with each value tied to the text it came from.

    ``quote`` is the submitted line verbatim (a trailing tab aside), so a reviewer can compare a
    proposal with the page. ``heading_quote`` is the page sentence that supplied the destination,
    when it did.
    """

    name: str | None
    age: str | None
    origin: str | None
    birth_place: str | None
    departure_port: str | None
    ship: str | None
    arrival_date: str | None
    destination: str | None
    quote: str
    heading_quote: str | None = None
    header_quote: str | None = None


@dataclass(frozen=True, slots=True)
class ParsedArrivals:
    """What one arrival text yielded, and why it yielded nothing when it did not."""

    rows: tuple[ArrivalRow, ...]
    stated_total: int | None
    header_quote: str | None
    heading_quote: str | None
    reason: str | None = None
    parser_id: str = PARSER_ID
    parser_hash: str = ALIAS_HASH


def _mapping_for(line: str) -> tuple[str, dict[int, str]] | None:
    """The best delimiter and column mapping for a line that could be a header row."""
    best: tuple[str, dict[int, str]] | None = None
    for delimiter in _DELIMITERS:
        if delimiter not in line:
            continue
        cells = [cell.strip() for cell in line.split(delimiter)]
        mapping: dict[int, str] = {}
        for index, cell in enumerate(cells):
            field = HEADER_ALIASES.get(_header_key(cell))
            if field is not None and field not in mapping.values():
                mapping[index] = field
        fields = set(mapping.values())
        if len(mapping) < 2 or not fields & {"name", "surname", "given_name"}:
            continue
        if best is None or len(mapping) > len(best[1]):
            best = (delimiter, mapping)
    return best


def _heading_destination(line: str | None) -> str | None:
    if line is None:
        return None
    match = _HEADING.search(line)
    if match is None:
        return None
    place = match.group(1).strip().rstrip(".,;:")
    return place or None


def _row_name(values: dict[str, str]) -> str | None:
    explicit = values.get("name")
    if explicit:
        return explicit
    given = values.get("given_name")
    surname = values.get("surname")
    if given and surname:
        return f"{given} {surname}"
    return given or surname


def parse_arrivals(text: str) -> ParsedArrivals:
    """Read every passenger row from delimited arrival text; never guess at prose."""
    lines = text.splitlines()

    header_index = -1
    delimiter = ""
    mapping: dict[int, str] = {}
    for index, line in enumerate(lines):
        found = _mapping_for(line)
        if found is not None:
            header_index = index
            delimiter, mapping = found
            break

    heading_quote = next((line.strip() for line in lines if _HEADING.search(line)), None)
    destination = _heading_destination(heading_quote)
    stated_total = next((int(m.group(1)) for line in lines if (m := _TOTAL.search(line))), None)

    if header_index < 0:
        return ParsedArrivals(
            rows=(),
            stated_total=stated_total,
            header_quote=None,
            heading_quote=heading_quote,
            reason=(
                "no recognised header row: this is not a delimited table, so free text needs a "
                "model to be read"
            ),
        )

    header_quote = lines[header_index].rstrip()
    rows: list[ArrivalRow] = []
    for line in lines[header_index + 1 :]:
        if delimiter not in line:
            break
        cells = [cell.strip() for cell in line.split(delimiter)]
        while cells and not cells[-1]:
            cells.pop()
        if not any(cells):
            continue
        values = {
            field: cells[index] if index < len(cells) else "" for index, field in mapping.items()
        }
        rows.append(
            ArrivalRow(
                name=_row_name(values),
                age=values.get("age") or None,
                origin=values.get("origin") or None,
                birth_place=values.get("birth_place") or None,
                departure_port=values.get("departure_port") or None,
                ship=values.get("ship") or None,
                arrival_date=values.get("arrival_date") or None,
                destination=(values.get("destination") or destination) or None,
                quote=line.rstrip(),
                heading_quote=heading_quote,
                header_quote=header_quote,
            )
        )

    reason = None
    if not rows:
        reason = "a header row with no passenger line under it is not a table"
    return ParsedArrivals(
        rows=tuple(rows),
        stated_total=stated_total,
        header_quote=header_quote,
        heading_quote=heading_quote,
        reason=reason,
    )


_YEAR_FIRST: Final[re.Pattern[str]] = re.compile(r"(\d{4})/(\d{1,2})/(\d{1,2})")


def readable_date(value: str | None) -> str | None:
    """A year-first numeric date rewritten with hyphens; anything else kept as written.

    CEMLA shows ``1950/05/28`` and ``parse_date`` reads ``1950-05-28``. The extract still shows
    the page's own form -- the proposal stores a date the rest of the system can read, not a
    tidied-up quotation.
    """
    if value is None:
        return None
    match = _YEAR_FIRST.fullmatch(value.strip())
    if match is None:
        return value
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


@dataclass(frozen=True, slots=True)
class ArrivalContext:
    """The provenance every proposal from one arrival page shares."""

    source_id: str
    subject_person_id: str
    media_id: str | None = None
    transcript_segment_ids: tuple[str, ...] = ()
    page_number: int | None = None
    model_id: str = PARSER_ID
    prompt_hash: str = ALIAS_HASH


@dataclass(frozen=True, slots=True)
class ArrivalOutcome:
    """What happened to one row, and why -- every row is reported, proposed or not."""

    row_quote: str
    status: str  # "confident" | "uncertain" | "not_proposed"
    reason: str
    proposal_id: str | None = None


@dataclass(frozen=True, slots=True)
class ArrivalReport:
    """The rows read, the rows queued, and what the page said about the rest."""

    rows_read: int
    stated_total: int | None
    outcomes: tuple[ArrivalOutcome, ...]
    proposals: tuple[ProposedEvidence, ...]

    @property
    def warning(self) -> str | None:
        """The page's own count against what was actually read, when they disagree."""
        if self.stated_total is not None and self.stated_total > self.rows_read:
            return (
                f"read {self.rows_read} of {self.stated_total} results the page states -- "
                "the results are paged; copy the rest or narrow the filter"
            )
        return None


def _name_match(person_name: str, row_name: str | None, rules: Sequence[str]) -> tuple[bool, str]:
    """Whether a row can be this person, using the existing name comparison.

    The threshold is the system's own pair similarity, not an arrival-specific number: the
    surname decides identity and a stated given name has to agree with it.
    """
    if not row_name:
        return False, "the row states no name"
    comparison = compare_names(row_name, person_name, rules=rules)
    matched = (
        comparison.surname_score is not None
        and comparison.surname_score >= MIN_PAIR_SIMILARITY
        and (comparison.given_score is None or comparison.given_score >= MIN_PAIR_SIMILARITY)
    )
    surname = "unknown" if comparison.surname_score is None else f"{comparison.surname_score:.2f}"
    given = "unknown" if comparison.given_score is None else f"{comparison.given_score:.2f}"
    detail = (
        f"name {row_name!r} against {person_name!r}: similarity {comparison.score:.2f} "
        f"(surname {surname}, given {given})"
    )
    return matched, detail


_MISSING_LABELS: Final[tuple[tuple[str, str], ...]] = (
    ("ship", "ship"),
    ("arrival_date", "arrival date"),
    ("destination", "destination"),
)


def _extract(row: ArrivalRow) -> str:
    anchor = row.heading_quote or row.header_quote
    return f"{anchor}\n{row.quote}" if anchor else row.quote


def plan_arrivals(
    rows: Sequence[ArrivalRow],
    *,
    person: Person,
    context: ArrivalContext,
    stated_total: int | None = None,
    rules: Sequence[str] = (),
) -> ArrivalReport:
    """Turn the rows that belong to one person into pending migration proposals.

    The row is the unit: another passenger's line is reported and never attributed to this
    person. A single row that does not match is still shown to a reviewer, as uncertain -- one
    record with a rewritten surname is worth a second pair of eyes, while two matching rows are
    two voyages and stay independent decisions.
    """
    person_name = person.display_name
    several = len(rows) > 1
    outcomes: list[ArrivalOutcome] = []
    proposals: list[ProposedEvidence] = []

    for row in rows:
        matched, name_detail = _name_match(person_name, row.name, rules)
        missing = [label for field, label in _MISSING_LABELS if not getattr(row, field)]

        if several and not matched:
            outcomes.append(ArrivalOutcome(row.quote, "not_proposed", name_detail))
            continue
        if missing:
            reason = f"the row states no {', '.join(missing)}"
            if not matched:
                reason = f"{name_detail}; {reason}"
            outcomes.append(ArrivalOutcome(row.quote, "not_proposed", reason))
            continue
        if matched and several:
            status, reason = "uncertain", f"{name_detail}; several rows match, decide each one"
        elif matched:
            status, reason = "confident", name_detail
        else:
            status, reason = (
                "uncertain",
                f"the only row does not match {person_name!r} ({name_detail}) -- queued for a "
                "second look rather than trusted",
            )

        proposal = ProposedEvidence(
            id=new_id(IdPrefix.PROPOSAL),
            source_id=context.source_id,
            subject_person_id=context.subject_person_id,
            claim_type=ClaimType.MIGRATION.value,
            extracted_text=_extract(row),
            model_id=context.model_id,
            prompt_hash=context.prompt_hash,
            value=row.destination,
            event_date=readable_date(row.arrival_date),
            media_id=context.media_id,
            transcript_segment_ids=context.transcript_segment_ids,
            page_number=context.page_number,
            confidence=None,
            match_status=status,
            match_reason=reason,
        )
        proposals.append(proposal)
        outcomes.append(ArrivalOutcome(row.quote, status, reason, proposal.id))

    return ArrivalReport(
        rows_read=len(rows),
        stated_total=stated_total,
        outcomes=tuple(outcomes),
        proposals=tuple(proposals),
    )
