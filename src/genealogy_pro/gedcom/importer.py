"""GEDCOM import: drafts into rows, once (mapping doc sections 2 to 5).

The importer is the only place that writes what `mapping.map_import` decided. It runs in one
transaction, matches every entity against what is already stored (mapping doc section 4), and
returns counts so a dry run and a real import print the same report. A dry run is the real import
followed by a rollback: the counts are what would happen, not an estimate.

No AI runs in this path (SPEC §12), and nothing fetches a media file or resolves a place. Those are
explicit later actions, so an import stays a pure reading of the file.
"""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from types import MappingProxyType
from typing import Final

from genealogy_pro.domain.entities import Evidence, Provider, utcnow
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.evidence.rescoring import rescore_claims
from genealogy_pro.gedcom.gaps import PersonGap, coverage_gaps
from genealogy_pro.gedcom.mapping import (
    ClaimDraft,
    ExternalRefDraft,
    IdFactory,
    ImportContext,
    MappedImport,
    MediaDraft,
    PersonDraft,
    SourceDraft,
    SourceKey,
    map_import,
    provider_name,
    tree_provider,
)
from genealogy_pro.gedcom.parse.model import ParsedGedcom
from genealogy_pro.gedcom.parse.records import parse
from genealogy_pro.gedcom.repair import Finding, FindingCode, FindingSeverity
from genealogy_pro.gedcom.tokenizer import tokenize
from genealogy_pro.storage.codec import canonical_json
from genealogy_pro.storage.pack_binding import month_vocabulary
from genealogy_pro.storage.repositories import (
    CitationAssertion,
    ClaimAttachments,
    ClaimRepository,
    EvidenceRepository,
    ExternalRefRepository,
    MediaRepository,
    MetaRepository,
    NameVariantRepository,
    PersonRepository,
    PlaceCandidateRepository,
    ProviderRepository,
    RepositoryError,
    SourceRepository,
)

#: The dashboard reads one small JSON summary per import, keyed as mapping doc section 9 names it.
LAST_IMPORT_KEY: Final[str] = "gedcom.last_import"

#: Entity kinds the report counts, in report order.
COUNT_KINDS: Final[tuple[str, ...]] = (
    "provider",
    "source",
    "person",
    "name_variant",
    "claim",
    "evidence",
    "media",
    "place_candidate",
)

#: Nothing can be imported from a file that did not decode or holds no records (mapping doc §8).
_ABORT_CODES: Final[frozenset[FindingCode]] = frozenset(
    {FindingCode.ENCODING_ISSUE, FindingCode.EMPTY_FILE}
)

#: Table totals stored in the meta summary; the keys are what the dashboard reads.
_SUMMARY_TABLES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "persons": "person",
        "sources": "source",
        "claims": "claim",
        "evidence": "evidence",
        "media": "media_object",
    }
)

_NO_ASSERTION: Final[CitationAssertion] = CitationAssertion()


@dataclass(frozen=True, slots=True)
class ImportRequest:
    """One file to import, as bytes: the content hash is the batch identity (mapping doc §2)."""

    data: bytes
    file_name: str
    retrieved_at: datetime | None = None
    dry_run: bool = False


@dataclass(frozen=True, slots=True)
class ImportCounts:
    """What one import did to one entity kind."""

    created: int = 0
    updated: int = 0
    reused: int = 0


@dataclass(frozen=True, slots=True)
class ImportResult:
    """The counts, findings and coverage gaps of one import or dry run."""

    counts: Mapping[str, ImportCounts]
    findings: tuple[Finding, ...]
    gaps: tuple[PersonGap, ...]
    aborted: bool
    dry_run: bool

    @property
    def errors(self) -> int:
        return sum(1 for finding in self.findings if finding.severity is FindingSeverity.ERROR)

    @property
    def warnings(self) -> int:
        return sum(1 for finding in self.findings if finding.severity is FindingSeverity.WARNING)


