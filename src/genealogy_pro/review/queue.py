"""Deciding what a model suggested (Task 1.12; SPEC §6 rule 1).

Two operations exist here and they are deliberately asymmetric. `accept` writes real evidence and
a draft claim; `reject` writes nothing but the decision. A model has no route into either: the
repository layer refuses a non-user actor before any row is touched (see
docs/adrs/ADR-016-review-queue-as-a-one-way-door.md).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from genealogy_pro.capture.evidence import DEFAULT_EVIDENCE_TYPE
from genealogy_pro.domain.entities import Claim, Evidence, Person, ProposedEvidence, Source
from genealogy_pro.domain.enums import ClaimStatus, ClaimType, ProposalStatus
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.evidence.rescoring import rescore_claim
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    EvidenceRepository,
    PersonRepository,
    ProposalRepository,
    RepositoryError,
    SourceRepository,
)


class ReviewError(RuntimeError):
    """A decision that cannot be made as asked."""


class ProposalNotFoundError(ReviewError):
    """No live proposal with that id, or the context it needs is gone."""


class AlreadyDecidedError(ReviewError):
    """The queue only ever asks a person once about a suggestion."""


class MissingReasonError(ReviewError):
    """A decision with no recorded reason is not a decision (SPEC §4)."""


class NotAcceptableError(ReviewError):
    """This kind of suggestion cannot become a fact through the queue."""


@dataclass(frozen=True, slots=True)
class Decision:
    """What one review action wrote, so the caller can report exactly what now exists."""

    proposal_id: str
    outcome: ProposalStatus
    evidence_id: str | None
    claim_id: str | None
    note: str


@dataclass(frozen=True, slots=True)
class QueueEntry:
    """A pending suggestion plus the context a reviewer needs to judge it."""

    proposal: ProposedEvidence
    person: Person
    source: Source

    @property
    def citation(self) -> str:
        """The document the model was shown, as a reviewer should see it."""
        return self.source.citation

    @property
    def person_label(self) -> str:
        """The person's own name, not the search key the database indexes them under."""
        return self.person.display_name


def _entry_with_context(conn: sqlite3.Connection, proposal: ProposedEvidence) -> QueueEntry:
    """Pair a proposal with the person and source it points at, or say why it cannot be judged."""
    person = PersonRepository(conn).get(proposal.subject_person_id)
    source = SourceRepository(conn).get(proposal.source_id)
    # Both columns are NOT NULL with RESTRICT in the schema, so a live proposal cannot have a
    # missing person or source. If it ever does, the queue is corrupt and refusing to render it
    # is better than showing a reviewer a blank citation to judge against.
    if person is None or source is None:
        missing = (
            f"person {proposal.subject_person_id}"
            if person is None
            else f"source {proposal.source_id}"
        )
        raise ProposalNotFoundError(
            f"proposal {proposal.id} points at a retired {missing}; a suggestion cannot be "
            "reviewed against context that is no longer there"
        )
    return QueueEntry(proposal=proposal, person=person, source=source)


def entry(conn: sqlite3.Connection, proposal_id: str) -> QueueEntry:
    """One suggestion, decided or not.

    The queue lists what is pending; a reviewer opening a specific id wants to see the decision
    that was made too, so this reads the row as it is rather than filtering on status.
    """
    proposal = ProposalRepository(conn).get(proposal_id)
    if proposal is None:
        raise ProposalNotFoundError(f"no live proposal {proposal_id}")
    return _entry_with_context(conn, proposal)


def queue(conn: sqlite3.Connection, *, person_id: str | None = None) -> tuple[QueueEntry, ...]:
    """Undecided suggestions, oldest first, each with the person and citation behind it.

    The person and source are joined in rather than left as bare ids: a reviewer deciding whether
    a transcription is right needs to see who is being claimed about and which record it came from,
    and forcing the CLI to look both up per row is the kind of thing that quietly goes wrong when
    somebody forgets a tombstone filter.
    """
    proposals = ProposalRepository(conn).pending(person_id=person_id)
    return tuple(_entry_with_context(conn, proposal) for proposal in proposals)


@dataclass(frozen=True, slots=True)
class Correction:
    """What the reviewer changed before endorsing a suggestion.

    The model's own words stay in `extracted_text` untouched; these are the value and date the
    human is actually endorsing, which are often not what the transcription said.
    """

    value: str | None = None
    event_date: str | None = None


def _require_pending(conn: sqlite3.Connection, proposal_id: str) -> ProposedEvidence:
    """The proposal a decision is about, argued into existence.

    Both doors check the same two things — the row exists, and nobody has decided it yet — so the
    check lives in one place. A decision that lands on a retired or already-judged suggestion is a
    double verdict, and the queue must not be able to make one.
    """
    proposal = ProposalRepository(conn).get(proposal_id)
    if proposal is None:
        raise ProposalNotFoundError(f"no live proposal {proposal_id} in the queue")
    if proposal.status != ProposalStatus.PENDING:
        raise AlreadyDecidedError(f"proposal {proposal_id} was already {proposal.status}")
    return proposal


