"""GEDCOM records to domain drafts (mapping doc, sections 3 to 6).

Pure construction: no database, no clock, no file access. The importer resolves identity and writes;
this module decides what each record means, so one parse always yields the same drafts and section
4's idempotency rules can be stated as lookups over them.

Nothing here interprets record vocabulary that belongs to a region pack (SPEC §7): sex values, event
tags outside the mapped set and vendor tags are carried verbatim, never translated.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath
from typing import Final
from urllib.parse import urlsplit

from genealogy_pro.domain.dates import anchor_of
from genealogy_pro.domain.entities import Claim, ClaimRole, MediaObject, Person, Provider, Source
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    EvidenceType,
    LineageRole,
    ProviderKind,
    SourceTier,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.gedcom.parse.model import ParsedGedcom, ParsedRecord
from genealogy_pro.gedcom.repair import Finding, FindingCode, FindingSeverity
from genealogy_pro.gedcom.tokenizer import GedcomLine
from genealogy_pro.normalization.dates import DEFAULT_MONTH_VOCABULARY, MonthVocabulary, parse_date
from genealogy_pro.normalization.names import parse_name

#: Mints one identifier per entity; injectable so tests can pin what a draft contains.
IdFactory = Callable[[IdPrefix], str]

#: Level-1 event tags that become claims (mapping doc §3). Every other event tag stays verbatim.
_EVENT_CLAIMS: Final[dict[str, tuple[ClaimType, EvidenceType]]] = {
    "BIRT": (ClaimType.BIRTH, EvidenceType.BIRTH_DATE),
    "DEAT": (ClaimType.DEATH, EvidenceType.DEATH_DATE),
    "RESI": (ClaimType.RESIDENCE, EvidenceType.RESIDENCE),
}

_MIME_BY_SUFFIX: Final[dict[str, str]] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".pdf": "application/pdf",
}

#: A guess, and labelled as one: the suffix says what the producer most likely uploaded.
_FALLBACK_MIME: Final[str] = "application/octet-stream"

#: Free-text roles of a marriage claim (mapping doc §3); traversal ignores them by design.
_HUSBAND_ROLE: Final[str] = "husband"
_WIFE_ROLE: Final[str] = "wife"


@dataclass(frozen=True, slots=True)
class ImportContext:
    """What the importer knows about the file, as opposed to what is inside it."""

    provider: Provider
    file_sha256: str
    file_name: str
    retrieved_at: datetime
    #: Month spellings a region pack adds to the shipped vocabulary (SPEC §7). A pack is chosen
    #: for the database, never inferred from a surname, so an unset pack means the defaults.
    month_vocabulary: MonthVocabulary = DEFAULT_MONTH_VOCABULARY


@dataclass(frozen=True, slots=True)
class ExternalRefDraft:
    """One producer-side identity key to record against the entity an import creates."""

    tag: str
    value: str


@dataclass(frozen=True, slots=True)
class NameVariantDraft:
    """An alternate name form, indexed for search once the person exists."""

    variant_name: str
    kind: str


@dataclass(frozen=True, slots=True)
class SourceKey:
    """Which source an extract cites.

    Neither field set means the tree file itself; ``record_id`` names a SOUR record; ``description``
    is a citation written inline with no pointer, which still has to become a real source. The
    importer resolves the key to a row, so drafts stay independent of ids it has not minted yet.
    """

    record_id: str | None = None
    description: str | None = None


@dataclass(frozen=True, slots=True)
class SupportDraft:
    """One extract a claim cites, plus what the citation itself asserts (mapping doc §5)."""

    source: SourceKey
    extracted_text: str
    quality: int | None = None
    note: str = ""


@dataclass(frozen=True, slots=True)
class ClaimDraft:
    """A claim with the role edges, extracts and identity refs that belong to it."""

    claim: Claim
    evidence_type: EvidenceType
    roles: tuple[ClaimRole, ...]
    supports: tuple[SupportDraft, ...]
    external_refs: tuple[ExternalRefDraft, ...] = ()


@dataclass(frozen=True, slots=True)
class PersonDraft:
    """A person plus everything the file states about their identity and alternate names."""

    record_id: str
    person: Person
    external_refs: tuple[ExternalRefDraft, ...]
    name_variants: tuple[NameVariantDraft, ...]


@dataclass(frozen=True, slots=True)
class SourceDraft:
    """A source the file describes: a SOUR record or an inline citation."""

    key: SourceKey
    source: Source
    external_refs: tuple[ExternalRefDraft, ...] = ()


@dataclass(frozen=True, slots=True)
class MediaDraft:
    """One OBJE record as a media object; no bytes are fetched here."""

    record_id: str
    media: MediaObject
    external_refs: tuple[ExternalRefDraft, ...]


@dataclass(frozen=True, slots=True)
class MappedImport:
    """Everything one file contributes, before any row is written."""

    provider: Provider
    tree_source: SourceDraft
    people: tuple[PersonDraft, ...]
    sources: tuple[SourceDraft, ...]
    claims: tuple[ClaimDraft, ...]
    media: tuple[MediaDraft, ...]
    #: Raw place strings to upsert as `place_candidate` rows, deduplicated and sorted.
    place_candidates: tuple[str, ...]
    findings: tuple[Finding, ...]


@dataclass(frozen=True, slots=True)
class _ClaimScope:
    """What every claim built from one record shares: its extracts, its ids and where to report."""

    record: ParsedRecord
    source_record_ids: frozenset[str]
    id_factory: IdFactory
    findings: list[Finding]


def provider_name(parsed: ParsedGedcom) -> str:
    """The producer's name from ``HEAD > SOUR``, or ``"Unknown"`` when the file states none.

    A HEAD-level SOUR is the producer, not a citation (mapping doc §1): treating it as a Source
    would mint a document that cites nothing.
    """
    head = parsed.head
    value = head.first_value("SOUR") if head is not None else None
    name = (value or "").strip()
    return name or "Unknown"


def tree_provider(name: str, *, id_factory: IdFactory = new_id) -> Provider:
    """The provider an import belongs to: a tree site, which emits hypotheses only (AD-9)."""
    return Provider(id=id_factory(IdPrefix.PROVIDER), name=name, kind=ProviderKind.TREES)


def map_import(
    parsed: ParsedGedcom,
    context: ImportContext,
    *,
    id_factory: IdFactory = new_id,
) -> MappedImport:
    """Turn one parse into drafts, collecting the findings that decide what was skipped."""
    findings: list[Finding] = []
    records = _first_occurrences(parsed.records)

    tree_source = _tree_source(context, id_factory)
    sources = _source_drafts(records, context, id_factory, findings)
    source_record_ids = frozenset(
        draft.key.record_id for draft in sources if draft.key.record_id is not None
    )
    people, person_ids = _person_drafts(records, id_factory, findings, context.month_vocabulary)
    claims = (
        *_event_claims(records, person_ids, source_record_ids, id_factory, findings),
        *_family_claims(records, person_ids, source_record_ids, id_factory, findings),
    )
    media = _media_drafts(records, id_factory, findings)

    return MappedImport(
        provider=context.provider,
        tree_source=tree_source,
        people=people,
        sources=sources,
        claims=claims,
        media=media,
        place_candidates=_place_candidates(claims),
        findings=tuple(findings),
    )


# --------------------------------------------------------------------------- envelope and identity


def _first_occurrences(records: Sequence[ParsedRecord]) -> tuple[ParsedRecord, ...]:
    """Keep the first record per pointer; a repeated id is already an error finding.

    Import uses the first for identity (mapping doc §8), so a second copy under the same pointer
    cannot mint a second person.
    """
    seen: set[str] = set()
    kept: list[ParsedRecord] = []
    for record in records:
        if record.pointer is None:
            kept.append(record)
        elif record.pointer not in seen:
            seen.add(record.pointer)
            kept.append(record)
    return tuple(kept)


def _tree_source(context: ImportContext, id_factory: IdFactory) -> SourceDraft:
    """The file itself as one T4 source, identified by its content hash (mapping doc §2)."""
    title = f"GEDCOM export from {context.provider.name}"
    citation = f"{title}; file '{context.file_name}'; sha256 {context.file_sha256}"
    source = Source(
        id=id_factory(IdPrefix.SOURCE),
        provider_id=context.provider.id,
        title=title,
        citation=citation,
        retrieved_at=context.retrieved_at,
        tier=SourceTier.USER_GENERATED_TREE,
    )
    return SourceDraft(
        key=SourceKey(),
        source=source,
        external_refs=(ExternalRefDraft("export_sha256", context.file_sha256),),
    )


def _uid_ref(record: ParsedRecord) -> tuple[ExternalRefDraft, ...]:
    """``_UID`` is the only producer id written to `external_ref` (mapping doc §4)."""
    uid = (record.uid or "").strip()
    return (ExternalRefDraft("_UID", uid),) if uid else ()


def _require_uid(
    record: ParsedRecord, findings: list[Finding], kind: str, fallback: str | None = None
) -> None:
    """Name the records re-import cannot anchor to a producer id, and how it can still match."""
    if _uid_ref(record):
        return
    consequence = (
        f"re-import cannot match this {kind} and will create another"
        if fallback is None
        else f"re-import can only match this {kind} by {fallback}"
    )
    findings.append(
        Finding(
            code=FindingCode.RECORD_WITHOUT_UID,
            severity=FindingSeverity.WARNING,
            message=f"{record.tag} {record.id} states no _UID, so {consequence}",
            line_no=record.lines[0].line_no,
        )
    )


# --------------------------------------------------------------------------- people


def _person_drafts(
    records: Sequence[ParsedRecord],
    id_factory: IdFactory,
    findings: list[Finding],
    vocabulary: MonthVocabulary,
) -> tuple[tuple[PersonDraft, ...], dict[str, str]]:
    drafts: list[PersonDraft] = []
    person_ids: dict[str, str] = {}
    for record in records:
        if record.tag != "INDI" or record.id is None:
            continue
        name = (record.first_value("NAME") or "").strip()
        if not name:
            findings.append(
                Finding(
                    code=FindingCode.RECORD_WITHOUT_NAME,
                    severity=FindingSeverity.ERROR,
                    message=(
                        f"individual {record.id} states no NAME; a person needs a searchable name, "
                        "so the record is preserved but not imported"
                    ),
                    line_no=record.lines[0].line_no,
                )
            )
            continue
        _require_uid(record, findings, "person")
        person = _person(record, name, id_factory, findings, vocabulary)
        person_ids[record.id] = person.id
        drafts.append(
            PersonDraft(
                record_id=record.id,
                person=person,
                external_refs=_uid_ref(record),
                name_variants=_name_variants(record),
            )
        )
    return tuple(drafts), person_ids


def _person(
    record: ParsedRecord,
    name: str,
    id_factory: IdFactory,
    findings: list[Finding],
    vocabulary: MonthVocabulary,
) -> Person:
    """The person row: names verbatim, years derived only when the date is readable (doc §6)."""
    parsed_name = parse_name(name)
    return Person(
        id=id_factory(IdPrefix.PERSON),
        normalized_name=name,
        given_name=" ".join(parsed_name.given) or None,
        surname=" ".join(parsed_name.surnames) or None,
        sex=(record.first_value("SEX") or "").strip() or None,
        birth_year=_event_year(record, "BIRT", findings, vocabulary),
        death_year=_event_year(record, "DEAT", findings, vocabulary),
    )


def _name_variants(record: ParsedRecord) -> tuple[NameVariantDraft, ...]:
    """``_MARNM`` values, deduplicated: a married surname is never dropped (profile req. 2).

    Producers write it two ways: MyHeritage nests it under `NAME` as a level-2 line, other tools
    state it as its own level-1 tag. Scanning every line catches both, and the first spelling in
    file order wins, so a file that states the same name twice still yields one variant.
    """
    variants: list[NameVariantDraft] = []
    for line in record.lines[1:]:
        if line.tag != "_MARNM":
            continue
        value = (line.value or "").strip()
        if value and all(draft.variant_name != value for draft in variants):
            variants.append(NameVariantDraft(variant_name=value, kind="married"))
    return tuple(variants)


def _event_year(
    record: ParsedRecord, tag: str, findings: list[Finding], vocabulary: MonthVocabulary
) -> int | None:
    """Index year of the first dated block, or NULL plus a warning when it cannot be read."""
    for block in record.blocks(tag):
        raw = _child_value(block, "DATE")
        if raw is None:
            continue
        anchor = anchor_of(parse_date(raw, vocabulary=vocabulary))
        if anchor is None:
            findings.append(
                Finding(
                    code=FindingCode.UNPARSED_DATE,
                    severity=FindingSeverity.WARNING,
                    message=(
                        f"{tag} date on {record.tag} {record.id} cannot be read; it is kept raw on "
                        "the claim and flagged for review"
                    ),
                    line_no=block[0].line_no,
                    detail=raw,
                )
            )
            return None
        return anchor.year
    return None


# --------------------------------------------------------------------------- sources


def _source_drafts(
    records: Sequence[ParsedRecord],
    context: ImportContext,
    id_factory: IdFactory,
    findings: list[Finding],
) -> tuple[SourceDraft, ...]:
    drafts: list[SourceDraft] = []
    for record in records:
        if record.tag == "SOUR" and record.id is not None:
            _require_uid(record, findings, "source", "its own text")
            drafts.append(_source_record_draft(record, context, id_factory))
    drafts.extend(_inline_source_drafts(records, context, id_factory))
    return tuple(drafts)


def _source_record_draft(
    record: ParsedRecord, context: ImportContext, id_factory: IdFactory
) -> SourceDraft:
    """A SOUR record: T4 like every source inside a tree import (mapping doc §2, §5)."""
    title = _data_text(record) or f"Source {record.id}"
    author = (record.first_value("AUTHR") or "").strip()
    published = (record.first_value("PUBL") or "").strip()
    source = Source(
        id=id_factory(IdPrefix.SOURCE),
        provider_id=context.provider.id,
        title=title,
        citation=_citation_text(title, author, published),
        retrieved_at=context.retrieved_at,
        tier=SourceTier.USER_GENERATED_TREE,
        created_or_published=published or None,
    )
    return SourceDraft(
        key=SourceKey(record_id=record.id), source=source, external_refs=_uid_ref(record)
    )


def _inline_source_drafts(
    records: Sequence[ParsedRecord], context: ImportContext, id_factory: IdFactory
) -> tuple[SourceDraft, ...]:
    """``1 SOUR <text>`` with no pointer names a source, so it becomes a real row (profile).

    Deduplicated by the text as written: two records citing the same parish entry mean one source.
    """
    drafts: dict[str, SourceDraft] = {}
    for record in records:
        for description in _inline_citations(record):
            drafts.setdefault(
                description,
                SourceDraft(
                    key=SourceKey(description=description),
                    source=Source(
                        id=id_factory(IdPrefix.SOURCE),
                        provider_id=context.provider.id,
                        title=description,
                        citation=description,
                        retrieved_at=context.retrieved_at,
                        tier=SourceTier.USER_GENERATED_TREE,
                    ),
                ),
            )
    return tuple(drafts.values())


def _inline_citations(record: ParsedRecord) -> tuple[str, ...]:
    """Non-pointer level-1 SOUR values on a record that carries claims."""
    if record.tag not in {"INDI", "FAM"}:
        return ()
    return tuple(
        value
        for value in (_pointer_or_text(line.value) for line in _level1(record, "SOUR"))
        if value is not None and not _is_pointer(value)
    )


def _data_text(record: ParsedRecord) -> str | None:
    """The first ``DATA > TEXT`` value, which is what a SOUR record says it is about."""
    for block in record.blocks("DATA"):
        text = _child_value(block, "TEXT")
        if text:
            return text
    return None


def _citation_text(title: str, author: str, published: str) -> str:
    """A footnote-shaped citation: what it is, who made it, when it was published."""
    parts = [title]
    if author:
        parts.append(f"author: {author}")
    if published:
        parts.append(f"published: {published}")
    return "; ".join(parts)


# --------------------------------------------------------------------------- claims


def _event_claims(
    records: Sequence[ParsedRecord],
    person_ids: dict[str, str],
    source_record_ids: frozenset[str],
    id_factory: IdFactory,
    findings: list[Finding],
) -> tuple[ClaimDraft, ...]:
    """BIRT/DEAT/RESI blocks as competing HYPOTHESIS claims, raw date and place kept verbatim."""
    drafts: list[ClaimDraft] = []
    for record in records:
        person_id = person_ids.get(record.id or "")
        if record.tag != "INDI" or person_id is None:
            continue
        scope = _ClaimScope(record, source_record_ids, id_factory, findings)
        for block in _event_blocks(record):
            claim_type, evidence_type = _EVENT_CLAIMS[block[0].tag]
            drafts.append(
                ClaimDraft(
                    claim=Claim(
                        id=id_factory(IdPrefix.CLAIM),
                        claim_type=claim_type,
                        subject_person_id=person_id,
                        status=ClaimStatus.HYPOTHESIS,
                        value=_child_value(block, "PLAC"),
                        event_date=_child_value(block, "DATE"),
                    ),
                    evidence_type=evidence_type,
                    roles=(),
                    supports=_claim_supports(scope, block),
                )
            )
    return tuple(drafts)


def _family_claims(
    records: Sequence[ParsedRecord],
    person_ids: dict[str, str],
    source_record_ids: frozenset[str],
    id_factory: IdFactory,
    findings: list[Finding],
) -> tuple[ClaimDraft, ...]:
    """A FAM record is one parent-child claim per child plus one marriage claim (doc §3)."""
    drafts: list[ClaimDraft] = []
    for record in records:
        if record.tag == "FAM":
            drafts.extend(
                _family_record_claims(record, person_ids, source_record_ids, id_factory, findings)
            )
    return tuple(drafts)


def _family_record_claims(
    record: ParsedRecord,
    person_ids: dict[str, str],
    source_record_ids: frozenset[str],
    id_factory: IdFactory,
    findings: list[Finding],
) -> tuple[ClaimDraft, ...]:
    husband = _pointer_person(record, "HUSB", person_ids)
    wife = _pointer_person(record, "WIFE", person_ids)
    spouse = husband if husband is not None else wife
    children = [
        person_id
        for pointer in _pointer_ids(record, "CHIL")
        if (person_id := person_ids.get(pointer)) is not None
    ]

    if spouse is None:
        findings.append(
            Finding(
                code=FindingCode.FAMILY_WITHOUT_SPOUSE,
                severity=FindingSeverity.ERROR,
                message=(
                    f"family {record.id} names no usable HUSB or WIFE, so {len(children)} child "
                    "link(s) and its marriage cannot be recorded; the record is preserved"
                ),
                line_no=record.lines[0].line_no,
            )
        )
        return ()

    scope = _ClaimScope(record, source_record_ids, id_factory, findings)
    drafts = [_parent_child_claim(scope, child, husband, wife) for child in children]
    drafts.append(_marriage_claim(scope, spouse, husband, wife))
    return tuple(drafts)


def _parent_child_claim(
    scope: _ClaimScope, child: str, husband: str | None, wife: str | None
) -> ClaimDraft:
    """Stated positions straight from HUSB/WIFE, so two mothers stay distinguishable (ADR-012)."""
    claim_id = scope.id_factory(IdPrefix.CLAIM)
    roles = [ClaimRole(claim_id, child, LineageRole.CHILD.value)]
    if husband is not None:
        roles.append(ClaimRole(claim_id, husband, LineageRole.FATHER.value))
    if wife is not None:
        roles.append(ClaimRole(claim_id, wife, LineageRole.MOTHER.value))
    return ClaimDraft(
        claim=Claim(
            id=claim_id,
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=child,
            status=ClaimStatus.HYPOTHESIS,
        ),
        evidence_type=EvidenceType.PARENT_RELATIONSHIP,
        roles=tuple(roles),
        supports=_claim_supports(scope, scope.record.lines),
    )


def _marriage_claim(
    scope: _ClaimScope, subject: str, husband: str | None, wife: str | None
) -> ClaimDraft:
    """The family's stable anchor: it carries the FAM's ``_UID`` so re-import can diff it."""
    claim_id = scope.id_factory(IdPrefix.CLAIM)
    roles = []
    if husband is not None:
        roles.append(ClaimRole(claim_id, husband, _HUSBAND_ROLE))
    if wife is not None:
        roles.append(ClaimRole(claim_id, wife, _WIFE_ROLE))

    marriages = scope.record.blocks("MARR")
    block = marriages[0] if marriages else scope.record.lines
    return ClaimDraft(
        claim=Claim(
            id=claim_id,
            claim_type=ClaimType.MARRIAGE,
            subject_person_id=subject,
            status=ClaimStatus.HYPOTHESIS,
            value=_child_value(block, "PLAC") if marriages else None,
            event_date=_child_value(block, "DATE") if marriages else None,
        ),
        evidence_type=EvidenceType.MARRIAGE_RELATIONSHIP,
        roles=tuple(roles),
        supports=_claim_supports(scope, block),
        external_refs=_uid_ref(scope.record),
    )


def _claim_supports(scope: _ClaimScope, block: Sequence[GedcomLine]) -> tuple[SupportDraft, ...]:
    """The tree extract for this claim, then one extract per citation attached to it (§3).

    GEDCOM hangs a citation either on the record (`1 SOUR @S1@`) or on the event itself
    (`1 BIRT ... 2 SOUR @S1@`). Both shapes are written by real producers and both are written by
    this exporter, so the reader has to see the nested one: read only at record level, a citation
    inside an event block disappears into the block's raw text and its QUAY is lost on the way back
    in.
    """
    nested = _citation_sub_blocks(block)
    body = _lines_without(block, nested)
    tree = SupportDraft(source=SourceKey(), extracted_text=_render_lines(body))
    scoped = (
        draft
        for draft in (_citation_draft(scope, block[start:end]) for start, end in nested)
        if draft is not None
    )
    return (tree, *_record_citations(scope), *scoped)


def _citation_sub_blocks(block: Sequence[GedcomLine]) -> tuple[tuple[int, int], ...]:
    """Index ranges of ``SOUR`` blocks nested directly inside this block, as (start, end).

    The record itself is excluded: inside a record, a level-1 ``SOUR`` *is* the record-level
    citation, and `_record_citations` reads those already. Splitting it here would count it twice.
    """
    if not block or block[0].level == 0:
        return ()
    level = block[0].level + 1
    ranges: list[tuple[int, int]] = []
    index = 1
    while index < len(block):
        if block[index].level == level and block[index].tag == "SOUR":
            end = index + 1
            while end < len(block) and block[end].level > level:
                end += 1
            ranges.append((index, end))
            index = end
        else:
            index += 1
    return tuple(ranges)


def _lines_without(
    block: Sequence[GedcomLine], ranges: tuple[tuple[int, int], ...]
) -> tuple[GedcomLine, ...]:
    """The block's own lines, with the citation sub-blocks taken out.

    The extract is what the event says; the documents that say it are separate evidence rows, so
    leaving a citation block inside the raw text would quote the same text twice.
    """
    if not ranges:
        return tuple(block)
    dropped = {index for start, end in ranges for index in range(start, end)}
    return tuple(line for index, line in enumerate(block) if index not in dropped)


def _record_citations(scope: _ClaimScope) -> tuple[SupportDraft, ...]:
    """Record-level ``1 SOUR`` refs, scoped to every claim of the record as GEDCOM scopes them."""
    return tuple(
        draft
        for draft in (_citation_draft(scope, block) for block in scope.record.blocks("SOUR"))
        if draft is not None
    )


def _citation_draft(scope: _ClaimScope, block: Sequence[GedcomLine]) -> SupportDraft | None:
    """One citation block -- record-level or event-scoped -- into an evidence row (§3, §5)."""
    reference = _pointer_or_text(block[0].value)
    if reference is None:
        return None
    if not _is_pointer(reference):
        return SupportDraft(
            source=SourceKey(description=reference),
            extracted_text=_render_lines((block[0],)),
        )
    record_id = reference[1:-1]
    if record_id not in scope.source_record_ids:
        return None
    text = _citation_body(block) or _render_lines((block[0],))
    return SupportDraft(
        source=SourceKey(record_id=record_id),
        extracted_text=text,
        quality=_quality(block, scope),
        note=text,
    )


def _citation_body(block: Sequence[GedcomLine]) -> str | None:
    """The citation's own text, as written, without the QUAY that qualifies it."""
    for index, line in enumerate(block[1:], start=1):
        value = (line.value or "").strip()
        if line.tag == "TEXT" and value:
            return value + _folded_value(block, index)
    return None


