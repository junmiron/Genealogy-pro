"""The person page: who, what line reaches them, and when things happened (Task 1.13; SPEC §4, §13).

Same assembly rule as `tree_view.py`: the storage layer reads, the pure evidence modules decide and
arrange, and this module only joins them. The CLI and the API both call `load_person_page`, so a
person's timeline cannot read differently in two places -- which is the failure mode SPEC §13's
performance target is written against.

The page holds three things a researcher asks in three different ways:

**Who is this** -- the person row, with the names and dates the record actually carries.

**How are they connected** -- the tree, whose edges carry a band and a witness count, plus the links
the evidence does not support and the parentage that is being fought over.

**When did what happen** -- the chronology, built from the conclusions that name this person as
subject. Rejected conclusions are reported next to it, not on it, and undated ones are listed as
undated rather than quietly dropped.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from genealogy_pro.app.conflict_view import ConflictView, load_conflicts
from genealogy_pro.app.tree_view import DEFAULT_TREE_READ, TreeRead, load_tree
from genealogy_pro.domain.entities import Person
from genealogy_pro.evidence.timeline import (
    PersonTimeline,
    TimelineSource,
    build_timeline,
)
from genealogy_pro.evidence.tree_view import TreeView
from genealogy_pro.normalization.dates import MonthVocabulary
from genealogy_pro.storage.pack_binding import month_vocabulary
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    PersonRepository,
    RecordNotFoundError,
)


#: A person's own record is the page's spine; everything else on it is derived from reads.
@dataclass(frozen=True, slots=True)
class PersonPage:
    """Everything one page shows about one person."""

    person: Person
    tree: TreeView
    timeline: PersonTimeline
    conflicts: tuple[ConflictView, ...]
    evidence_ids: frozenset[str]

    @property
    def open_conflicts(self) -> tuple[ConflictView, ...]:
        """Disagreements still blocking this person (SPEC §5: an unresolved major costs proof)."""
        return tuple(conflict for conflict in self.conflicts if not conflict.resolved)

    @property
    def settled_conflicts(self) -> tuple[ConflictView, ...]:
        """Disagreements somebody adjudicated, kept on the page rather than erased (SPEC §12)."""
        return tuple(conflict for conflict in self.conflicts if conflict.resolved)

    @property
    def supported_lineage(self) -> int:
        """How many relationships the evidence supports (SPEC §4: a person is never alone).

        Counted from the drawn lines, not from the nodes: a node with no line is a person the walk
        reached but could not place, and counting it as a relationship would be a double count.
        """
        return len(self.tree.links)

    @property
    def unproven_links(self) -> int:
        """How many lines the tree does not draw, and why they are missing."""
        return len(self.tree.unproven)

    @property
    def contested_links(self) -> tuple[str, ...]:
        """Parent-child lines with an unresolved conflict filed against them (SPEC §4).

        Names, not ids, and the reason attached: a line that says "contested" without saying what is
        being contested leaves the researcher to go dig, which is the opposite of what a person page
        is for.
        """
        labels = {node.person_id: node.label for node in self.tree.nodes}
        return tuple(
            f"{labels.get(link.child_id, link.child_id)} <- {link.slot} "
            f"{labels.get(link.parent_id, link.parent_id)}: {'; '.join(link.conflict_reasons)}"
            for link in self.tree.contested_links
        )

    def witness_count(self) -> int:
        """How many distinct extracts stand behind everything this page asserts (SPEC §5).

        Counted once, at assembly, from the projection's own evidence sets. A page that recomputed
        the number per section would show two different witness counts on one screen, and a
        researcher who sees that stops trusting the tool.
        """
        return len(self.evidence_ids)


def load_person_page(
    conn: sqlite3.Connection,
    person_id: str,
    read: TreeRead = DEFAULT_TREE_READ,
    vocabulary: MonthVocabulary | None = None,
    *,
    include_resolved: bool = True,
) -> PersonPage:
    """Read one person's page. Raises :class:`RecordNotFoundError` if the person is gone.

    The month vocabulary defaults to the one this database's region pack supplies (SPEC §7), so
    the terminal and the browser read a Galician date the same way.
    """
    vocabulary = month_vocabulary(conn) if vocabulary is None else vocabulary
    person = PersonRepository(conn).get(person_id)
    if person is None:
        raise RecordNotFoundError(f"no live person {person_id}; there is no page to show")

    tree = load_tree(conn, person_id, read)

    claims = ClaimRepository(conn)
    readings = claims.claims_about(person_id)
    witnesses = claims.live_support_ids(reading.claim.id for reading in readings)
    everything = {evidence for ids in witnesses.values() for evidence in ids} | {
        evidence for link in tree.links for evidence in link.evidence_ids
    }
    timeline = build_timeline(
        person_id,
        [
            TimelineSource(
                claim_id=reading.claim.id,
                claim_type=reading.claim.claim_type,
                status=reading.claim.status,
                raw_date=reading.claim.event_date,
                value=reading.claim.value,
                score=reading.score,
                band=reading.band,
                evidence_ids=witnesses.get(reading.claim.id, ()),
            )
            for reading in readings
        ],
        vocabulary=vocabulary,
    )

    return PersonPage(
        person=person,
        tree=tree,
        timeline=timeline,
        conflicts=load_conflicts(conn, person_id, include_resolved=include_resolved),
        evidence_ids=frozenset(everything),
    )


__all__ = ["PersonPage", "load_person_page"]
