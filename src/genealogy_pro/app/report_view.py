"""Assemble a research report from the database (Task 2.2, SPEC §1 story 6, AD-14).

The thin layer again: the queries live in the repositories, the verdict comes from `evidence.chain`,
the ordering from `evidence.timeline`, the ranking from `evidence.coverage`, and this module only
puts those pieces on a page. A report that did its own arithmetic would be a fourth opinion about
one conclusion (ADR-019), and the fourth opinion is the one printed and handed to a relative.

Nothing here decides anything, and nothing here prints a percentage. SPEC §4 says confidence is not
a probability, and a printed page is exactly where "84%" becomes a family fact.
"""

from __future__ import annotations

import sqlite3
from typing import Final

from genealogy_pro.app.chain_view import load_chain
from genealogy_pro.app.conflict_view import ConflictView
from genealogy_pro.app.coverage_view import load_coverage
from genealogy_pro.app.person_page import PersonPage, load_person_page
from genealogy_pro.app.privacy_view import judgement_for
from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.enums import TriState
from genealogy_pro.evidence.tree_view import TreeLink
from genealogy_pro.privacy.living import LivingJudgement
from genealogy_pro.reports.argument import build_proof_argument
from genealogy_pro.reports.document import ReportDocument, ReportRow, ReportSection
from genealogy_pro.storage.repositories import RecordNotFoundError

TITLE: Final[str] = "Research report"

FOOTER: Final[str] = (
    "Print with your browser's Print command: the page carries print CSS sized for A4. Every "
    "figure on it is a count or a named band, never a percentage, and confidence is a point total "
    "against a policy, never a probability (SPEC §4)."
)

#: One scan for the person's live conclusions, in id order. The report prints the chain's verdict
# for each, so it must read the same rows the gate read — no separate ranking of its own.
_LIVE_CLAIMS_SQL: Final[str] = (
    "SELECT id FROM claim WHERE subject_person_id = :person AND tombstoned_at IS NULL ORDER BY id"
)


def _judgement(conn: sqlite3.Connection, person_id: str) -> LivingJudgement:
    """The living verdict for one person, from the same rule every export reads (ADR-032)."""
    judgement = judgement_for(conn, person_id)
    if judgement is None:
        raise RecordNotFoundError(f"no live person {person_id} to report on")
    return judgement


def _person_section(
    person: Person, judgement: LivingJudgement, reference_year: int | None
) -> ReportSection:
    """Who the report is about, and how the tool knows whether they are living."""
    origin = (
        f"The year {reference_year} was asked for, but this page redacts on the stored flag: "
        "`gpro privacy derive --year YYYY` is what turns an inference into a row a file can be "
        "held to (ADR-031)."
        if reference_year is not None
        else "Living status is the flag the record stores; `gpro privacy derive --year YYYY` is "
        "what writes one where the records allow it."
    )
    return ReportSection(
        heading="The person",
        rows=(
            ReportRow(
                subject=person.display_name or person.id,
                statement=person.normalized_name,
                strength=(
                    "living"
                    if judgement.effective is TriState.YES
                    else "not living"
                    if judgement.effective is TriState.NO
                    else "unknown: the records cannot place this person"
                ),
                source=judgement.reason,
            ),
        ),
        caveat=(
            origin + " A person the rule cannot place is reported as unknown, never assumed dead "
            "(AD-13), and their dates are withheld here exactly as they are withheld in an export."
        ),
    )


def _chronology(page: PersonPage, *, redacted: bool) -> ReportSection:
    """The timeline as a table, with undated and rejected entries named rather than dropped.

    A living person's dates are withheld here exactly as they are withheld in a GEDCOM (AD-13). The
    row still prints, saying that a date exists and was not written: a missing line in a printed
    table reads as "no date is known", which is a different claim from "you are not being told".
    """
    rows = tuple(
        ReportRow(
            subject=entry.event,
            statement=(
                "date withheld: this person is flagged living (AD-13)"
                if redacted
                else entry.as_written or "no date recorded"
            ),
            strength="withheld"
            if redacted
            else (
                entry.status.value
                if entry.band is None
                else f"{entry.status.value} ({entry.band.value})"
            ),
            source=f"{entry.evidence_count} extract(s)",
            withheld=redacted,
        )
        for entry in page.timeline.entries
    )
    notes = tuple(
        f"{entry.event}: {'date withheld (AD-13)' if redacted else entry.as_written or 'no date'}"
        " — cannot be placed on the timeline"
        for entry in page.timeline.undated
    ) + tuple(
        f"{entry.event}: {'date withheld (AD-13)' if redacted else entry.as_written or 'no date'}"
        " — rejected, kept on the record"
        for entry in page.timeline.rejected
    )
    return ReportSection(
        heading="Chronology",
        rows=rows,
        notes=notes,
        caveat=(
            f"{page.timeline.witness_count} distinct extract(s) behind this chronology."
            if page.timeline.witness_count
            else "No extract stands behind any date on this page."
        ),
    )