def _quality(block: Sequence[GedcomLine], scope: _ClaimScope) -> int | None:
    """QUAY read when present, never inferred; out of range is an error, not a silent clamp (§5)."""
    raw = _child_value(block, "QUAY")
    if raw is None:
        return None
    try:
        quality = int(raw)
    except ValueError:
        quality = -1
    if 0 <= quality <= 3:
        return quality
    scope.findings.append(
        Finding(
            code=FindingCode.INVALID_QUAY,
            severity=FindingSeverity.ERROR,
            message=(
                f"QUAY {raw!r} on {scope.record.tag} {scope.record.id} is outside 0-3; the "
                "citation is kept and its quality stays unasserted"
            ),
            line_no=block[0].line_no,
            detail=raw,
        )
    )
    return None


def _place_candidates(claims: Sequence[ClaimDraft]) -> tuple[str, ...]:
    """Every stated place, as the resolution queue will see it (mapping doc §6)."""
    return tuple(sorted({draft.claim.value for draft in claims if draft.claim.value}))


# --------------------------------------------------------------------------- media


@dataclass(frozen=True, slots=True)
class _MediaBlock:
    """One OBJE block: a level-0 record, or an inline block under a person/family/source."""

    lines: tuple[GedcomLine, ...]
    owner_id: str
    external_refs: tuple[ExternalRefDraft, ...]
    record: ParsedRecord | None