class _Counters:
    """Per-kind tallies for one run; created, updated and reused stay apart for the report.

    A kind counts rows, not writes: one claim that gains three extracts is one updated claim, and
    a row this run already counted is not counted again when a second draft reaches it.
    """

    def __init__(self) -> None:
        self._values: dict[str, list[int]] = {kind: [0, 0, 0] for kind in COUNT_KINDS}
        self._seen: dict[str, set[str]] = {kind: set() for kind in COUNT_KINDS}

    def add(self, kind: str, *, created: int = 0, updated: int = 0, reused: int = 0) -> None:
        values = self._values[kind]
        values[0] += created
        values[1] += updated
        values[2] += reused

    def touch(self, kind: str, row_id: str, *, created: bool) -> None:
        """Count a row once, however many drafts in this run reach it."""
        if row_id in self._seen[kind]:
            return
        self._seen[kind].add(row_id)
        self.add(kind, created=1 if created else 0, reused=0 if created else 1)

    def frozen(self) -> Mapping[str, ImportCounts]:
        return MappingProxyType(
            {kind: ImportCounts(*values) for kind, values in self._values.items()}
        )


@dataclass(frozen=True, slots=True)
class ProgressStep:
    """One chunk of a long import: how far a stage has got, out of how many records it holds."""

    stage: str
    done: int
    total: int


#: SPEC §13 writes the import target as "< 60 s with progress + repair report". A 30,000-record
#: file takes seconds, and a tool that prints nothing while it works looks hung. A stage reports
#: every 1,000 records and once more at its end; a stage with fewer than 1,000 records reports
#: nothing, so a 35-person tree still produces exactly one report at the end.
PROGRESS_INTERVAL: Final[int] = 1_000
PROGRESS_THRESHOLD: Final[int] = 1_000


@dataclass(frozen=True, slots=True)
class _WriteContext:
    """What every write in one import shares: connection, clock, provider and counters."""

    conn: sqlite3.Connection
    counters: _Counters
    moment: datetime
    provider_id: str
    provider_name: str
    digest: str
    progress: Callable[[ProgressStep], None] | None = None

    def report(self, stage: str, done: int, total: int) -> None:
        """Announce a chunk boundary, or the last record of a stage, for a long import."""
        if self.progress is None or total < PROGRESS_THRESHOLD:
            return
        if done == total or done % PROGRESS_INTERVAL == 0:
            self.progress(ProgressStep(stage=stage, done=done, total=total))


def import_gedcom(
    conn: sqlite3.Connection,
    request: ImportRequest,
    *,
    id_factory: IdFactory = new_id,
    progress: Callable[[ProgressStep], None] | None = None,
) -> ImportResult:
    """Import one GEDCOM file, or run it and roll back when ``request.dry_run``.

    `progress` is called with a `ProgressStep` for every 1,000 records of a long import (SPEC §13
    names progress as part of the import target). It is called only for stages big enough to be
    worth watching, so a small tree produces no progress lines at all.

    Raises:
        RepositoryError: the connection already holds a transaction. The import owns the
            transaction boundary because a dry run has to roll back exactly its own writes.
    """
    parsed = parse(tokenize(request.data))
    gaps = coverage_gaps(parsed)
    if _aborts(parsed):
        return ImportResult(
            counts=_Counters().frozen(),
            findings=parsed.findings,
            gaps=gaps,
            aborted=True,
            dry_run=request.dry_run,
        )

    digest = hashlib.sha256(request.data).hexdigest()
    moment = utcnow() if request.retrieved_at is None else request.retrieved_at
    drafts = map_import(
        parsed,
        ImportContext(
            provider=tree_provider(provider_name(parsed), id_factory=id_factory),
            file_sha256=digest,
            file_name=request.file_name,
            retrieved_at=moment,
            # A pack bound to this database extends the month vocabulary the dates are read with
            # (SPEC §7). No pack means the shipped defaults, not a guessed region.
            month_vocabulary=month_vocabulary(conn),
        ),
        id_factory=id_factory,
    )
    findings = (*parsed.findings, *drafts.findings)
    counters = _Counters()

    if progress is not None and len(parsed.records) >= PROGRESS_THRESHOLD:
        progress(ProgressStep(stage="records", done=len(parsed.records), total=len(parsed.records)))

    if conn.in_transaction:
        raise RepositoryError(
            "import needs its own transaction: finish or roll back the open one first"
        )
    conn.execute("BEGIN IMMEDIATE")
    try:
        provider = _ensure_provider(conn, counters, moment, drafts.provider)
        ctx = _WriteContext(
            conn=conn,
            counters=counters,
            moment=moment,
            provider_id=provider.id,
            provider_name=provider.name,
            digest=digest,
            progress=progress,
        )
        _write(ctx, drafts, request, findings, gaps)
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    conn.execute("ROLLBACK" if request.dry_run else "COMMIT")

    return ImportResult(
        counts=counters.frozen(),
        findings=findings,
        gaps=gaps,
        aborted=False,
        dry_run=request.dry_run,
    )


