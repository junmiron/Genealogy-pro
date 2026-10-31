"""One conclusion's whole chain, read in one place (Task 1.14; SPEC §1 story 5, §13, §14).

The thin layer, and thin on purpose: `storage.graph_store_sqlite` walks the spine -- claim → extract
→ source → provider → root original -- the repositories read the legs a traversal cannot express
(the stored arithmetic, the disagreements, the media and its transcription, the audit trail), and
`evidence.chain` decides what all of it means. The CLI, the API and the browser all call
:func:`load_chain`, so no surface can invent its own "not proven" (ADR-018, ADR-019).

Every leg is a keyed read on ids the traversal already returned. Nothing here recomputes the gate:
`proof_check` is the only place SPEC §5's conditions are evaluated, and the chain reports its answer
rather than re-deriving it.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from genealogy_pro.domain.entities import MediaObject, Person, TranscriptSegment
from genealogy_pro.domain.graph import SupportedBy
from genealogy_pro.evidence.chain import (
    ChainClaim,
    ChainLegs,
    ChainMedia,
    ChainSegment,
    ProvenanceChain,
    build_chain,
)
from genealogy_pro.storage.graph_store_sqlite import SqliteGraphStore
from genealogy_pro.storage.provenance_log import entries_for, link_problems
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    ContradictionRepository,
    MediaLinkRepository,
    MediaRepository,
    PersonRepository,
    TranscriptRepository,
)


def _label(person: Person) -> str:
    """A name the researcher recognises, in the form the person record carries."""
    surname = person.surname or ""
    given = person.given_name or ""
    if surname and given:
        return f"{surname}, {given}"
    return surname or given or person.normalized_name or person.display_name


def _source_titles(conn: sqlite3.Connection, witnesses: Sequence[SupportedBy]) -> dict[str, str]:
    """Title of every source this chain names, root originals included.

    The traversal returns root *ids*; the researcher needs the document's name. A root with no
    title row (retired or hand-edited) stays out of the map, and the caller prints its id instead
    rather than inventing a title (SPEC §4).
    """
    ids = sorted(
        {
            source_id
            for witness in witnesses
            for source_id in (witness.source_id, *witness.root_original_ids)
        }
    )
    if not ids:
        return {}
    names = ", ".join(f":s{index}" for index in range(len(ids)))
    return {
        str(row["id"]): str(row["title"])
        for row in conn.execute(
            f"SELECT id, title FROM source WHERE id IN ({names})",
            {f"s{index}": source_id for index, source_id in enumerate(ids)},
        )
    }


def _locator(media: MediaObject) -> str:
    """Where the file is: a local path if we have the bytes, otherwise the address it came from."""
    return media.path or media.url or ""


def _media_legs(
    conn: sqlite3.Connection,
    claim_id: str,
    witnesses: Sequence[SupportedBy],
    segments: Sequence[TranscriptSegment],
) -> tuple[ChainMedia, ...]:
    """Every file behind a conclusion: attached to it, or quoted by its extracts.

    A media object named only by a transcription is still part of the chain -- the extract quotes a
    segment, the segment belongs to a page, and the page is what a researcher can go and look at.
    Sorting by id keeps the order reproducible between two runs of the same database.
    """
    cited_by: dict[str, list[str]] = {}
    for witness in witnesses:
        for segment_id in witness.transcript_segment_ids:
            cited_by.setdefault(segment_id, []).append(witness.evidence_id)

    roles: dict[str, list[str]] = {}
    for link in MediaLinkRepository(conn).for_claim(claim_id):
        roles.setdefault(link.media_id, []).append(link.role)

    media_ids = set(roles)
    media_ids.update(segment.media_id for segment in segments)

    repository = MediaRepository(conn)
    legs: list[ChainMedia] = []
    for media_id in sorted(media_ids):
        media = repository.get(media_id)
        if media is None:
            # The link or the segment names a media row that is gone or retired: the chain still
            # shows the quotation and the citation, and the gap says plainly that no file is there.
            continue
        here = tuple(
            ChainSegment(
                segment_id=segment.id,
                text=segment.text,
                confidence=segment.confidence,
                model_id=segment.model_id,
            )
            for segment in segments
            if segment.media_id == media_id
        )
        quoting = sorted({eid for segment in here for eid in cited_by.get(segment.segment_id, ())})
        legs.append(
            ChainMedia(
                media_id=media_id,
                role="; ".join(roles[media_id]) if media_id in roles else "quoted by an extract",
                locator=_locator(media),
                mime_type=media.mime_type,
                sha256=media.sha256,
                captured_at=None if media.captured_at is None else media.captured_at.isoformat(),
                segments=here,
                evidence_ids=tuple(quoting),
            )
        )
    return tuple(legs)


def load_chain(conn: sqlite3.Connection, claim_id: str) -> ProvenanceChain | None:
    """SPEC §1 story 5's full chain for one conclusion, or None if it does not exist.

    The trail covers the conclusion, its extracts and the disagreements filed against it -- the
    decisions that produced it. Sources are deliberately not in the trail: a source's own history is
    a different record's story, and pulling it in would bury the reasoning under provider
    bookkeeping.
    """
    spine = SqliteGraphStore(conn).explain_claim(claim_id)
    reading = ClaimRepository(conn).reading(claim_id)
    # Both reads answer "is this conclusion live?", and they read the same row: one gate, not two,
    # so a chain cannot be assembled from a spine that the reader could not also read.
    if spine is None or reading is None:
        return None
    person = PersonRepository(conn).get(spine.subject_person_id)
    claims = ClaimRepository(conn)

    witnesses = spine.supported_by
    conflicts = ContradictionRepository(conn).for_conclusion(claim_id, spine.subject_person_id)
    segment_ids = tuple(
        segment_id for witness in witnesses for segment_id in witness.transcript_segment_ids
    )
    segments = TranscriptRepository(conn).for_ids(segment_ids)
    trail_ids = (
        claim_id,
        *(witness.evidence_id for witness in witnesses),
        *(c.id for c in conflicts),
    )

    return build_chain(
        ChainClaim(
            claim_id=claim_id,
            claim_type=spine.claim_type,
            subject_person_id=spine.subject_person_id,
            subject_label=None if person is None else _label(person),
            status=spine.status,
            band=reading.band,
            score=reading.score,
            policy_version=reading.policy_version,
        ),
        witnesses,
        ChainLegs(
            media=_media_legs(conn, claim_id, witnesses, segments),
            conflicts=conflicts,
            calculation=claims.components(claim_id),
            trail=entries_for(conn, trail_ids),
            gate_failures=claims.proof_check(claim_id).failures(),
            integrity=link_problems(conn, trail_ids),
            source_titles=_source_titles(conn, witnesses),
        ),
    )