def _media_drafts(
    records: Sequence[ParsedRecord], id_factory: IdFactory, findings: list[Finding]
) -> tuple[MediaDraft, ...]:
    """Every OBJE block as a URL-carrying media object; ``FILE`` is read here and nowhere else (§1).

    Both shapes the format allows are read: a level-0 ``OBJE`` record and an inline ``OBJE`` block
    under a person, family or source. An inline block that only points at a level-0 record is a
    reference to that object, not a second one. Identity is the record's ``_UID`` when it has one,
    otherwise the URL: an inline block is not a record and needs no ``_UID`` to re-import cleanly.
    """
    drafts: list[MediaDraft] = []
    seen_urls: set[str] = set()
    for block in _media_blocks(records):
        location = _object_location(block.lines)
        if location is None:
            findings.append(
                Finding(
                    code=FindingCode.MEDIA_WITHOUT_FILE,
                    severity=FindingSeverity.ERROR,
                    message=(
                        f"media object {block.owner_id} states no FILE, so it points at "
                        "nothing and is not imported; the record is preserved"
                    ),
                    line_no=block.lines[0].line_no,
                )
            )
            continue
        if location in seen_urls:
            continue
        seen_urls.add(location)
        if block.record is not None:
            _require_uid(block.record, findings, "media object", "its URL")
        drafts.append(
            MediaDraft(
                record_id=block.owner_id,
                media=MediaObject(
                    id=id_factory(IdPrefix.MEDIA),
                    mime_type=_mime_type(location, _object_form(block.lines)),
                    url=location,
                ),
                external_refs=block.external_refs,
            )
        )
    return tuple(drafts)


