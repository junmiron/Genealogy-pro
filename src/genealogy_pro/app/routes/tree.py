"""The tree and person routes (Task 1.13; SPEC §9).

Same rule as the review router: the HTTP layer reads, it does not decide. Each route calls
`app.tree_view` / `app.person_page`, which are the only places a tree is assembled, so the browser,
the CLI and a report cannot disagree about which lines are drawn. The band floor is not a query
parameter -- it comes from the policy object, and a client that could set it would be a client
that could lower the bar.
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from genealogy_pro.app.deps import get_connection
from genealogy_pro.app.person_page import load_person_page
from genealogy_pro.app.privacy_view import judgement_for
from genealogy_pro.app.routes.conflicts import to_conflict_model
from genealogy_pro.app.schemas import (
    ConsistencyFindingModel,
    ConsistencyReportModel,
    LivingStatusModel,
    PersonDirectoryEntryModel,
    PersonModel,
    PersonPageModel,
    TimelineEntryModel,
    TimelineModel,
    TreeLinkModel,
    TreeModel,
    TreeNodeModel,
    UnprovenLinkModel,
)
from genealogy_pro.app.tree_view import TreeRead, load_tree
from genealogy_pro.domain.entities import Person
from genealogy_pro.evidence.consistency_checker import TreeConsistencyChecker
from genealogy_pro.evidence.timeline import PersonTimeline, TimelineEntry
from genealogy_pro.evidence.tree_view import (
    DEFAULT_TREE_GENERATIONS,
    MAX_TREE_GENERATIONS,
    TreeLink,
    TreeNode,
    TreeView,
    UnprovenLink,
)
from genealogy_pro.privacy.living import LivingJudgement
from genealogy_pro.storage.repositories import PersonRepository, RecordNotFoundError

Database = Annotated[sqlite3.Connection, Depends(get_connection)]


def _node(node: TreeNode) -> TreeNodeModel:
    return TreeNodeModel(
        person_id=node.person_id,
        label=node.label,
        generation=node.generation,
        relation=node.relation,
        birth_year=node.birth_year,
        death_year=node.death_year,
        contested=node.contested,
        caveat=node.caveat,
    )


def _link(link: TreeLink) -> TreeLinkModel:
    return TreeLinkModel(
        child_id=link.child_id,
        parent_id=link.parent_id,
        slot=link.slot.value,
        band=None if link.band is None else link.band.value,
        score=link.score,
        evidence_count=link.evidence_count,
        claim_ids=list(link.claim_ids),
        conflict_reasons=list(link.conflict_reasons),
        dashed=link.dashed,
    )


def _unproven(gap: UnprovenLink) -> UnprovenLinkModel:
    return UnprovenLinkModel(
        child_id=gap.child_id,
        child_label=gap.child_label,
        parent_id=gap.parent_id,
        parent_label=gap.parent_label,
        band=None if gap.band is None else gap.band.value,
        score=gap.score,
        reason_code=gap.reason_code,
        detail=gap.detail,
        evidence_count=gap.evidence_count,
        claim_ids=list(gap.claim_ids),
    )


def _tree(tree: TreeView) -> TreeModel:
    return TreeModel(
        root_id=tree.root_id,
        root_label=tree.root_label,
        generations=tree.generations,
        band_floor=tree.band_floor.value,
        nodes=[_node(node) for node in tree.nodes],
        links=[_link(link) for link in tree.links],
        unproven=[_unproven(gap) for gap in tree.unproven],
        truncated=tree.truncated,
        omitted_nodes=tree.omitted_nodes,
        discovered_nodes=tree.discovered_nodes,
        retired_endpoints=list(tree.retired_endpoints),
    )


def _living(judgement: LivingJudgement) -> LivingStatusModel:
    """The verdict in the shape the screen can print, reason included.

    A bare boolean would hide the only part a researcher can argue with. `undecidable` is a
    published answer, not a gap: the tool says it does not know, and says why (SPEC 4).
    """
    words = {"yes": "living", "no": "not living", "unknown": "undecidable"}
    return LivingStatusModel(
        status=words[judgement.effective.value],
        source="the record" if judgement.overridden else "the heuristic",
        reason=judgement.reason,
    )


def _person(person: Person) -> PersonModel:
    return PersonModel(
        id=person.id,
        label=person.display_name,
        normalized_name=person.normalized_name,
        birth_year=person.birth_year,
        death_year=person.death_year,
        sex=person.sex,
    )


def _entry(entry: TimelineEntry) -> TimelineEntryModel:
    return TimelineEntryModel(
        claim_id=entry.claim_id,
        event=entry.event,
        as_written=entry.as_written,
        anchor_year=entry.anchor_year,
        value=entry.value,
        status=entry.status.value,
        band=None if entry.band is None else entry.band.value,
        score=entry.score,
        evidence_count=entry.evidence_count,
    )


def _timeline(timeline: PersonTimeline) -> TimelineModel:
    return TimelineModel(
        person_id=timeline.person_id,
        entries=[_entry(entry) for entry in timeline.entries],
        undated=[_entry(entry) for entry in timeline.undated],
        rejected=[_entry(entry) for entry in timeline.rejected],
        witness_count=timeline.witness_count,
    )


def build_tree_router() -> APIRouter:
    """Build the read-only tree/person router."""
    router = APIRouter(prefix="/api", tags=["tree"])

    @router.get("/tree/consistency", response_model=ConsistencyReportModel)
    def tree_consistency(conn: Database) -> ConsistencyReportModel:
        """Run all coherence and biological checks across the tree."""
        checker = TreeConsistencyChecker(conn)
        findings = checker.check_all()
        models = [
            ConsistencyFindingModel(
                severity=f.severity,
                code=f.code,
                person_id=f.person_id,
                person_name=f.person_name,
                message=f.message,
                relative_id=f.relative_id,
                relative_name=f.relative_name,
            )
            for f in findings
        ]
        return ConsistencyReportModel(
            findings=models,
            error_count=sum(1 for f in models if f.severity == "error"),
            warning_count=sum(1 for f in models if f.severity == "warning"),
            info_count=sum(1 for f in models if f.severity == "info"),
            total_count=len(models),
        )

    @router.get("/persons", response_model=list[PersonDirectoryEntryModel])
    def people_directory(
        conn: Database,
        q: str = Query(
            default="", max_length=200, description="case-insensitive name or id filter"
        ),
        limit: int = Query(default=200, ge=1, le=1000),
    ) -> list[PersonDirectoryEntryModel]:
        """The workspace people directory: every live person, optionally filtered."""
        needle = q.strip().casefold()
        people = PersonRepository(conn).list_live()
        if needle:
            people = [
                person
                for person in people
                if needle in person.display_name.casefold() or needle in person.id.casefold()
            ]
        return [
            PersonDirectoryEntryModel(id=person.id, label=person.display_name)
            for person in people[:limit]
        ]

    @router.get("/tree/{person_id}", response_model=TreeModel)
    def tree(
        person_id: str,
        conn: Database,
        generations: int = Query(
            default=DEFAULT_TREE_GENERATIONS,
            ge=1,
            le=MAX_TREE_GENERATIONS,
            description="generations up and down to walk",
        ),
        include_unproven: bool = Query(
            default=False, description="draw the gaps as dashed edges (off by default)"
        ),
    ) -> TreeModel:
        """The tree centred on one person, with bands and witness counts on every line."""
        return _tree(
            load_tree(
                conn,
                person_id,
                TreeRead(generations=generations, include_unproven=include_unproven),
            )
        )

    @router.get("/person/{person_id}", response_model=PersonPageModel)
    def person_page(
        person_id: str,
        conn: Database,
        generations: int = Query(default=DEFAULT_TREE_GENERATIONS, ge=1, le=MAX_TREE_GENERATIONS),
        include_unproven: bool = Query(default=False),
    ) -> PersonPageModel:
        """Identity, tree and chronology for one person, in one call."""
        # The verdict first: it is the cheapest live-person check there is, and a person with no
        # row has no status to report and no page to show.
        judgement = judgement_for(conn, person_id)
        if judgement is None:
            raise RecordNotFoundError(f"no live person {person_id}; there is no page to show")
        page = load_person_page(
            conn, person_id, TreeRead(generations=generations, include_unproven=include_unproven)
        )
        return PersonPageModel(
            person=_person(page.person),
            living=_living(judgement),
            tree=_tree(page.tree),
            timeline=_timeline(page.timeline),
            conflicts=[to_conflict_model(conflict) for conflict in page.conflicts],
        )

    return router
