"""`gpro tree` and `gpro person`: the same reads the browser gets, without a browser (Task 1.13).

SPEC §1 makes every capability reachable from the command line, and SPEC §13's node budget is a
display rule, not a data rule: the walk counts everything it finds and the CLI reports what it left
out. Two things the output never does:

* **It never prints a percentage.** A band plus a witness count is what the gate actually supports;
  "87%" implies a precision the scoring engine does not have (SPEC §4).
* **It never silently drops a gap.** Lines the claims assert and the evidence does not carry are
  listed under their own heading, and only drawn as edges when the caller asks for them.
"""

from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from collections.abc import Mapping
from pathlib import Path

from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.app.person_page import load_person_page
from genealogy_pro.app.tree_view import TreeRead, load_tree
from genealogy_pro.domain.enums import ConfidenceBand
from genealogy_pro.evidence.timeline import PersonTimeline
from genealogy_pro.evidence.tree_view import TreeLink, TreeView
from genealogy_pro.storage.engine import EngineError, connect
from genealogy_pro.storage.repositories import RecordNotFoundError, RepositoryError


def _open_or_refuse(db_path: Path, command: str) -> sqlite3.Connection | None:
    if not db_path.exists():
        print(
            f"gpro {command}: no database at {db_path}; run `gpro db init` first",
            file=sys.stderr,
        )
        return None
    try:
        return connect(db_path)
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro {command}: cannot open {db_path}: {exc}", file=sys.stderr)
        return None


def _band(band: ConfidenceBand | None) -> str:
    """A band as words. Never a number: SPEC §4's bands are the honest unit of confidence."""
    return "no band" if band is None else band.value.replace("_", " ")


def _witnesses(count: int) -> str:
    """One document is one witness; a line with none is called out as such (SPEC §4)."""
    if count == 0:
        return "no witness yet"
    return f"{count} witness{'es' if count > 1 else ''}"


def _years(birth: int | None, death: int | None) -> str:
    if birth is None and death is None:
        return ""
    return f"({birth or '?'}-{death or '?'})"


