"""Place-string grammar and the resolution port (SPEC.md §4 "Place authority", Task 0.5).

A GEDCOM place is one comma-separated string, most specific first: ``San Xoán, Cambados, Pontevedra,
Galicia, España``. Reading it is easy; deciding what it *means* is not, so this module reads and
reports, and refuses to decide what a place is:

**Parse without resolving.** :func:`parse_place_string` splits and annotates; it never guesses which
town a label denotes. Anything it cannot read stays text.

**Resolve against data somebody supplied.** :class:`CatalogPlaceResolver` matches labels against a
catalog (a pack's seed data in Task 1.8, Wikidata over HTTP in M3 — same port). The engine ships an
empty catalog on purpose: authority data is not ours to invent, and a fabricated qid would join two
different places forever.

**Say so when it fails.** No match returns a :class:`~genealogy_pro.domain.places.PlaceCandidate`
carrying the reason; several matches return
:class:`~genealogy_pro.domain.places.AmbiguousPlaces` carrying every candidate. The one outcome not
allowed here is a silent pick: attaching an ancestor to the wrong Ribeira corrupts a tree in a way
nobody notices.

Level names come from :class:`PlaceLevelVocabulary`, data rather than code (the same shape as
``MonthVocabulary`` for dates): a record writing "Provincia de Pontevedra" tells us its tier, one
writing only "Pontevedra" does not — so `level` stays ``None`` rather than being inferred from
position, which means different things in Spanish and Argentine strings; inventing a hierarchy would
put Galicia's shape into the engine (SPEC §7).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Protocol

from genealogy_pro.domain.places import (
    AmbiguousPlaces,
    JurisdictionAssertion,
    PlaceCandidate,
    Resolution,
    ResolvedPlace,
    is_valid_qid,
)
from genealogy_pro.domain.text import canonical_token

__all__ = [
    "DEFAULT_CATALOG",
    "DEFAULT_PLACE_LEVELS",
    "CatalogEntry",
    "CatalogPlaceResolver",
    "ParsedPlace",
    "PlaceComponent",
    "PlaceLevelVocabulary",
    "PlaceResolver",
    "parse_place_string",
]

#: Separators seen in the wild: GEDCOM's comma, and ">" used by exports and transcriptions showing a
#: hierarchy rather than a mailing address.
_SEPARATORS = re.compile(r"[,;>]|[\r\n]+")

#: Words a record writes when it means "we do not know". Never let these become a place: an entry
#: named "Unknown" would join every unrecorded birthplace into one fake parish.
_UNKNOWN_TOKENS = frozenset(
    {
        "",
        "?",
        "??",
        "n/a",
        "na",
        "none",
        "unknown",
        "unknown place",
        "s/d",  # sin datos
        "sn",  # se ignora / sin nombre
        "sin datos",
        "desconocido",
        "desconocida",
        "incognita",
        "ignorada",
        "no consta",
        "ignoto",
    }
)

#: Trailing map coordinates GEDCOM allows after the last place: ``;N 42° 35' 0" ,W 8º 99' 0"``.
_MAP_COORDINATES = re.compile(r";\s*[NSEW]\s*\d", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class PlaceLevelVocabulary:
    """Folded tier keyword → level name, plus the abbreviations that stand for it in the margin.

    Frozen and passed explicitly (as with months): a Polish pack's "gmina" must not be the default
    reading of an Argentine string, and two records in one import can sit in different hierarchies.
    """

    keywords: Mapping[str, str]
    abbreviations: Mapping[str, str] = MappingProxyType({})

    def level_of(self, label: str) -> str | None:
        """The tier this component names for itself, or ``None`` when the record did not say.

        Three readings, in order: the whole label is a tier word ("Concello"), its first word is one
        ("Parroquia de San Xoán", "Województwo pomorskie"), or that word is an abbreviation a clerk
        squeezed into the margin ("Prov. de Ourense"). Nothing is inferred from where the
        component sits in the string — position is not a level, and treating it as one would put
        Galicia's hierarchy into the engine (SPEC §7).
        """
        folded = canonical_token(label)
        exact = self.keywords.get(folded)
        if exact is not None:
            return exact
        head, _, rest = folded.partition(" ")
        if not rest:
            return None
        head = head.rstrip(".")
        return self.abbreviations.get(head) or self.keywords.get(head)


#: Tier vocabulary for the languages of the target regions and their neighbours. Packs extend it by
#: passing another instance; nothing here is a claim about which hierarchy a place belongs to.
DEFAULT_PLACE_LEVELS = PlaceLevelVocabulary(
    keywords=MappingProxyType(
        {
            # Galician / Spanish
            "lugar": "hamlet",
            "aldea": "hamlet",
            "aldeia": "hamlet",
            "parroquia": "parish",
            "freguesia": "parish",
            "concello": "municipality",
            "municipio": "municipality",
            "municipalidad": "municipality",
            "partido": "department",  # ar: the subdivision a municipal seat belongs to
            "departamento": "department",
            "provincia": "province",
            "comarca": "county",
            "region": "region",
            "comunidad autonoma": "region",
            "reino": "kingdom",
            "diocesis": "diocese",
            "arciprestazgo": "deanery",
            "pais": "country",
            "estado": "state",
            "localidad": "settlement",
            "localidade": "settlement",
            "ciudad": "city",
            "villa": "town",
            "aldea rural": "hamlet",
            # Polish
            "wojewodztwo": "voivodeship",
            "powiat": "county",
            "gmina": "municipality",
            "parafia": "parish",
            "miasto": "city",
            "wies": "village",
            "kraj": "country",
            # Italian
            "regione": "region",
            "comune": "municipality",
            "frazione": "hamlet",
            "parrocchia": "parish",
            "stato": "country",
            # French
            "departement": "department",
            "arrondissement": "district",
            "canton": "canton",
            "commune": "municipality",
            "paroisse": "parish",
            # German
            "landkreis": "county",
            "gemeinde": "municipality",
            "regierungsbezirk": "region",
            "bundesland": "state",
            "pfarre": "parish",
        }
    ),
    abbreviations=MappingProxyType(
        {
            "prov": "province",
            "provncia": "province",
            "depto": "department",
            "dpto": "department",
            "mun": "municipality",
            "munic": "municipality",
            "con": "municipality",  # Galician/Spanish margin abbreviation for conc./concello
            "conc": "municipality",
            "parq": "parish",
            "parr": "parish",
            "dio": "diocese",
        }
    ),
)


@dataclass(frozen=True, slots=True)
class PlaceComponent:
    """One tier of a written place, kept exactly as the record spelled it."""

    label: str
    level: str | None = None


@dataclass(frozen=True, slots=True)
class ParsedPlace:
    """A place string read into ordered components — most specific first, with repairs noted.

    `raw` is untouched (SPEC §10): the researcher has to be able to compare what the app concluded
    against what the page says. `notes` records each repair, so a blank tier or stripped coordinate
    stays visible instead of being quietly normalised away.
    """

    raw: str
    components: tuple[PlaceComponent, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        """True when the string named no place at all (blank or an explicit "unknown")."""
        return not self.components

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(component.label for component in self.components)


def parse_place_string(
    raw: str | None, *, vocabulary: PlaceLevelVocabulary = DEFAULT_PLACE_LEVELS
) -> ParsedPlace:
    """Split a place string into components without deciding what any of them is.

    Handles the forms records actually come in: commas (GEDCOM), ">" and line breaks (exports and
    transcriptions), blank tiers, trailing map coordinates, and explicit "unknown" markers. A string
    that only says "desconocido" parses as empty rather than a place called Desconocido. The
    difference matters: a joinable "Unknown" parish would link every unrecorded birthplace in the
    database into one false cluster.
    """
    text = (raw or "").strip()
    if not text:
        return ParsedPlace(raw=text, notes=("no place given",))

    notes: list[str] = []
    body = text
    if _MAP_COORDINATES.search(body):
        head, _, tail = body.partition(";")
        body = head
        notes.append(f"map coordinates dropped from the label: {tail.strip()!r}")

    pieces = [piece.strip() for piece in _SEPARATORS.split(body)]
    while pieces and not pieces[-1]:
        # A trailing separator is punctuation, not a tier the writer left out.
        pieces.pop()

    components: list[PlaceComponent] = []
    for piece in pieces:
        folded = canonical_token(piece)
        if not piece:
            notes.append("empty tier removed: the writer skipped this level")
            continue
        if folded in _UNKNOWN_TOKENS:
            notes.append(f"dropped non-place token {piece!r}")
            continue
        normalised = " ".join(piece.split())
        components.append(PlaceComponent(label=normalised, level=vocabulary.level_of(normalised)))

    if not components:
        notes.append("no place named")
    return ParsedPlace(raw=text, components=tuple(components), notes=tuple(notes))


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    """One known place in a resolver's catalog, with the parent assertions that locate it.

    `parents` are ordinary :class:`~genealogy_pro.domain.places.JurisdictionAssertion` values, so a
    boundary change is represented the same way whether it came from a pack or from Wikidata.
    """

    label: str
    level: str
    authority_id: str | None = None
    parents: tuple[JurisdictionAssertion, ...] = ()

    def __post_init__(self) -> None:
        if not self.label.strip():
            raise ValueError("label must not be empty: a catalog entry has to name a place")
        if self.authority_id is not None and not is_valid_qid(self.authority_id):
            raise ValueError(
                f"authority_id={self.authority_id!r} is not a canonical qid; run normalize_qid() "
                "when loading the catalog so a bad id fails once, there"
            )


class PlaceResolver(Protocol):
    """The port every place authority implements (offline catalog now, Wikidata in M3).

    Callers must handle every outcome of :data:`Resolution`; a resolver returning only successes
    would be lying about the records it could not read.
    """

    def resolve(self, place: str | ParsedPlace) -> Resolution: ...


class CatalogPlaceResolver:
    """Resolves against entries supplied by a pack or a seed file — never against guesses.

    Matching is on folded labels (accents and case are clerical noise), narrowed by the enclosing
    components when several places share a name. Narrowing that eliminates every candidate returns
    unresolved instead of falling back on an arbitrary match: "there is a Ribeira, but not in your
    province" is a finding; returning the wrong Ribeira is what this class exists to prevent.
    """

    def __init__(
        self,
        entries: Iterable[CatalogEntry] = (),
        *,
        vocabulary: PlaceLevelVocabulary = DEFAULT_PLACE_LEVELS,
    ) -> None:
        collected = tuple(entries)
        self._vocabulary = vocabulary
        self._by_label: dict[str, tuple[CatalogEntry, ...]] = {}
        for entry in collected:
            key = canonical_token(entry.label)
            self._by_label[key] = (*self._by_label.get(key, ()), entry)

    @property
    def size(self) -> int:
        """How many places this resolver can vouch for — 0 for the shipped default."""
        return sum(len(group) for group in self._by_label.values())

    def resolve(self, place: str | ParsedPlace) -> Resolution:
        parsed = (
            place
            if isinstance(place, ParsedPlace)
            else parse_place_string(place, vocabulary=self._vocabulary)
        )
        if not parsed.components:
            return PlaceCandidate(
                raw=parsed.raw or "", reason="the record named no place", components=()
            )

        specific = canonical_token(parsed.components[0].label)
        matches = self._by_label.get(specific, ())
        if not matches:
            return _no_match(parsed, specific)
        if len(matches) > 1:
            return _narrow_matches(parsed, specific, matches)
        return _accept_single(parsed, specific, matches[0])


def _no_match(parsed: ParsedPlace, specific: str) -> PlaceCandidate:
    """Nothing in the catalog carried this name; keep the string and say which tier was missing."""
    enclosing = " / ".join(parsed.labels[1:]) or "no enclosing place given"
    return PlaceCandidate(
        raw=parsed.raw,
        components=parsed.labels,
        reason=f"no catalog entry named {specific!r} (inside: {enclosing})",
    )


def _narrow_matches(
    parsed: ParsedPlace, specific: str, matches: Sequence[CatalogEntry]
) -> Resolution:
    """Cut a shared name down to one place using the enclosing places, or report that it cannot."""
    survivors = _narrow_by_enclosing(matches, parsed.labels[1:])
    if len(survivors) == 1:
        return _resolved_from(survivors[0])
    if not survivors:
        return PlaceCandidate(
            raw=parsed.raw,
            components=parsed.labels,
            reason=(
                f"{len(matches)} catalog entries named {specific!r}, and none of them sits inside "
                "the enclosing places given"
            ),
        )
    return AmbiguousPlaces(
        raw=parsed.raw, matches=tuple(_resolved_from(entry) for entry in survivors)
    )


def _accept_single(parsed: ParsedPlace, specific: str, entry: CatalogEntry) -> Resolution:
    """Accept a unique name only while the enclosing places do not contradict it."""
    if len(parsed.labels) > 1 and not _enclosing_agrees(entry, parsed.labels[1:]):
        return PlaceCandidate(
            raw=parsed.raw,
            components=parsed.labels,
            reason=(
                f"{specific!r} matched one catalog entry, but none of its parents matches the "
                "enclosing places given"
            ),
        )
    return _resolved_from(entry)


def _narrow_by_enclosing(
    entries: Sequence[CatalogEntry], enclosing: Sequence[str]
) -> tuple[CatalogEntry, ...]:
    """Keep the entries whose known parents include one of the enclosing labels."""
    if not enclosing:
        return tuple(entries)
    wanted = {canonical_token(label) for label in enclosing}
    return tuple(
        entry
        for entry in entries
        if any(canonical_token(parent.parent_label) in wanted for parent in entry.parents)
    )


def _enclosing_agrees(entry: CatalogEntry, enclosing: Sequence[str]) -> bool:
    """Does at least one written enclosing place appear among this entry's known parents?"""
    if not enclosing:
        return True
    wanted = {canonical_token(label) for label in enclosing}
    return any(canonical_token(parent.parent_label) in wanted for parent in entry.parents)


def _resolved_from(entry: CatalogEntry) -> ResolvedPlace:
    return ResolvedPlace(
        label=entry.label,
        level=entry.level,
        authority_id=entry.authority_id,
        chain=entry.parents,
    )


#: Empty by design. Authority data belongs to region packs (Task 1.8) and Wikidata in M3; shipping a
#: built-in list would mean the engine vouching for geographies it knows nothing about.
DEFAULT_CATALOG: tuple[CatalogEntry, ...] = ()