def render_import_summary(result: ImportResult) -> str:
    """One deterministic summary of what an import did, or would do on a dry run."""
    if result.aborted:
        header = "import aborted: nothing written"
    elif result.dry_run:
        header = "import dry run: nothing written"
    else:
        header = "import complete"
    lines = [header]
    for kind in COUNT_KINDS:
        counts = result.counts[kind]
        if counts.created or counts.updated or counts.reused:
            lines.append(
                f"  {kind}: {counts.created} created, {counts.updated} updated, "
                f"{counts.reused} reused"
            )
    lines.append(
        f"findings: {result.errors} error(s), {result.warnings} warning(s); "
        f"coverage gaps: {len(result.gaps)} individual(s)"
    )
    return "\n".join(lines)


# --------------------------------------------------------------------------- writing


def _aborts(parsed: ParsedGedcom) -> bool:
    """Whether this file has nothing an import could honestly write."""
    return not parsed.records or any(f.code in _ABORT_CODES for f in parsed.findings)


def _write(
    ctx: _WriteContext,
    drafts: MappedImport,
    request: ImportRequest,
    findings: Sequence[Finding],
    gaps: Sequence[PersonGap],
) -> None:
    """Write every draft, reusing what a previous import already stored."""
    tree_source = _ensure_source(ctx, drafts.tree_source)
    source_ids: dict[SourceKey, str] = {drafts.tree_source.key: tree_source}
    for draft in drafts.sources:
        source_ids[draft.key] = _ensure_source(ctx, draft)

    person_ids = _write_people(ctx, drafts.people)
    _write_claims(ctx, drafts.claims, person_ids, source_ids)
    _write_media(ctx, drafts.media)
    place_total = len(drafts.place_candidates)
    for index, raw in enumerate(drafts.place_candidates, start=1):
        _ensure_place(ctx, raw)
        ctx.report("places", index, place_total)
    _record_summary(ctx, request, findings, gaps)


def _ensure_provider(
    conn: sqlite3.Connection, counters: _Counters, moment: datetime, provider: Provider
) -> Provider:
    """Find the producer by the name the file wrote, or create it (mapping doc section 2)."""
    repo = ProviderRepository(conn)
    existing = repo.find_by_name(provider.name)
    if existing is not None:
        counters.add("provider", reused=1)
        return existing
    repo.create(provider, reason="GEDCOM import", at=moment)
    counters.add("provider", created=1)
    return provider


def _ensure_source(ctx: _WriteContext, draft: SourceDraft) -> str:
    """The row for this source: by its producer id, then by its own text, else a new row."""
    repo = SourceRepository(ctx.conn)
    source = replace(draft.source, provider_id=ctx.provider_id)
    found = _entity_by_ref(ctx, draft.external_refs)
    if found is not None:
        if repo.get(found) is None:
            raise RepositoryError(
                f"identity key for source {draft.key.record_id or 'tree'} points at {found}, "
                "which is retired; an import does not resurrect a retired document"
            )
        ctx.counters.add("source", reused=1)
        return found
    existing = repo.find_identical(source)
    if existing is not None:
        ctx.counters.add("source", reused=1)
        return existing.id

    repo.create(source, reason="GEDCOM import", at=ctx.moment)
    _link_refs(ctx, draft.external_refs, source.id)
    ctx.counters.add("source", created=1)
    return source.id


def _write_people(ctx: _WriteContext, drafts: Sequence[PersonDraft]) -> dict[str, str]:
    """Create or update each person, and return draft id to stored id for the claims."""
    repo = PersonRepository(ctx.conn)
    variants = NameVariantRepository(ctx.conn)
    id_map: dict[str, str] = {}
    total = len(drafts)
    for index, draft in enumerate(drafts, start=1):
        ctx.report("people", index, total)
        found = _entity_by_ref(ctx, draft.external_refs)
        if found is None:
            repo.create(draft.person, reason="GEDCOM import", at=ctx.moment)
            _link_refs(ctx, draft.external_refs, draft.person.id)
            stored_id = draft.person.id
            ctx.counters.add("person", created=1)
        else:
            if repo.get(found) is None:
                raise RepositoryError(
                    f"_UID for {draft.record_id} points at person {found}, which is retired; "
                    "merging that identity is M3 work, not an import"
                )
            event = repo.update(
                replace(draft.person, id=found), reason="GEDCOM re-import", at=ctx.moment
            )
            stored_id = found
            ctx.counters.add("person", updated=1 if event else 0, reused=0 if event else 1)
        id_map[draft.person.id] = stored_id
        for variant in draft.name_variants:
            created = variants.ensure(stored_id, variant.variant_name, variant.kind, at=ctx.moment)
            ctx.counters.add(
                "name_variant", created=1 if created else 0, reused=0 if created else 1
            )
    return id_map