#: A person id inside a projection-generated caveat.
_PERSON_ID = re.compile(r"PER-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _human(reason: str, labels: Mapping[str, str]) -> str:
    """Name the people a caveat is about, where the tree has a name for them.

    Projection writes conflict reasons with ids because ids are the only thing two claims share.
    A researcher reading "(PER-01a1934d..., PER-01a1934e...)" is reading a database key, not a
    family. An id the tree never drew keeps its id: naming someone the read never saw would be
    inventing a value (SPEC §4).
    """
    return _PERSON_ID.sub(lambda match: labels.get(match.group(), match.group()), reason)


def _link_line(link: TreeLink, labels: Mapping[str, str]) -> str:
    """One edge: who, which slot, how sure, how many witnesses, and any conflict on it."""
    mark = "dashed " if link.dashed else ""
    contested = (
        "  [contested: "
        + "; ".join(_human(reason, labels) for reason in link.conflict_reasons)
        + "]"
        if link.contested
        else ""
    )
    return (
        f"  {labels.get(link.child_id, link.child_id)} <- {mark}{link.slot} "
        f"{labels.get(link.parent_id, link.parent_id)}  "
        f"{_band(link.band)}  {_witnesses(link.evidence_count)}{contested}"
    )


def _labels(tree: TreeView) -> dict[str, str]:
    """Person id to the name the tree knows, so a line reads as people.

    Gap endpoints are included: the read saw them, named them, and reported why it did not draw
    them. Leaving them as bare database keys in a contest note would make the disagreement about
    two people read like a disagreement about two row ids.
    """
    labels = {node.person_id: node.label for node in tree.nodes}
    for gap in tree.unproven:
        labels.setdefault(gap.child_id, gap.child_label)
        labels.setdefault(gap.parent_id, gap.parent_label)
    return labels


def _render_tree(tree: TreeView) -> None:
    print(f"tree for {tree.root_id}  {tree.root_label}")
    depth = "generation" if tree.generations == 1 else "generations"
    print(f"  {tree.generations} {depth}  lines drawn at: {_band(tree.band_floor)} or better")
    labels = _labels(tree)
    print("\nnodes")
    for node in tree.nodes:
        flag = "  [contested parentage]" if node.contested else ""
        print(
            f"  {node.person_id}  {node.label}  {_years(node.birth_year, node.death_year)}"
            f"  {node.relation}{flag}"
        )
    if tree.links:
        print("\nlines")
        for link in tree.links:
            print(_link_line(link, labels))
    else:
        print("\nlines: none — no lineage conclusion reaches this person yet")
    if tree.unproven:
        print("\nasserted but not supported by the evidence")
        for gap in tree.unproven:
            contest = (
                "  [contested: " + "; ".join(_human(r, labels) for r in gap.conflict_reasons) + "]"
                if gap.conflict_reasons
                else ""
            )
            print(
                f"  {gap.child_label} <- {gap.parent_label}  {_band(gap.band)}  "
                f"{_witnesses(gap.evidence_count)}  {gap.reason_code}: {gap.detail}{contest}"
            )
    if tree.truncated:
        print(
            f"\ntruncated: {tree.discovered_nodes} people reached, {len(tree.nodes)} drawn; "
            f"{tree.omitted_nodes} not shown"
        )
    if tree.retired_endpoints:
        print("\nretired records behind these lines: " + ", ".join(tree.retired_endpoints))


def _read(args: argparse.Namespace) -> TreeRead:
    """The flags a researcher gave, turned into one read."""
    return TreeRead(generations=args.generations, include_unproven=args.include_unproven)


def handle_tree(args: argparse.Namespace) -> int:
    """Print the tree centred on one person."""
    conn = _open_or_refuse(Path(str(args.db)), "tree")
    if conn is None:
        return EXIT_FAILURE
    try:
        tree = load_tree(conn, args.person, _read(args))
    except (RecordNotFoundError, RepositoryError, sqlite3.Error) as exc:
        print(f"gpro tree: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    _render_tree(tree)
    return EXIT_OK


#: A claim type in the words a researcher reads, not the column it is stored under. Kept beside
#: `web/src/lib/tree-format.ts`'s identical table: two languages, one vocabulary.
_EVENT_WORDS = {
    "parent_child": "parentage",
    "marriage": "marriage",
    "birth": "birth",
    "death": "death",
    "occupation": "occupation",
    "residence": "residence",
    "migration": "migration",
    "identity_match": "identity match",
    "name_variant": "name variant",
}


def _event(event: str) -> str:
    return _EVENT_WORDS.get(event, event)


#: What a severity word costs the researcher, spelled out so "major" is not left to mean
#: whatever the reader guesses. The number behind it never appears (SPEC §4, §5).
_SEVERITY_COST = {"major": "major -- it blocks proof", "minor": "minor -- worth a look"}


def _severity(severity: str) -> str:
    return _SEVERITY_COST.get(severity, severity)


def _render_timeline(timeline: PersonTimeline) -> None:
    if timeline.entries:
        print("\ntimeline")
        for entry in timeline.entries:
            anchor = "undatable" if entry.anchor_year is None else str(entry.anchor_year)
            print(
                f"  {entry.as_written or 'no date'}  {_event(entry.event)}  {_band(entry.band)}  "
                f"{_witnesses(entry.evidence_count)}  anchor {anchor}"
            )
    else:
        print("\ntimeline: nothing dated about this person")

    if timeline.undated:
        print("\nconclusions with no date on them (they stay off the chronology)")
        for entry in timeline.undated:
            wording = entry.value if entry.value is not None else _event(entry.event)
            print(f"  {wording}  {_band(entry.band)}  {_witnesses(entry.evidence_count)}")

    if timeline.rejected:
        print("\nrejected (not on the timeline; SPEC §4 a rejected conclusion asserts nothing)")
        for entry in timeline.rejected:
            print(f"  {_event(entry.event)}  {entry.as_written or 'no date'}")

    print(
        f"\nthe chronology stands on {timeline.witness_count} "
        f"distinct {'extract' if timeline.witness_count == 1 else 'extracts'}"
    )


def handle_person(args: argparse.Namespace) -> int:
    """Print one person: who they are, the tree around them, and what happened when."""
    conn = _open_or_refuse(Path(str(args.db)), "person")
    if conn is None:
        return EXIT_FAILURE
    try:
        page = load_person_page(conn, args.person, _read(args))
    except (RecordNotFoundError, RepositoryError, sqlite3.Error) as exc:
        print(f"gpro person: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    person = page.person
    print(f"{person.id}  {person.display_name}")
    print(f"  {_years(person.birth_year, person.death_year)}  {person.sex or 'sex not recorded'}")
    _render_tree(page.tree)
    _render_timeline(page.timeline)
    count = page.witness_count()
    print(
        f"\nthis page asserts {count} distinct supporting {'extract' if count == 1 else 'extracts'}"
    )
    if page.contested_links:
        print("\ncompeting parentage")
        for link in page.contested_links:
            print(f"  {link}")

    if page.open_conflicts:
        print("\ndisagreements still blocking this person")
        for conflict in page.open_conflicts:
            print(f"  {conflict.field_name}  {_severity(conflict.severity)}")
            for side in conflict.sides:
                print(f"    side {side.side} ({side.owner}): {side.assertion}")
    else:
        print("\ndisagreements: none outstanding on this person")

    if page.settled_conflicts:
        print("\nsettled here, still on the record")
        for conflict in page.settled_conflicts:
            print(f"  {conflict.field_name}  {conflict.outcome_label or 'closed'}")
    return EXIT_OK


__all__ = ["handle_person", "handle_tree"]
