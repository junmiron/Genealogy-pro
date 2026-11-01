"""Sweeping a database for the disagreements it already contains (Task 1.15; SPEC §4, §5, §14).

The comparison itself is a pure function tested in `tests/unit/evidence/test_conflict_scan.py`.
These tests are the ones only a database can answer: which claims get read, what gets filed, what
a second sweep does to a corpus that is already filed, and what the view hands back to a screen
that has to show both sides and say which of them still blocks proof.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from itertools import count
from pathlib import Path

import pytest

from genealogy_pro.app.conflict_view import load_conflicts, scan_conflicts
from genealogy_pro.domain.entities import (
    Claim,
    Contradiction,
    ContradictionResolution,
    ContradictionSide,
    Evidence,
    Person,
    Source,
)
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    ConflictSeverity,
    EvidenceType,
    LineageRole,
    ProviderKind,
    ResolutionOutcome,
    SourceTier,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage import provenance_log
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.provenance_log import ProvenanceEvent
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    ContradictionRepository,
    EvidenceRepository,
    PersonRepository,
    SourceRepository,
)

MOMENT = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "conflicts.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


class Corpus:
    """Providers, documents and places, so a claim can be written without the test fighting FKs."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        provider_id = new_id(IdPrefix.PROVIDER)
        conn.execute(
            "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
            (provider_id, "ARCHIP", str(ProviderKind.RECORDS), MOMENT.isoformat()),
        )
        self.provider_id = provider_id

    def person(self, name: str, *, given_name: str = "", surname: str = "") -> str:
        person_id = new_id(IdPrefix.PERSON)
        PersonRepository(self.conn).create(
            Person(id=person_id, normalized_name=name, given_name=given_name, surname=surname),
            reason="fixture",
        )
        return person_id

    def document(self, text: str) -> str:
        source_id = new_id(IdPrefix.SOURCE)
        SourceRepository(self.conn).create(
            Source(
                id=source_id,
                provider_id=self.provider_id,
                title=text,
                citation=text,
                retrieved_at=MOMENT,
                tier=SourceTier.PRIMARY,
            ),
            reason="fixture",
        )
        evidence_id = new_id(IdPrefix.EVIDENCE)
        EvidenceRepository(self.conn).create(
            Evidence(
                id=evidence_id,
                source_id=source_id,
                evidence_type=EvidenceType.BIRTH_DATE,
                extracted_text=text,
                created_at=MOMENT,
                confidence=90,
            ),
            reason="fixture",
        )
        return evidence_id

    def place(self, label: str, *, authority: str | None = None) -> str:
        place_id = new_id(IdPrefix.PLACE)
        self.conn.execute(
            "INSERT INTO place (id, label, label_folded, authority_id, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (place_id, label, label.lower(), authority, MOMENT.isoformat()),
        )
        return place_id

    def retire_place(self, place_id: str) -> None:
        self.conn.execute(
            "UPDATE place SET tombstoned_at = ? WHERE id = ?",
            (MOMENT.isoformat(), place_id),
        )

    def event(
        self, kind: ClaimType, subject: str, *, date: str | None = None, place: str | None = None
    ) -> str:
        claim_id = new_id(IdPrefix.CLAIM)
        ClaimRepository(self.conn).create(
            Claim(
                id=claim_id,
                claim_type=kind,
                subject_person_id=subject,
                status=ClaimStatus.HYPOTHESIS,
                event_date=date,
                place_id=place,
            ),
            [self.document("register entry")],
            reason="fixture",
        )
        return claim_id

    def conclusion(self, kind: ClaimType, subject: str) -> str:
        """A conclusion about a person with no lineage role, for conflicts filed on claims."""
        claim_id = new_id(IdPrefix.CLAIM)
        ClaimRepository(self.conn).create(
            Claim(
                id=claim_id,
                claim_type=kind,
                subject_person_id=subject,
                status=ClaimStatus.HYPOTHESIS,
            ),
            [self.document("register entry")],
            reason="fixture",
        )
        return claim_id

    def parentage(self, child: str, parent: str, role: LineageRole) -> str:
        claim_id = new_id(IdPrefix.CLAIM)
        ClaimRepository(self.conn).create(
            Claim(
                id=claim_id,
                claim_type=ClaimType.PARENT_CHILD,
                subject_person_id=child,
                status=ClaimStatus.HYPOTHESIS,
            ),
            [self.document("register entry")],
            reason="fixture",
        )
        self.conn.executemany(
            "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?, ?, ?)",
            [(claim_id, child, str(LineageRole.CHILD)), (claim_id, parent, str(role))],
        )
        return claim_id