def accept(
    conn: sqlite3.Connection,
    proposal_id: str,
    *,
    note: str,
    correction: Correction | None = None,
    at: datetime | None = None,
) -> Decision:
    """Turn one suggestion into evidence and a draft claim, in a single transaction.

    The reviewer may correct the value or the date before accepting; the extract keeps the model's
    own words so the record shows what was actually claimed, and `note` carries what the reviewer
    changed. The claim that results is HYPOTHESIS — it still has to pass the proof gate, which is
    not this module's job.
    """
    if not note.strip():
        raise MissingReasonError(
            "accepting a suggestion needs a note: 'the page says it' is not a reason a later "
            "reader can audit"
        )
    proposal = _require_pending(conn, proposal_id)
    if proposal.match_status == "unmatched":
        raise NotAcceptableError(
            f"proposal {proposal_id} is unmatched and cannot be accepted as a fact"
        )
    claim_type = ClaimType(proposal.claim_type)
    if claim_type not in DEFAULT_EVIDENCE_TYPE:
        raise NotAcceptableError(
            f"{proposal.claim_type} cannot be accepted as a fact: lineage and identity claims "
            "enter through role edges and merges, not through the queue"
        )
    if PersonRepository(conn).get(proposal.subject_person_id) is None:
        raise ProposalNotFoundError(
            f"no live person {proposal.subject_person_id}: a claim has to be about somebody "
            "who exists"
        )
    if SourceRepository(conn).get(proposal.source_id) is None:
        raise ProposalNotFoundError(
            f"proposal {proposal_id} cites source {proposal.source_id}, which no longer exists"
        )

    chosen = correction or Correction()
    if conn.in_transaction:
        raise RepositoryError(
            "review needs its own transaction: finish or roll back the open one first"
        )
    conn.execute("BEGIN IMMEDIATE")
    try:
        evidence = Evidence(
            id=new_id(IdPrefix.EVIDENCE),
            source_id=proposal.source_id,
            evidence_type=DEFAULT_EVIDENCE_TYPE[claim_type],
            extracted_text=proposal.extracted_text,
            created_at=proposal.created_at,
        )
        EvidenceRepository(conn).create(
            evidence,
            reason=f"extract from {proposal.model_id} transcription, accepted by a reviewer",
            at=at,
        )
        claim = Claim(
            id=new_id(IdPrefix.CLAIM),
            claim_type=claim_type,
            subject_person_id=proposal.subject_person_id,
            status=ClaimStatus.HYPOTHESIS,
            value=chosen.value if chosen.value is not None else proposal.value,
            event_date=(
                chosen.event_date if chosen.event_date is not None else proposal.event_date
            ),
        )
        ClaimRepository(conn).create(
            claim,
            [evidence.id],
            reason=f"accepted from proposal {proposal_id}: {note}",
            at=at,
        )
        #: Scoring happens here, not later. An accepted suggestion becomes a conclusion the tree
        # can draw and the gate can judge; leaving it unscored would make the queue's output
        # invisible to every read surface (SPEC §5, §14 acceptance 3).
        rescore_claim(conn, claim.id, reason="scored at review acceptance", at=at)
        ProposalRepository(conn).decide(
            proposal_id,
            status=ProposalStatus.ACCEPTED,
            note=note,
            result_claim_id=claim.id,
            at=at,
        )
        if proposal.match_group_id:
            for sibling in ProposalRepository(conn).pending_siblings(
                proposal.match_group_id, exclude_id=proposal_id
            ):
                ProposalRepository(conn).decide(
                    sibling.id,
                    status=ProposalStatus.REJECTED,
                    note=f"auto-rejected: sibling accepted ({proposal_id})",
                    at=at,
                )
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")

    return Decision(
        proposal_id=proposal_id,
        outcome=ProposalStatus.ACCEPTED,
        evidence_id=evidence.id,
        claim_id=claim.id,
        note=note,
    )


def reject(
    conn: sqlite3.Connection,
    proposal_id: str,
    *,
    note: str,
    at: datetime | None = None,
) -> Decision:
    """Say no, and say why.

    Nothing else is written: a rejected suggestion never becomes evidence and never enters the
    proof gate. The reason is mandatory for the same reason it is mandatory for an accept — a
    decision with no recorded reason is unauditable (SPEC §4).
    """
    if not note.strip():
        raise MissingReasonError(
            "rejecting a suggestion needs a reason; a silent no teaches the next reviewer nothing"
        )
    _require_pending(conn, proposal_id)
    ProposalRepository(conn).decide(proposal_id, status=ProposalStatus.REJECTED, note=note, at=at)
    return Decision(
        proposal_id=proposal_id,
        outcome=ProposalStatus.REJECTED,
        evidence_id=None,
        claim_id=None,
        note=note,
    )