def _write_claims(
    ctx: _WriteContext,
    drafts: Sequence[ClaimDraft],
    person_ids: Mapping[str, str],
    source_ids: Mapping[SourceKey, str],
) -> None:
    """Create or reuse each claim, attaching the supports it is missing (mapping doc section 4).

    Every conclusion this stage touches is scored in the same transaction it was written in. An
    import that leaves `score` NULL produces a tree with no band and a gate that can never admit
    `PROVEN`, which is the difference between "the file was read" and "the evidence was judged".
    """
    repo = ClaimRepository(ctx.conn)
    evidence = EvidenceRepository(ctx.conn)
    extracts = _ExtractIndex(evidence)
    total = len(drafts)
    touched: list[str] = []
    for index, draft in enumerate(drafts, start=1):
        ctx.report("claims", index, total)
        claim = replace(draft.claim, subject_person_id=person_ids[draft.claim.subject_person_id])
        roles = tuple(
            replace(role, claim_id=claim.id, person_id=person_ids[role.person_id])
            for role in draft.roles
        )
        support_ids, citations = _supports(ctx, evidence, extracts, draft, source_ids)
        existing = repo.find_matching(claim, roles)
        if existing is not None:
            ctx.counters.touch("claim", existing, created=False)
            _attach_missing_supports(ctx, repo, existing, support_ids, citations)
            touched.append(existing)
            continue

        repo.create(
            claim,
            support_ids,
            attachments=ClaimAttachments(roles=roles, citations=citations),
            reason="GEDCOM import",
            at=ctx.moment,
        )
        _link_refs(ctx, draft.external_refs, claim.id)
        ctx.counters.touch("claim", claim.id, created=True)
        touched.append(claim.id)

    rescore_claims(ctx.conn, touched, reason="scored by GEDCOM import", at=ctx.moment)


class _ExtractIndex:
    """The live extracts of a source, read once per import instead of re-scanned per claim.

    `EvidenceRepository.live_text_index` is the dedup key of an import, and asking for one text at
    a time scans the whole extract set of the source. A 30,000-claim file under one document then
    performs 30,000 scans of a table it is filling itself, which is why a 60,000-record export
    took minutes to read back. One pass per source answers every claim in the file, and extracts
    this import writes are added as they are created so a later claim in the same file reuses them.
    """

    def __init__(self, evidence: EvidenceRepository) -> None:
        self._evidence = evidence
        self._by_source: dict[str, dict[str, str]] = {}

    def find(self, source_id: str, text: str) -> str | None:
        if source_id not in self._by_source:
            self._by_source[source_id] = self._evidence.live_text_index(source_id)
        return self._by_source[source_id].get(text)

    def add(self, source_id: str, text: str, evidence_id: str) -> None:
        self._by_source.setdefault(source_id, {}).setdefault(text, evidence_id)


def _supports(
    ctx: _WriteContext,
    evidence: EvidenceRepository,
    extracts: _ExtractIndex,
    draft: ClaimDraft,
    source_ids: Mapping[SourceKey, str],
) -> tuple[list[str], dict[str, CitationAssertion]]:
    """Resolve each support to a stored extract, reusing the row for the same source and text."""
    ids: list[str] = []
    citations: dict[str, CitationAssertion] = {}
    for support in draft.supports:
        source_id = source_ids[support.source]
        evidence_id = extracts.find(source_id, support.extracted_text)
        if evidence_id is None:
            row = Evidence(
                id=new_id(IdPrefix.EVIDENCE),
                source_id=source_id,
                evidence_type=draft.evidence_type,
                extracted_text=support.extracted_text,
                created_at=ctx.moment,
            )
            evidence.create(row, reason="GEDCOM import", at=ctx.moment)
            evidence_id = row.id
            extracts.add(source_id, support.extracted_text, evidence_id)
            ctx.counters.touch("evidence", evidence_id, created=True)
        else:
            ctx.counters.touch("evidence", evidence_id, created=False)
        if evidence_id not in ids:
            ids.append(evidence_id)
        if support.quality is not None or support.note:
            citations[evidence_id] = CitationAssertion(quality=support.quality, note=support.note)
    return ids, citations