def filed(conn: sqlite3.Connection) -> list:
    return ContradictionRepository(conn).live_all()


def test_a_sweep_files_the_disagreement_it_finds(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora", given_name="Aurora", surname="Outeiro")
    corpus.event(ClaimType.BIRTH, aurora, date="1884-03-12")
    corpus.event(ClaimType.BIRTH, aurora, date="1885")

    report = scan_conflicts(db)

    assert report.conflicts_found == 1
    assert report.filed == 1
    assert report.already_on_file == 0
    assert len(filed(db)) == 1


def test_a_sweep_is_idempotent(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    corpus.event(ClaimType.BIRTH, aurora, date="1884-03-12")
    corpus.event(ClaimType.BIRTH, aurora, date="1885")

    first = scan_conflicts(db)
    second = scan_conflicts(db)

    assert (first.filed, first.already_on_file) == (1, 0)
    assert (second.filed, second.already_on_file) == (0, 1)
    assert len(filed(db)) == 1


def _nothing_filed(conn: sqlite3.Connection) -> bool:
    """No contradiction row, no side, no audit entry: the sweep wrote nothing at all."""
    return (
        conn.execute("SELECT COUNT(*) AS n FROM contradiction").fetchone()["n"] == 0
        and conn.execute("SELECT COUNT(*) AS n FROM contradiction_side").fetchone()["n"] == 0
        and conn.execute(
            "SELECT COUNT(*) AS n FROM provenance_log WHERE entity_id LIKE 'CON%'"
        ).fetchone()["n"]
        == 0
    )


def _fail_on_second_filing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Raise on the sweep's second audit append, so a halfway sweep is driven for real."""
    append = provenance_log.append
    filings = count()

    def io_fault(
        connection: sqlite3.Connection,
        mutation: provenance_log.Mutation,
        *,
        at: datetime | None = None,
    ) -> ProvenanceEvent:
        if next(filings) == 1:
            raise sqlite3.OperationalError("disk I/O error")
        return append(connection, mutation, at=at)

    monkeypatch.setattr(provenance_log, "append", io_fault)


def _two_disagreements(corpus: Corpus) -> None:
    """Two people, each with two live conclusions about the same birth date."""
    aurora = corpus.person("Outeiro, Aurora")
    benito = corpus.person("Outeiro, Benito")
    corpus.event(ClaimType.BIRTH, aurora, date="1884-03-12")
    corpus.event(ClaimType.BIRTH, aurora, date="1885")
    corpus.event(ClaimType.BIRTH, benito, date="1890-06-01")
    corpus.event(ClaimType.BIRTH, benito, date="1891")


def test_a_sweep_that_fails_halfway_files_nothing(
    db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The sweep is one transaction: a fault mid-way leaves nothing half-filed (SPEC §12).

    The report a sweep prints is a claim about the rows it wrote. If the second filing dies and
    the first survives, the report says "2 filed" while the database holds 1 -- a corpus whose
    counts do not match its contents.
    """
    _two_disagreements(Corpus(db))
    _fail_on_second_filing(monkeypatch)

    with pytest.raises(sqlite3.OperationalError):
        scan_conflicts(db)

    assert _nothing_filed(db)
    assert db.in_transaction is False


def test_a_sweep_inside_someone_else_s_transaction_does_not_commit_it(
    db: sqlite3.Connection,
) -> None:
    """A caller batching several writes owns the transaction; the sweep joins, it does not end.

    If the sweep committed on its own, a caller that began a transaction and then rolled back would
    find the conflicts still on disk -- the half-written corpus SPEC §12 forbids.
    """
    _two_disagreements(Corpus(db))

    db.execute("BEGIN IMMEDIATE")
    report = scan_conflicts(db)
    assert db.in_transaction
    assert report.filed == 2
    db.execute("ROLLBACK")

    assert _nothing_filed(db)


def test_a_sweep_inside_another_transaction_that_fails_leaves_it_open_for_its_owner(
    db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The sweep rolls back only what it started; the caller decides about its own work."""
    _two_disagreements(Corpus(db))
    _fail_on_second_filing(monkeypatch)

    db.execute("BEGIN IMMEDIATE")
    with pytest.raises(sqlite3.OperationalError):
        scan_conflicts(db)

    assert db.in_transaction
    db.execute("ROLLBACK")
    assert _nothing_filed(db)


def test_a_sweep_names_the_field_the_sides_disagree_on(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    corpus.event(ClaimType.DEATH, aurora, date="1960-01-04")
    corpus.event(ClaimType.DEATH, aurora, date="1962")

    scan_conflicts(db)
    conflict = load_conflicts(db)[0]

    assert conflict.field_name == "death_date"
    assert not conflict.resolved
    assert conflict.severity == "major"


def test_three_claims_with_two_texts_file_one_conflict(db: sqlite3.Connection) -> None:
    """Three pairs, two distinct statements: the duplicate guard is what keeps the count honest."""
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    corpus.event(ClaimType.BIRTH, aurora, date="1884-03-12")
    corpus.event(ClaimType.BIRTH, aurora, date="1884-03-12")
    corpus.event(ClaimType.BIRTH, aurora, date="1885")

    report = scan_conflicts(db)

    assert report.conflicts_found == 2
    assert report.filed == 1
    assert report.already_on_file == 1
    assert len(filed(db)) == 1


def test_a_settled_conflict_is_not_refiled(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    first = corpus.event(ClaimType.BIRTH, aurora, date="1884-03-12")
    second = corpus.event(ClaimType.BIRTH, aurora, date="1885")

    scan_conflicts(db)
    conflict = load_conflicts(db)[0]
    ContradictionRepository(db).resolve(
        conflict.id,
        ContradictionResolution(outcome=ResolutionOutcome.RESOLVED_IN_FAVOUR, preferred_side=1),
        reason="the baptism is exact",
    )

    report = scan_conflicts(db, aurora)
    assert (report.filed, report.already_on_file) == (0, 1)
    assert len(filed(db)) == 1

    view = load_conflicts(db, aurora, include_resolved=True)
    assert len(view) == 1
    assert view[0].resolved
    assert view[0].outcome == "resolved_in_favour"
    assert view[0].preferred_side == 1
    assert len(load_conflicts(db, aurora)) == 0
    del first, second


def test_a_rejected_conclusion_is_not_swept(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    corpus.event(ClaimType.BIRTH, aurora, date="1884-03-12")
    rejected = corpus.event(ClaimType.BIRTH, aurora, date="1885")
    ClaimRepository(db).change_status(rejected, ClaimStatus.REJECTED, reason="the index is wrong")

    report = scan_conflicts(db)

    assert report.claims_swept == 1
    assert report.conflicts_found == 0
    assert len(filed(db)) == 0


def test_a_retired_place_is_reported_as_uncomparable(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    village = corpus.place("Aldeia do Rio")
    corpus.retire_place(village)
    corpus.event(ClaimType.BIRTH, aurora, place=village)

    report = scan_conflicts(db)

    assert report.conflicts_found == 0
    assert len(report.notes) == 1
    assert "retired or not yet resolved" in report.notes[0]


def test_a_sweep_with_nothing_to_compare_reports_zero(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    corpus.event(ClaimType.BIRTH, aurora, date="1884-03-12")

    report = scan_conflicts(db)
    assert report.claims_swept == 1
    assert report.statements == 1
    assert report.conflicts_found == 0
    assert report.filed == 0


def test_parent_position_for_one_child_is_a_field_family(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora", given_name="Aurora", surname="Outeiro")
    jacinto = corpus.person("Outeiro, Jacinto", given_name="Jacinto", surname="Outeiro")
    maria = corpus.person("Seoane, Maria", given_name="Maria", surname="Seoane")

    corpus.parentage(aurora, jacinto, LineageRole.MOTHER)
    corpus.parentage(aurora, maria, LineageRole.MOTHER)

    report = scan_conflicts(db)
    assert report.conflicts_found == 1
    conflict = load_conflicts(db)[0]
    assert conflict.field_name == "mother"
    assert {side.assertion for side in conflict.sides} == {"Jacinto Outeiro", "Maria Seoane"}


def test_one_person_claimed_as_both_parents_of_a_child_is_filed(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    maria = corpus.person("Seoane, Maria")

    corpus.parentage(aurora, maria, LineageRole.MOTHER)
    corpus.parentage(aurora, maria, LineageRole.FATHER)

    scan_conflicts(db)
    conflict = load_conflicts(db)[0]

    assert conflict.field_name == "parent_position"
    assert conflict.explanation
    assert len(conflict.sides) == 2


def test_a_person_is_not_in_conflict_with_their_two_parents(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    jacinto = corpus.person("Outeiro, Jacinto")
    maria = corpus.person("Seoane, Maria")

    corpus.parentage(aurora, jacinto, LineageRole.FATHER)
    corpus.parentage(aurora, maria, LineageRole.MOTHER)

    assert scan_conflicts(db).conflicts_found == 0


def test_two_peoples_records_are_not_read_as_one_disagreement(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    brother = corpus.person("Outeiro, Xoan")

    corpus.event(ClaimType.BIRTH, aurora, date="1884")
    corpus.event(ClaimType.BIRTH, brother, date="1890")

    report = scan_conflicts(db)
    assert report.claims_swept == 2
    assert report.conflicts_found == 0


def test_sides_carry_the_documents_behind_them(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    baptism = corpus.document("baptism entry, 12 March 1884")
    index = corpus.document("civil index card")

    first = new_id(IdPrefix.CLAIM)
    ClaimRepository(db).create(
        Claim(
            id=first,
            claim_type=ClaimType.BIRTH,
            subject_person_id=aurora,
            status=ClaimStatus.HYPOTHESIS,
            event_date="1884-03-12",
        ),
        [baptism],
        reason="fixture",
    )
    second = new_id(IdPrefix.CLAIM)
    ClaimRepository(db).create(
        Claim(
            id=second,
            claim_type=ClaimType.BIRTH,
            subject_person_id=aurora,
            status=ClaimStatus.HYPOTHESIS,
            event_date="1885",
        ),
        [index],
        reason="fixture",
    )

    scan_conflicts(db)
    conflict = load_conflicts(db)[0]

    assert [side.sources for side in conflict.sides] == [
        ("baptism entry, 12 March 1884",),
        ("civil index card",),
    ]
    assert all(side.owner == "conclusion" for side in conflict.sides)


def test_a_place_inside_the_same_parish_is_not_a_conflict(db: sqlite3.Connection) -> None:
    """The jurisdiction chain is what turns "village" and "parish" into one answer (SPEC §4)."""
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    village = corpus.place("Aldeia do Rio", authority="Q789")
    parish = corpus.place("Santiago", authority="Q123")
    db.execute(
        "INSERT INTO jurisdiction_assertion (place_id, parent_label, level, parent_authority_id,"
        " from_year, to_year) VALUES (?, ?, ?, ?, ?, ?)",
        (village, "Santiago", "parish", "Q123", 1800, 1930),
    )
    corpus.event(ClaimType.BIRTH, aurora, place=village)
    corpus.event(ClaimType.BIRTH, aurora, place=parish)

    report = scan_conflicts(db)
    assert report.conflicts_found == 1
    conflict = load_conflicts(db)[0]
    assert conflict.field_name == "birth_place"
    assert conflict.severity == "minor"
    assert {side.assertion for side in conflict.sides} == {"Aldeia do Rio", "Santiago"}


def test_two_bare_labels_say_nothing_until_the_catalog_decides(db: sqlite3.Connection) -> None:
    """Two bare labels may be one hamlet twice; the sweep abstains rather than guess."""
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    corpus.event(ClaimType.BIRTH, aurora, place=corpus.place("Ourense"))
    corpus.event(ClaimType.BIRTH, aurora, place=corpus.place("Ourense, Florida"))

    report = scan_conflicts(db)
    assert report.conflicts_found == 0
    assert report.statements == 2


def test_a_side_citing_an_extract_gets_that_extract_title(db: sqlite3.Connection) -> None:
    """A side may come from an extract rather than a conclusion; its source still has to show."""
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    extract = corpus.document("family notebook, page 4")
    ContradictionRepository(db).record(
        Contradiction(
            id=new_id(IdPrefix.CONTRADICTION),
            subject_kind="person",
            subject_id=aurora,
            field_name="birth_date",
            explanation="the notebook and the register give different years",
            sides=(
                ContradictionSide(side=1, assertion="1884", evidence_id=extract),
                ContradictionSide(side=2, assertion="1885"),
            ),
            severity=ConflictSeverity.MAJOR,
        ),
        reason="filed by hand",
    )

    conflict = load_conflicts(db)[0]
    assert conflict.sides[0].owner == "extract"
    assert conflict.sides[0].sources == ("family notebook, page 4",)
    assert conflict.sides[1].sources == ()


def test_the_same_two_claims_disagreeing_on_two_fields_stay_two_conflicts(
    db: sqlite3.Connection,
) -> None:
    """The duplicate guard matches field too: a date fight and a place fight are not one item."""
    corpus = Corpus(db)
    aurora = corpus.person("Outeiro, Aurora")
    first = corpus.event(ClaimType.BIRTH, aurora, date="1884-03-12")
    second = corpus.event(ClaimType.BIRTH, aurora, date="1885")

    ContradictionRepository(db).record(
        Contradiction(
            id=new_id(IdPrefix.CONTRADICTION),
            subject_kind="person",
            subject_id=aurora,
            field_name="mother",
            explanation="filed by hand before the sweep ran",
            sides=(
                ContradictionSide(side=1, assertion="Maria", claim_id=first),
                ContradictionSide(side=2, assertion="Rosa", claim_id=second),
            ),
            severity=ConflictSeverity.MAJOR,
        ),
        reason="filed by hand",
    )

    report = scan_conflicts(db)
    assert report.conflicts_found == 1
    assert report.filed == 1
    assert report.already_on_file == 0
    assert len(filed(db)) == 2
    assert {conflict.field_name for conflict in load_conflicts(db)} == {"mother", "birth_date"}


def test_a_disagreement_about_a_conclusion_is_not_mislabelled_as_a_person(
    db: sqlite3.Connection,
) -> None:
    """A conflict filed on a claim keeps the claim as its subject, and says so plainly.

    SPEC §4 allows a contradiction to be recorded against a conclusion. Naming a person there
    would invent a subject the filing never had, so the id stands as the label.
    """
    corpus = Corpus(db)
    claim = corpus.conclusion(
        ClaimType.OCCUPATION, corpus.person("Someone Famous", surname="Famous")
    )
    ContradictionRepository(db).record(
        Contradiction(
            id=new_id(IdPrefix.CONTRADICTION),
            subject_kind="claim",
            subject_id=claim,
            field_name="occupation",
            explanation="two records give this conclusion two different values",
            sides=(
                ContradictionSide(side=1, claim_id=claim, assertion="carpenter"),
                ContradictionSide(side=2, assertion="mason"),
            ),
        )
    )

    shown = load_conflicts(db)

    assert len(shown) == 1
    assert shown[0].subject_label == claim
    assert shown[0].field_name == "occupation"


def test_a_sweep_with_no_conclusions_reports_zero(db: sqlite3.Connection) -> None:
    Corpus(db)
    report = scan_conflicts(db)
    assert report.claims_swept == 0
    assert report.statements == 0
    assert report.conflicts_found == 0
    assert not report.notes


def test_a_wide_sweep_stays_inside_the_read_budget(db: sqlite3.Connection) -> None:
    """A sweep of 1,000 live conclusions finishes inside SPEC §13's deterministic-read target.

    The number is asserted, not observed once: if a sweep ever drifts past 200 ms the gate fails on
    every commit rather than surfacing as a slow afternoon a year later.
    """
    corpus = Corpus(db)
    people = [corpus.person(f"Person {index}", surname=f"Surname {index}") for index in range(500)]
    places = [corpus.place(f"Village {index}") for index in range(100)]
    for index, person in enumerate(people):
        corpus.event(
            ClaimType.BIRTH,
            person,
            date=f"18{80 + index % 20}-01-01",
            place=places[index % len(places)],
        )
        corpus.event(ClaimType.DEATH, person, date=f"19{index % 100}-06-01")

    start = time.perf_counter()
    report = scan_conflicts(db)
    sweep_ms = (time.perf_counter() - start) * 1000
    start = time.perf_counter()
    load_conflicts(db)
    read_ms = (time.perf_counter() - start) * 1000

    assert report.claims_swept == 1000
    assert sweep_ms < 200
    assert read_ms < 200