def _media_blocks(records: Sequence[ParsedRecord]) -> tuple[_MediaBlock, ...]:
    """The OBJE blocks of one file, in file order, with references resolved to the record itself."""
    blocks: list[_MediaBlock] = []
    for record in records:
        if record.tag == "OBJE":
            if record.id is None:
                blocks.append(_MediaBlock(record.lines, "OBJE", (), None))
            else:
                blocks.append(_MediaBlock(record.lines, record.id, _uid_ref(record), record))
            continue
        owner_id = record.id or record.tag
        for block in record.blocks("OBJE"):
            if _is_pointer((block[0].value or "").strip()):
                continue
            blocks.append(_MediaBlock(block, owner_id, (), None))
    return tuple(blocks)


def _object_location(lines: Sequence[GedcomLine]) -> str | None:
    """The ``FILE`` value one level below the OBJE line, or ``None`` when the block states none."""
    base = lines[0].level
    for line in lines[1:]:
        if line.level == base + 1 and line.tag == "FILE":
            value = (line.value or "").strip()
            return value or None
    return None


def _object_form(lines: Sequence[GedcomLine]) -> str | None:
    """``FILE > FORM`` when the producer states one: better than any suffix guess."""
    base = lines[0].level
    for index, line in enumerate(lines[1:], start=1):
        if line.level != base + 1 or line.tag != "FILE":
            continue
        for child in lines[index + 1 :]:
            if child.level <= base + 1:
                break
            if child.level == base + 2 and child.tag == "FORM" and child.value:
                return child.value.strip()
    return None