def _attach_missing_supports(
    ctx: _WriteContext,
    repo: ClaimRepository,
    claim_id: str,
    support_ids: Sequence[str],
    citations: Mapping[str, CitationAssertion],
) -> None:
    """A reused conclusion gains the extracts this export adds, and nothing else."""
    added = False
    for evidence_id in support_ids:
        if repo.has_support(claim_id, evidence_id):
            continue
        repo.add_support(
            claim_id,
            evidence_id,
            citation=citations.get(evidence_id, _NO_ASSERTION),
            reason="GEDCOM re-import",
            at=ctx.moment,
        )
        added = True
    if added:
        ctx.counters.add("claim", updated=1)


def _write_media(ctx: _WriteContext, drafts: Sequence[MediaDraft]) -> None:
    """Create each media object once: by its _UID, or by the URL when the record states none."""
    repo = MediaRepository(ctx.conn)
    total = len(drafts)
    for index, draft in enumerate(drafts, start=1):
        ctx.report("media", index, total)
        found = _entity_by_ref(ctx, draft.external_refs)
        if found is None and draft.media.url is not None:
            found = repo.find_by_url(draft.media.url)
        if found is not None:
            ctx.counters.add("media", reused=1)
            continue

        repo.create(draft.media, reason="GEDCOM import", at=ctx.moment)
        _link_refs(ctx, draft.external_refs, draft.media.id)
        ctx.counters.add("media", created=1)
        ctx.report("media", index, total)


def _ensure_place(ctx: _WriteContext, raw: str) -> None:
    """Queue the place text for resolution, once per distinct string (mapping doc section 6)."""
    repo = PlaceCandidateRepository(ctx.conn)
    existing = repo.find(raw)
    if existing is not None:
        ctx.counters.touch("place_candidate", existing, created=False)
        return
    ctx.counters.touch("place_candidate", repo.ensure(raw, at=ctx.moment), created=True)


def _record_summary(
    ctx: _WriteContext,
    request: ImportRequest,
    findings: Sequence[Finding],
    gaps: Sequence[PersonGap],
) -> None:
    """Store the dashboard summary, but only when it changed, so a re-import writes nothing."""
    summary: dict[str, object] = {
        "file": request.file_name,
        "sha256": ctx.digest,
        "provider": ctx.provider_name,
    }
    for label, table in _SUMMARY_TABLES.items():
        summary[label] = _count(ctx.conn, table)
    summary["errors"] = sum(1 for f in findings if f.severity is FindingSeverity.ERROR)
    summary["warnings"] = sum(1 for f in findings if f.severity is FindingSeverity.WARNING)
    summary["gaps"] = len(gaps)

    text = canonical_json(summary)
    meta = MetaRepository(ctx.conn)
    if meta.get(LAST_IMPORT_KEY) != text:
        meta.set(LAST_IMPORT_KEY, text, at=ctx.moment)


def _count(conn: sqlite3.Connection, table: str) -> int:
    row = conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
    return 0 if row is None else int(row["n"])


# --------------------------------------------------------------------------- identity helpers


def _entity_by_ref(ctx: _WriteContext, refs: Sequence[ExternalRefDraft]) -> str | None:
    """The entity a producer key already names, if any (mapping doc section 4)."""
    repo = ExternalRefRepository(ctx.conn)
    for ref in refs:
        entity_id = repo.find(ctx.provider_id, ref.tag, ref.value)
        if entity_id is not None:
            return entity_id
    return None


def _link_refs(ctx: _WriteContext, refs: Sequence[ExternalRefDraft], entity_id: str) -> None:
    """Anchor this row to its producer keys, leaving a key that already names another row alone.

    A family's `_UID` names the marriage claim that first carried it. When a later export changes
    the family enough that a competing claim is created, the key keeps naming the original record:
    two conclusions do not share one producer id, and moving it would rewrite what the first import
    said. The new claim is still reachable through its content key.
    """
    repo = ExternalRefRepository(ctx.conn)
    for ref in refs:
        existing = repo.find(ctx.provider_id, ref.tag, ref.value)
        if existing is None or existing == entity_id:
            repo.link(ctx.provider_id, ref.tag, ref.value, entity_id, at=ctx.moment)