def _verdicts(conn: sqlite3.Connection, person_id: str) -> ReportSection:
    """One line per conclusion about the person, each carrying the chain's own words.

    The `chain is None` branch is an invariant check, not a hedge: this query and `load_chain` read
    the same row through the same retired filter, so a live row that yields no chain means the two
    read paths have disagreed. That is a bug, and it is reported as one rather than quietly skipped.
    """
    rows = []
    for row in conn.execute(_LIVE_CLAIMS_SQL, {"person": person_id}).fetchall():
        chain = load_chain(conn, row["id"])
        if chain is None:
            raise RecordNotFoundError(f"{row['id']} is live but has no chain to read")
        rows.append(
            ReportRow(
                subject=chain.claim_type.value,
                statement=chain.verdict,
                strength="proven" if chain.proven else "not proven",
                source=f"{chain.source_count()} document(s)",
            )
        )
    return ReportSection(
        heading="What is proven, and what is not",
        rows=tuple(rows),
        caveat=(
            "Verdicts are copied from the chain view, word for word."
            if rows
            else "No conclusion is on record for this person yet."
        ),
    )


def _conflicts(conflicts: tuple[ConflictView, ...]) -> ReportSection:
    """Disagreements on file, both sides named, resolved ones labelled as resolved."""
    rows = tuple(
        ReportRow(
            subject=conflict.subject_label,
            statement=f"{conflict.field_name}: {conflict.explanation}",
            strength="resolved" if conflict.resolved else f"open ({conflict.severity})",
            source=conflict.id,
        )
        for conflict in conflicts
    )
    return ReportSection(
        heading="Disagreements on file",
        rows=rows,
        caveat="Nothing disagrees with this person's record."
        if not rows
        else "Both sides stay on the page; an unresolved major costs proof (SPEC §5).",
    )


def _relationships(links: tuple[TreeLink, ...]) -> ReportSection:
    """Each drawn line with the number of extracts behind it — a count, never a percentage."""
    rows = tuple(
        ReportRow(
            subject=f"{link.child_id} ← {link.slot.value} {link.parent_id}",
            statement="drawn" if link.evidence_ids else "not drawn",
            strength=(
                "no extract behind it"
                if not link.evidence_ids
                else f"{len(link.evidence_ids)} extract(s)"
            ),
            source=", ".join(link.claim_ids) or "no claim",
        )
        for link in links
    )
    return ReportSection(
        heading="Relationships",
        rows=rows,
        caveat="Every line the tree draws has at least one extract behind it."
        if rows
        else "This person has no relationships on record yet.",
    )


def _next_steps(conn: sqlite3.Connection, person_id: str) -> ReportSection:
    """The coverage report's advice for this person, in the dashboard's own ranking."""
    notes = tuple(
        advice
        for gap in load_coverage(conn).gaps
        if gap.person_id == person_id
        for advice in gap.advice
    )
    return ReportSection(
        heading="Next steps",
        notes=notes,
        caveat="Taken from the coverage report, in the same ranking the dashboard shows."
        if notes
        else "The coverage report finds no gap for this person.",
    )


def build_person_report(
    conn: sqlite3.Connection,
    person_id: str,
    *,
    reference_year: int | None = None,
) -> ReportDocument:
    """The whole report for one person: who, when, what is proven, what disagrees, what is next."""
    # The living verdict first: it is the same query an export runs, and if the person is not
    # there, the page lookup would raise a different message for the same fact.
    judgement = _judgement(conn, person_id)
    page = load_person_page(conn, person_id)

    return ReportDocument(
        title=f"{TITLE}: {page.person.display_name or person_id}",
        subject=page.person.display_name or person_id,
        generated_from=person_id,
        reference_year=reference_year,
        sections=(
            _person_section(page.person, judgement, reference_year),
            _chronology(page, redacted=judgement.redact),
            _verdicts(conn, person_id),
            _conflicts(page.conflicts),
            _relationships(page.tree.links),
            _next_steps(conn, person_id),
        ),
        footer=FOOTER,
    )


def build_proof_report(conn: sqlite3.Connection, claim_id: str) -> ReportDocument:
    """One conclusion's proof argument as a printable page, redacted if its subject is living."""
    chain = load_chain(conn, claim_id)
    if chain is None:
        raise RecordNotFoundError(f"no live conclusion {claim_id} to argue from")
    judgement = _judgement(conn, chain.subject_person_id)
    return build_proof_argument(chain, redacted=judgement.redact)