def _mime_type(location: str, form: str | None) -> str:
    """A stated content type wins; otherwise the suffix is a guess and is labelled one."""
    if form is not None and "/" in form:
        return form
    suffix = PurePosixPath(urlsplit(location).path).suffix.lower()
    return _MIME_BY_SUFFIX.get(suffix, _FALLBACK_MIME)


# --------------------------------------------------------------------------- line helpers


def _level1(record: ParsedRecord, tag: str) -> tuple[GedcomLine, ...]:
    return tuple(line for line in record.lines[1:] if line.level == 1 and line.tag == tag)


def _values(record: ParsedRecord, tag: str) -> tuple[str, ...]:
    """Every non-blank level-1 value of this tag, in file order (CHIL can repeat)."""
    return tuple(
        value for value in (_pointer_or_text(line.value) for line in _level1(record, tag)) if value
    )


def _pointer_ids(record: ParsedRecord, tag: str) -> tuple[str, ...]:
    """Bare record ids named by pointer values of this tag, ignoring anything else."""
    return tuple(value[1:-1] for value in _values(record, tag) if _is_pointer(value))


def _folded_value(lines: Sequence[GedcomLine], start: int) -> str:
    """A value continued across `CONC` lines, put back together.

    5.5.1 §1.6 splits a value too long for one line into `CONC` lines at the next level, joined with
    no space. This exporter wraps long evidence text that way (Task 1.16), so a reader that stops at
    the first line gets a witness quote chopped at 255 characters.
    """
    parts: list[str] = []
    for line in lines[start + 1 :]:
        if line.level != lines[start].level + 1 or line.tag != "CONC":
            break
        parts.append(line.value or "")
    return "".join(parts)


def _child_value(block: Sequence[GedcomLine], tag: str) -> str | None:
    """First value of this tag one level below the block's own line, stripped, or ``None``.

    Relative rather than an absolute level 2, because a citation can sit at record level
    (`1 SOUR`, its QUAY at 2) or inside an event block (`2 SOUR`, its QUAY at 3). The same rule
    reads both, and a level-1 block behaves exactly as it always did.
    """
    level = block[0].level + 1
    for index, line in enumerate(block[1:], start=1):
        value = (line.value or "").strip()
        if line.level == level and line.tag == tag and value:
            return value + _folded_value(block, index)
    return None


def _pointer_or_text(value: str | None) -> str | None:
    return value.strip() if value and value.strip() else None


def _is_pointer(value: str) -> bool:
    return len(value) > 2 and value.startswith("@") and value.endswith("@")


def _pointer_person(record: ParsedRecord, tag: str, person_ids: dict[str, str]) -> str | None:
    """The person a HUSB/WIFE pointer names, or ``None`` when absent or dangling."""
    for record_id in _pointer_ids(record, tag):
        return person_ids.get(record_id)
    return None


def _event_blocks(record: ParsedRecord) -> tuple[tuple[GedcomLine, ...], ...]:
    """BIRT/DEAT/RESI blocks in file order, so competing events keep the order they were written."""
    blocks = [block for tag in _EVENT_CLAIMS for block in record.blocks(tag)]
    return tuple(sorted(blocks, key=lambda block: block[0].line_no))


def _render_lines(lines: Sequence[GedcomLine]) -> str:
    """The verbatim extract: GEDCOM lines as written, which is what an evidence row quotes.

    The value is the *decoded* one. `&#` and `&/` are the format's spelling for `@` and `/`, not
    content, so quoting a witness with the escapes still in place would store a text that is not
    the text the source said -- and re-exporting it (Task 1.16) would escape it a second time.
    """
    return "\n".join(_render_line(line) for line in lines)


def _render_line(line: GedcomLine) -> str:
    prefix = f"{line.level} "
    if line.pointer is not None:
        prefix += f"{line.pointer} "
    value = line.value
    return prefix + line.tag + (f" {value}" if value is not None else "")
