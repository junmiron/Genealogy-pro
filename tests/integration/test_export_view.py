"""Exporting a database as GEDCOM 5.5.1 and reading it back (Task 1.16; SPEC §14 acceptance 6).

The pure writer is tested in `tests/unit/gedcom/test_writer.py`. What only a database can answer is
the harder half: which rows the export is allowed to write, what it must admit it cannot carry, and
whether the file it wrote re-imports into the shape it came from.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.app.export_view import build_export, render_export_report, write_export
from genealogy_pro.domain.entities import (
    Claim,
    ClaimRole,
    Contradiction,
    ContradictionSide,
    Evidence,
    MediaObject,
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
    SourceTier,
    TriState,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.gedcom.importer import ImportRequest, import_gedcom
from genealogy_pro.storage import fts, provenance_log
from genealogy_pro.storage.engine import connect, foreign_key_check
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    ClaimAttachments,
    ClaimRepository,
    ContradictionRepository,
    EvidenceRepository,
    MediaRepository,
    PersonRepository,
    SourceRepository,
)

MOMENT = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
FIXTURE_DIR = Path("tests/fixtures/gedcom/myheritage_sample")


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "export.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


class Corpus:
    """Documents are keyed by title: a family citing "the register" three times has one source row,
    which is what makes the loss report's counts checkable against the rows."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        provider_id = new_id(IdPrefix.PROVIDER)
        conn.execute(
            "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
            (provider_id, "ARCHIP", str(ProviderKind.RECORDS), MOMENT.isoformat()),
        )
        self.provider_id = provider_id
        self.documents: dict[str, str] = {}

    def person(
        self, name: str, *, given: str = "", surname: str = "", living: TriState = TriState.NO
    ) -> str:
        person_id = new_id(IdPrefix.PERSON)
        PersonRepository(self.conn).create(
            Person(
                id=person_id,
                normalized_name=name,
                given_name=given,
                surname=surname,
                sex="F" if given in {"Rosa", "Aurora"} else "M",
                living=living,
            ),
            reason="fixture",
        )
        return person_id

    def document(
        self, title: str, text: str, *, confidence: int | None = None, retired: bool = False
    ) -> str:
        if title in self.documents:
            return self.documents[title]
        source_id = new_id(IdPrefix.SOURCE)
        SourceRepository(self.conn).create(
            Source(
                id=source_id,
                provider_id=self.provider_id,
                title=title,
                citation=title,
                retrieved_at=MOMENT,
                tier=SourceTier.PRIMARY,
                created_or_published="1884",
                repository_reference="Shelf 12",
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
                confidence=confidence,
            ),
            reason="fixture",
        )
        if retired:
            self.conn.execute(
                "UPDATE source SET tombstoned_at = ? WHERE id = ?",
                (MOMENT.isoformat(), source_id),
            )
        self.documents[title] = evidence_id
        return evidence_id

    def place(self, label: str) -> str:
        place_id = new_id(IdPrefix.PLACE)
        self.conn.execute(
            "INSERT INTO place (id, label, label_folded, authority_id, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (place_id, label, label.lower(), None, MOMENT.isoformat()),
        )
        return place_id

    def event(
        self,
        kind: ClaimType,
        subject: str,
        *,
        date: str | None = None,
        place: str | None = None,
        source: tuple[str, str] = ("the register", "the register says so"),
    ) -> str:
        claim_id = new_id(IdPrefix.CLAIM)
        ClaimRepository(self.conn).create(
            Claim(
                id=claim_id,
                claim_type=kind,
                subject_person_id=subject,
                status=ClaimStatus.PROVEN,
                event_date=date,
                place_id=self.place(place) if place else None,
            ),
            [self.document(*source)],
            reason="fixture",
        )
        return claim_id

    def parentage(self, child: str, father: str, mother: str) -> str:
        claim_id = new_id(IdPrefix.CLAIM)
        ClaimRepository(self.conn).create(
            Claim(
                id=claim_id,
                claim_type=ClaimType.PARENT_CHILD,
                subject_person_id=child,
                status=ClaimStatus.PROVEN,
            ),
            [self.document("the baptism", "baptism entry")],
            attachments=ClaimAttachments(
                roles=(
                    ClaimRole(claim_id, child, str(LineageRole.CHILD)),
                    ClaimRole(claim_id, father, str(LineageRole.FATHER)),
                    ClaimRole(claim_id, mother, str(LineageRole.MOTHER)),
                )
            ),
            reason="fixture",
        )
        return claim_id

    def retire(self, table: str, entity_id: str) -> None:
        self.conn.execute(
            f"UPDATE {table} SET tombstoned_at = ? WHERE id = ?",
            (MOMENT.isoformat(), entity_id),
        )


def family(corpus: Corpus) -> dict[str, str]:
    """Three people, four conclusions, two documents: the smallest corpus that exercises every
    record type the writer emits."""
    father = corpus.person("Seoane, Jacinto", given="Jacinto", surname="Seoane")
    mother = corpus.person("Outeiro, Rosa", given="Rosa", surname="Outeiro")
    child = corpus.person("Outeiro, Aurora", given="Aurora", surname="Outeiro")
    corpus.event(ClaimType.BIRTH, child, date="1884-03-12", place="Santiago de Compostela")
    corpus.event(
        ClaimType.DEATH,
        father,
        date="1930",
        source=("the burial register", "the burial register says so"),
    )
    corpus.event(ClaimType.MARRIAGE, father, date="1879", place="Pontevedra")
    corpus.parentage(child, father, mother)
    return {"father": father, "mother": mother, "child": child}


# ---------------------------------------------------------------- live rows only (SPEC §6 rule 4)


def test_a_retired_person_is_not_written_and_the_report_counts_the_omission(
    db: sqlite3.Connection,
) -> None:
    corpus = Corpus(db)
    ids = family(corpus)
    corpus.retire("person", ids["mother"])

    result = build_export(db)
    assert "Outeiro, Rosa" not in {person.name for person in result.document.persons}
    assert result.persons == 2
    entry = next(entry for entry in result.losses if entry.item == "retired people")
    assert entry.count == 1
    assert "dead person in somebody's tree" in entry.reason


def test_a_retired_conclusion_writes_no_event(db: sqlite3.Connection) -> None:
    """SPEC §6 rule 4: a retired conclusion supports nothing, so it cannot reappear as an event."""
    corpus = Corpus(db)
    ids = family(corpus)
    claim_id = corpus.event(ClaimType.RESIDENCE, ids["child"], date="1901", place="Vigo")
    corpus.retire("claim", claim_id)

    result = build_export(db)
    assert "RESI" not in result.data.decode()
    entry = next(entry for entry in result.losses if entry.item == "retired conclusions")
    assert entry.count == 1


def test_a_rejected_conclusion_is_neither_written_nor_counted_as_live(
    db: sqlite3.Connection,
) -> None:
    corpus = Corpus(db)
    ids = family(corpus)
    ClaimRepository(db).create(
        Claim(
            id=new_id(IdPrefix.CLAIM),
            claim_type=ClaimType.BIRTH,
            subject_person_id=ids["child"],
            status=ClaimStatus.REJECTED,
            event_date="1885",
        ),
        [corpus.document("the index card", "a later index")],
        reason="fixture",
    )

    result = build_export(db)
    assert "1885" not in result.data.decode()
    entry = next(entry for entry in result.losses if entry.item == "rejected conclusions")
    assert entry.count == 1
    assert result.conclusions == 4


def test_a_retired_document_writes_no_source_record_and_no_citation(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    ids = family(corpus)
    evidence_id = corpus.document("the withdrawn register", "quoted once", retired=True)
    ClaimRepository(db).create(
        Claim(
            id=new_id(IdPrefix.CLAIM),
            claim_type=ClaimType.RESIDENCE,
            subject_person_id=ids["child"],
            status=ClaimStatus.HYPOTHESIS,
            event_date="1901",
        ),
        [evidence_id],
        reason="fixture",
    )

    result = build_export(db)
    assert "the withdrawn register" not in {source.title for source in result.document.sources}
    assert len(result.document.sources) == 3  # the three the family rests on
    assert "the withdrawn register" not in result.data.decode()
    entry = next(entry for entry in result.losses if entry.item == "retired documents")
    assert entry.count == 1


def test_a_person_with_no_conclusions_is_still_written(db: sqlite3.Connection) -> None:
    """A name with nothing attached is not an error: it travels as a name and nothing else."""
    corpus = Corpus(db)
    lonely = corpus.person("Lions, Hugo", given="Hugo", surname="Lions")

    record = next(person for person in build_export(db).document.persons if person.uid == lonely)
    assert record.name == "Lions, Hugo"
    assert record.events == ()
    assert record.married_names == ()


# ---------------------------------------------------------------- determinism (SPEC §12)


def test_two_exports_of_the_same_database_are_the_same_bytes(db: sqlite3.Connection) -> None:
    """SPEC §12: nothing in the writer reads a clock and pointers follow sorted ids, so the same
    database always produces the same file."""
    corpus = Corpus(db)
    family(corpus)
    first = build_export(db).data
    for _ in range(3):
        assert build_export(db).data == first
    assert b"CHAN" not in first


def test_pointers_follow_sorted_ids_so_the_file_is_reproducible(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    ids = family(corpus)
    document = build_export(db).document
    ordered = sorted(document.persons, key=lambda person: person.uid)
    assert [person.record for person in ordered] == [person.record for person in document.persons]
    assert [person.record for person in document.persons] == ["I1", "I2", "I3"]
    assert len(set(ids.values())) == 3


def test_an_export_to_an_existing_path_replaces_it(tmp_path: Path) -> None:
    """A second export is the whole file again, not the old file with a second HEAD bolted on."""
    database = tmp_path / "twice.db"
    init_database(database)
    conn = connect(database)
    try:
        corpus = Corpus(conn)
        ids = family(corpus)
        write_export(conn, tmp_path / "out.ged")
        corpus.event(ClaimType.RESIDENCE, ids["child"], date="1901", place="Vigo")
        second = write_export(conn, tmp_path / "out.ged")

        text = (tmp_path / "out.ged").read_text(encoding="utf-8")
        assert text.count("0 HEAD\n") == 1
        assert text.endswith("0 TRLR\n")
        assert second.data == (tmp_path / "out.ged").read_bytes()
        assert "1884-03-12" in text and "1901" in text
    finally:
        conn.close()


# ---------------------------------------------------------------- the loss report


def test_the_report_names_the_parts_of_the_model_the_format_cannot_hold(
    db: sqlite3.Connection,
) -> None:
    corpus = Corpus(db)
    family(corpus)
    result = build_export(db)
    report = render_export_report(result, None)

    for item in (
        "audit-trail entries",
        "score components",
        "filed contradictions",
        "photograph-to-record associations",
        "root-original links between records",
        "living/not-living flags",
        "resolved places and their jurisdiction chains",
        "verdicts, scores and confidence bands",
    ):
        assert any(entry.item == item for entry in result.losses), item

    assert "not in the file, and why:" in report
    assert "%" not in report  # SPEC §10: a loss is a count, never a fraction of "completeness"
    assert result.held_back() > 0
    assert all(entry.reason and entry.remedy for entry in result.losses)


def test_every_count_in_the_report_matches_the_rows_on_disk(db: sqlite3.Connection) -> None:
    """A report that says 12 audit entries when the log holds 11 is a report about a database that
    does not exist."""
    corpus = Corpus(db)
    family(corpus)
    result = build_export(db)
    expected = {
        "audit-trail entries": db.execute("SELECT COUNT(*) FROM provenance_log").fetchone()[0],
        "score components": db.execute("SELECT COUNT(*) FROM claim_score_component").fetchone()[0],
        "filed contradictions": db.execute(
            "SELECT COUNT(*) FROM contradiction WHERE tombstoned_at IS NULL"
        ).fetchone()[0],
        "retired people": db.execute(
            "SELECT COUNT(*) FROM person WHERE tombstoned_at IS NOT NULL"
        ).fetchone()[0],
        "research questions": db.execute("SELECT COUNT(*) FROM research_question").fetchone()[0],
        "the producer's photo display tags": db.execute(
            "SELECT COUNT(*) FROM media_object"
            " WHERE tombstoned_at IS NULL AND (url IS NOT NULL OR path IS NOT NULL)"
        ).fetchone()[0],
    }
    for entry in result.losses:
        if entry.item in expected:
            assert entry.count == expected[entry.item], entry.item


def test_a_filed_contradiction_is_reported_as_a_loss(db: sqlite3.Connection) -> None:
    """GEDCOM cannot state that two sources disagree, so a filed contradiction is exactly the thing
    the report has to name instead of dropping quietly."""
    corpus = Corpus(db)
    ids = family(corpus)
    first = corpus.event(ClaimType.BIRTH, ids["child"], date="1884-03-12")
    second = corpus.event(
        ClaimType.BIRTH,
        ids["child"],
        date="1885",
        source=("the index card", "the index card says so"),
    )
    contradiction_id = new_id(IdPrefix.CONTRADICTION)
    ContradictionRepository(db).record(
        Contradiction(
            id=contradiction_id,
            subject_kind="person",
            subject_id=ids["child"],
            field_name="birth date",
            explanation="the register and the index card give two dates for one birth",
            sides=(
                ContradictionSide(side=1, assertion="1884-03-12", claim_id=first),
                ContradictionSide(side=2, assertion="1885", claim_id=second),
            ),
            severity=ConflictSeverity.MAJOR,
        ),
        reason="fixture",
        at=MOMENT,
    )

    result = build_export(db)
    entry = next(entry for entry in result.losses if entry.item == "filed contradictions")
    assert entry.count == 1
    assert "two sources disagreeing" in entry.reason
    assert "gpro conflicts" in entry.remedy
    assert "1 filed contradictions" in render_export_report(result, None)


def test_a_rated_extract_carries_its_quay_and_its_citation_text(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    ids = family(corpus)
    claim_id = corpus.event(
        ClaimType.RESIDENCE,
        ids["child"],
        date="1901",
        source=("the parish register", "an original entry"),
    )
    # The rating a researcher gives a citation lives on the support row, not the extract.
    db.execute("UPDATE claim_support SET quality = 3 WHERE claim_id = ?", (claim_id,))

    text = build_export(db).data.decode()
    assert "the parish register" in text
    assert "QUAY 3" in text
    assert "an original entry" in text


def test_a_citation_nobody_rated_writes_no_quay(db: sqlite3.Connection) -> None:
    """SPEC §12: NULL must stay distinguishable from 1. `QUAY 1` means "data unstated", so writing
    it for a citation nobody judged would attach a quality the researcher never asserted."""
    corpus = Corpus(db)
    ids = family(corpus)
    claim_id = corpus.event(ClaimType.RESIDENCE, ids["child"], date="1901", place="Vigo")
    db.execute(
        "INSERT INTO claim_score_component (claim_id, component, value, weight, policy_version)"
        " VALUES (?, 'citation_quality', 1.0, 20, 1)",
        (claim_id,),
    )

    text = build_export(db).data.decode()
    resi = text.split("1 RESI")[1].split("\n0 @")[0]
    assert "SOUR @S" in resi
    assert "QUAY" not in resi  # the score is a model fact, not a citation the researcher rated


def test_the_report_counts_what_this_reader_cannot_parse_back(db: sqlite3.Connection) -> None:
    """An occupation written as `OCCU` is valid GEDCOM that this tool's reader does not turn into a
    claim yet, so the report has to say the round trip is not guaranteed (mapping doc §11)."""
    corpus = Corpus(db)
    ids = family(corpus)
    corpus.event(ClaimType.OCCUPATION, ids["father"], date="1901")
    corpus.event(ClaimType.MIGRATION, ids["mother"], date="1871")

    result = build_export(db)
    text = result.data.decode()
    assert "1 OCCU" in text and "1 IMIG" in text
    assert result.events_not_read_back == 2
    assert "does not parse yet" in render_export_report(result, None)


def test_an_occupation_lands_on_the_occupation_tag_not_the_place(db: sqlite3.Connection) -> None:
    """`OCCU` describes the job. Putting it under `PLAC` would tell a reader somebody farmed a
    field called "farmer"."""
    corpus = Corpus(db)
    ids = family(corpus)
    ClaimRepository(db).create(
        Claim(
            id=new_id(IdPrefix.CLAIM),
            claim_type=ClaimType.OCCUPATION,
            subject_person_id=ids["father"],
            status=ClaimStatus.PROVEN,
            value="farmer",
            place_id=corpus.place("Pontevedra"),
        ),
        [corpus.document("the census", "a household in Pontevedra")],
        reason="fixture",
    )

    text = build_export(db).data.decode()
    occu = text.split("1 OCCU")[1].split("\n0 @")[0]
    assert "OCCU farmer" in text  # the job on the job tag, not as a place
    assert "PLAC Pontevedra" in occu
    assert "OCCU Pontevedra" not in text


def test_families_without_a_stated_marriage_are_flagged(db: sqlite3.Connection) -> None:
    """Mapping doc §3: a GEDCOM family is always read as a marriage, so re-importing a family with
    no MARR block invents a conclusion. The report says so before the researcher finds out."""
    corpus = Corpus(db)
    father = corpus.person("Seoane, Jacinto", given="Jacinto", surname="Seoane")
    mother = corpus.person("Outeiro, Rosa", given="Rosa", surname="Outeiro")
    child = corpus.person("Outeiro, Aurora", given="Aurora", surname="Outeiro")
    corpus.parentage(child, father, mother)

    result = build_export(db)
    assert result.families_without_marriage == 1
    assert "adds a marriage conclusion" in render_export_report(result, None)


def test_a_living_person_flag_is_reported_as_a_loss(db: sqlite3.Connection) -> None:
    corpus = Corpus(db)
    corpus.person("Lions, Hugo", given="Hugo", surname="Lions", living=TriState.YES)
    result = build_export(db)

    entry = next(entry for entry in result.losses if entry.item == "living/not-living flags")
    assert entry.count == 1
    assert result.living_persons == 1
    assert "GEDCOM has no living flag" in render_export_report(result, None)


def test_an_export_asked_not_to_redact_says_so_in_the_report(db: sqlite3.Connection) -> None:
    """`--include-living` is allowed, and the report has to state that it was used (AD-13)."""
    corpus = Corpus(db)
    corpus.person("Lions, Hugo", given="Hugo", surname="Lions", living=TriState.YES)

    full = build_export(db, redact_living=False)
    report = render_export_report(full, None)
    assert "flagged living are in this file in full" in report
    assert "forbids committing a file like this" in report, "the report names the rule it bends"

    clean = build_export(db)
    assert "in full" not in render_export_report(clean, None)


def test_more_than_ten_redactions_are_counted_not_dumped(db: sqlite3.Connection) -> None:
    """The report stays readable: eleven withheld people is a number, not eleven lines.

    The flag is stored on the row rather than inferred, because an export that redacted on today's
    date would not be the same file next month (SPEC 12).
    """
    corpus = Corpus(db)
    for index in range(11):
        person_id = corpus.person(
            f"Person, {index}", given=str(index), surname=f"Person{index}", living=TriState.YES
        )
        corpus.event(ClaimType.BIRTH, person_id, date="1960")

    result = build_export(db)
    assert len(result.redactions) == 11
    report = render_export_report(result, None)
    assert "... and 1 more" in report, "the eleventh is summarised, not spelled out"
    assert report.count("withheld") == 11


def test_a_marriage_whose_spouse_is_living_is_redacted_and_named(db: sqlite3.Connection) -> None:
    """AD-13 reaches the family record too: a living spouse's wedding date leaves the file."""
    corpus = Corpus(db)
    father = corpus.person("Seoane, Jacinto", given="Jacinto", surname="Seoane")
    mother = corpus.person("Outeiro, Rosa", given="Rosa", surname="Outeiro", living=TriState.YES)
    child = corpus.person("Outeiro, Aurora", given="Aurora", surname="Outeiro")
    corpus.event(ClaimType.MARRIAGE, father, date="1879", place="Pontevedra")
    corpus.parentage(child, father, mother)

    result = build_export(db)
    assert result.redacted_families == 1
    report = render_export_report(result, None)
    assert "1 family record(s) also lost their marriage date" in report
    assert b"AD-13: dates, events, places and quotations" in result.data, (
        "the HEAD says what the file did"
    )


def test_a_person_the_rule_cannot_place_is_written_in_full_and_named_as_such(
    db: sqlite3.Connection,
) -> None:
    """AD-13 redacts a verdict, never a silence.

    `living = unknown` is a state of research (SPEC §4), not a finding that someone is dead: the
    records simply cannot date them. Withholding their dates would make the export a guesser, which
    is the same failure SPEC §6 rule 2 forbids for a model. So the file keeps them, and the report
    names them, so a researcher can see exactly what the rule could not decide.
    """
    corpus = Corpus(db)
    corpus.person("Seoane, Unknown", given="Unknown", surname="Seoane", living=TriState.UNKNOWN)
    medieval = corpus.person(
        "Outeiro, Antecedente",
        given="Antecedente",
        surname="Outeiro",
        living=TriState.UNKNOWN,
    )
    corpus.event(ClaimType.BIRTH, medieval, date="1620")

    result = build_export(db)
    assert result.living_persons == 0
    assert result.undecidable_persons == 2
    assert b"1620" in result.data, "a birth the rule cannot place is not withheld"
    assert "could not place" in render_export_report(result, None)


def test_a_photo_written_from_the_model_reports_the_display_tags_it_cannot_carry(
    db: sqlite3.Connection,
) -> None:
    """An OBJE record rebuilt from rows carries the file, its type and its _UID. The producer's
    display tags never entered the research model, so a rebuilt export cannot reproduce them --
    and SPEC §12 says that must be said out loud, not left for the researcher to discover by
    comparing two files."""
    corpus = Corpus(db)
    corpus.person("Outeiro, Aurora", given="Aurora", surname="Outeiro")
    MediaRepository(db).create(
        MediaObject(
            id=new_id(IdPrefix.MEDIA),
            mime_type="image/jpeg",
            url="https://images.example/photograph-7.jpg",
        ),
        reason="fixture",
    )
    result = build_export(db)
    report = render_export_report(result, None)

    entry = next(
        entry for entry in result.losses if entry.item == "the producer's photo display tags"
    )
    assert entry.count == result.media == 1
    assert "_PHOTO_RIN" in report and "_CUTOUT" in report
    assert "%" not in report


def test_a_parent_role_with_no_position_is_flagged_not_invented(db: sqlite3.Connection) -> None:
    """A GEDCOM family has only HUSB and WIFE. A `parent` role has nowhere honest to go, so it takes
    the first free slot and is counted (SPEC §12: no invented values)."""
    corpus = Corpus(db)
    parent = corpus.person("Seoane, Jacinto", given="Jacinto", surname="Seoane")
    unknown = corpus.person("Unknown Woman", given="", surname="Unknown")
    child = corpus.person("Outeiro, Aurora", given="Aurora", surname="Outeiro")
    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(db).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=child,
            status=ClaimStatus.PROVEN,
        ),
        [corpus.document("the baptism", "baptism entry")],
        attachments=ClaimAttachments(
            roles=(
                ClaimRole(claim_id, child, str(LineageRole.CHILD)),
                ClaimRole(claim_id, parent, str(LineageRole.PARENT)),
                ClaimRole(claim_id, unknown, str(LineageRole.PARENT)),
            )
        ),
        reason="fixture",
    )

    result = build_export(db)
    assert result.unpositioned_parents == 2  # both parents, neither positioned
    assert "state no position" in render_export_report(result, None)


# --------------------------------------------------------- the round trip (SPEC §14 acceptance 6)


def research_model(conn: sqlite3.Connection) -> dict[str, list[tuple[object, ...]]]:
    """The research model keyed by content, so two databases can be compared without ids."""

    def rows(sql: str) -> list[tuple[object, ...]]:
        return sorted(
            (tuple(row) for row in conn.execute(sql)),
            key=lambda row: tuple(repr(value) for value in row),
        )

    return {
        "persons": rows(
            "SELECT normalized_name, given_name, surname, sex FROM person"
            " WHERE tombstoned_at IS NULL"
        ),
        "events": rows(
            "SELECT p.normalized_name, c.claim_type, c.event_date"
            " FROM claim c JOIN person p ON p.id = c.subject_person_id"
            " WHERE c.tombstoned_at IS NULL AND c.status <> 'REJECTED'"
        ),
        "lineage": rows(
            "SELECT p.normalized_name, r.role, q.normalized_name"
            " FROM claim_role r JOIN claim c ON c.id = r.claim_id"
            " JOIN person p ON p.id = c.subject_person_id"
            " JOIN person q ON q.id = r.person_id"
            " WHERE c.claim_type = 'parent_child'"
        ),
        "media": rows("SELECT url, mime_type FROM media_object WHERE tombstoned_at IS NULL"),
    }


def reimport(tmp_path: Path, data: bytes) -> tuple[sqlite3.Connection, int]:
    """Read a written file back into a fresh database; return the connection and its error count."""
    fresh = tmp_path / "reimported.db"
    init_database(fresh)
    second = connect(fresh)
    result = import_gedcom(
        second,
        ImportRequest(data=data, file_name="export.ged", retrieved_at=MOMENT),
    )
    return second, result.errors


def test_the_export_reimports_without_errors_or_broken_links(tmp_path: Path) -> None:
    database = tmp_path / "corpus.db"
    init_database(database)
    conn = connect(database)
    try:
        corpus = Corpus(conn)
        family(corpus)
        MediaRepository(conn).create(
            MediaObject(
                id=new_id(IdPrefix.MEDIA),
                mime_type="image/jpeg",
                url="https://archive.example/scan-41.jpg",
            ),
            reason="fixture",
        )
        result = write_export(conn, tmp_path / "corpus.ged")
        assert foreign_key_check(conn) == ()
        before = research_model(conn)
    finally:
        conn.close()

    second, errors = reimport(tmp_path, result.data)
    try:
        assert errors == 0
        after = research_model(second)
        assert before["persons"] == after["persons"]
        assert before["lineage"] == after["lineage"]
        assert before["media"] == after["media"]
        assert foreign_key_check(second) == ()
        # Every event the file states comes back as a conclusion about the same person.
        assert set(before["events"]) <= set(after["events"])
    finally:
        second.close()


def test_witness_text_survives_the_escape_table_round_trip(tmp_path: Path) -> None:
    """The escape table is shared by writer and tokenizer: a witness quoted with `@` and `/` must
    come back with the same characters, not a line that quietly changed shape."""
    database = tmp_path / "quotes.db"
    init_database(database)
    conn = connect(database)
    try:
        corpus = Corpus(conn)
        ids = family(corpus)
        corpus.event(
            ClaimType.RESIDENCE,
            ids["child"],
            date="1901",
            source=(
                "the parish register",
                "baptism of Aurora @ 12 March 1884 / children of Jacinto and Rosa",
            ),
        )
        result = write_export(conn, tmp_path / "quotes.ged")
        assert b"@ 12 March" not in result.data
        assert b"_R_" not in result.data
    finally:
        conn.close()

    second, errors = reimport(tmp_path, result.data)
    try:
        assert errors == 0
        texts = [
            row[0]
            for row in second.execute(
                "SELECT extracted_text FROM evidence WHERE tombstoned_at IS NULL"
            )
        ]
        assert any(
            "baptism of Aurora @ 12 March 1884 / children of Jacinto and Rosa" in text
            for text in texts
        )
    finally:
        second.close()


def test_the_real_sample_keeps_every_married_surname_it_states(tmp_path: Path) -> None:
    """SPEC §4: a `_MARNM` surname is a first-class name, not display metadata.

    MyHeritage writes it as a level-2 line under `NAME`, which a level-1-only reader misses. This
    runs the actual export: nine individuals state a married surname, and all nine must end up as
    searchable variants on the person whose row carries the paternal one.
    """
    files = sorted(FIXTURE_DIR.glob("*.ged"))
    if not files:
        pytest.skip("the MyHeritage fixture is not present")

    database = tmp_path / "marnm.db"
    init_database(database)
    conn = connect(database)
    try:
        import_gedcom(
            conn,
            ImportRequest(
                data=files[0].read_bytes(),
                file_name=files[0].name,
                retrieved_at=MOMENT,
            ),
        )
        rows = conn.execute(
            "SELECT p.normalized_name, v.variant_name, v.kind FROM name_variant v"
            " JOIN person p ON p.id = v.person_id ORDER BY v.variant_name, p.normalized_name"
        ).fetchall()
    finally:
        conn.close()

    assert len(rows) == 9, "the sample states nine married surnames; none may be dropped"
    assert {row["kind"] for row in rows} == {"married"}
    assert {row["variant_name"] for row in rows} == {
        "Borrego",
        "Giampietro",
        "Lions",
        "Lubieniecka",
        "Lubieniecki",
        "Miron",
        "Piovano",
        "Vernazza",
    }


def test_a_search_for_a_married_surname_finds_the_person(tmp_path: Path) -> None:
    """The index exists so a woman is findable under either surname (SPEC §4, profile req. 2)."""
    files = sorted(FIXTURE_DIR.glob("*.ged"))
    if not files:
        pytest.skip("the MyHeritage fixture is not present")

    database = tmp_path / "marnm_search.db"
    init_database(database)
    conn = connect(database)
    try:
        import_gedcom(
            conn,
            ImportRequest(
                data=files[0].read_bytes(),
                file_name=files[0].name,
                retrieved_at=MOMENT,
            ),
        )
        hits = fts.search_people(conn, "Miron")
        names = [hit.normalized_name for hit in hits]
    finally:
        conn.close()

    assert any("Lubieniecki" in name for name in names), (
        "Susana is indexed under her married surname while her row carries the paternal one"
    )


def test_import_export_reimport_of_a_real_file_keeps_the_people(tmp_path: Path) -> None:
    """SPEC §14 acceptance 6 against the fixture this project already reads."""
    files = sorted(FIXTURE_DIR.glob("*.ged"))
    if not files:
        pytest.skip("the MyHeritage fixture is not present")

    database = tmp_path / "fixture.db"
    init_database(database)
    conn = connect(database)
    try:
        import_gedcom(
            conn,
            ImportRequest(
                data=files[0].read_bytes(),
                file_name=files[0].name,
                retrieved_at=MOMENT,
            ),
        )
        result = write_export(conn, tmp_path / "fixture.ged")
        before = research_model(conn)
    finally:
        conn.close()

    second, errors = reimport(tmp_path, result.data)
    try:
        assert errors == 0
        after = research_model(second)
        assert before["persons"] == after["persons"]
        assert before["media"] == after["media"]
        assert len(after["persons"]) > 10
        assert foreign_key_check(second) == ()
    finally:
        second.close()


def test_reimporting_our_own_export_into_the_same_database_duplicates_nothing(
    tmp_path: Path,
) -> None:
    """The M1 checkpoint round-trip: the file we write can be read back by us without inventing
    a second copy of anybody. Re-import lands on the same rows through the `_UID` keys the export
    registered (SPEC §6 rule 6), so the people, their conclusions and their images are unchanged."""
    files = sorted(FIXTURE_DIR.glob("*.ged"))
    if not files:
        pytest.skip("the MyHeritage fixture is not present")

    database = tmp_path / "round_trip.db"
    init_database(database)
    conn = connect(database)
    try:
        import_gedcom(
            conn,
            ImportRequest(
                data=files[0].read_bytes(),
                file_name=files[0].name,
                retrieved_at=MOMENT,
            ),
        )
        first = write_export(conn, tmp_path / "out_a.ged")
        second = write_export(conn, tmp_path / "out_b.ged")
        assert first.data == second.data, "the same database must write the same file twice"

        before = research_model(conn)
        people_before = conn.execute("SELECT COUNT(*) FROM person").fetchone()[0]
        claims_before = conn.execute("SELECT COUNT(*) FROM claim").fetchone()[0]
        media_before = conn.execute("SELECT COUNT(*) FROM media_object").fetchone()[0]

        again = import_gedcom(
            conn,
            ImportRequest(data=first.data, file_name="out_a.ged", retrieved_at=MOMENT),
        )

        assert again.errors == 0
        assert again.counts["person"].created == 0
        assert again.counts["person"].reused == people_before
        assert conn.execute("SELECT COUNT(*) FROM person").fetchone()[0] == people_before
        assert conn.execute("SELECT COUNT(*) FROM claim").fetchone()[0] == claims_before
        assert conn.execute("SELECT COUNT(*) FROM media_object").fetchone()[0] == media_before
        assert research_model(conn) == before, "the model round-trips; nothing was invented"
        assert foreign_key_check(conn) == ()
    finally:
        conn.close()


def test_identity_keys_are_registered_so_a_reimport_matches_instead_of_duplicating(
    tmp_path: Path,
) -> None:
    """SPEC §6 rule 6: the same record arriving twice lands in one place. `_UID` is what makes that
    possible across an export, and registering it is audited like any other mutation."""
    database = tmp_path / "keys.db"
    init_database(database)
    conn = connect(database)
    try:
        corpus = Corpus(conn)
        family(corpus)
        result = write_export(conn, tmp_path / "keys.ged")
        before = conn.execute("SELECT COUNT(*) FROM person").fetchone()[0]
        tip_before = provenance_log.tip_hash(conn)
        again = import_gedcom(
            conn,
            ImportRequest(data=result.data, file_name="again.ged", retrieved_at=MOMENT),
        )
        after = conn.execute("SELECT COUNT(*) FROM person").fetchone()[0]

        assert before == after
        assert again.counts["person"].created == 0
        assert (
            conn.execute("SELECT COUNT(*) FROM external_ref WHERE tag = '_UID'").fetchone()[0]
            >= before
        )
        assert provenance_log.tip_hash(conn) != tip_before
    finally:
        conn.close()


def test_a_rejected_lineage_claim_keeps_its_roles_out_of_the_file(db: sqlite3.Connection) -> None:
    """A conclusion somebody decided against names parents, and those names must not become a
    family: GEDCOM has no way to say "we checked this and it is wrong"."""
    corpus = Corpus(db)
    ids = family(corpus)
    rival = corpus.person("Lions, Hugo", given="Hugo", surname="Lions")
    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(db).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=ids["child"],
            status=ClaimStatus.REJECTED,
        ),
        [corpus.document("the index card", "a later index")],
        attachments=ClaimAttachments(roles=(ClaimRole(claim_id, rival, str(LineageRole.FATHER)),)),
        reason="fixture",
    )

    result = build_export(db)
    # Hugo is a live person, so he travels as a person record; what must not travel is the
    # parentage the researcher decided against.
    family_text = next(f for f in result.data.decode().split("\n0 @") if f.startswith("F1@ FAM"))
    pointers = {person.uid: person.record for person in result.document.persons}
    assert f"@{pointers[rival]}@" not in family_text
    assert len(result.document.families) == 1
    assert result.lineage_without_a_family == 0


def test_a_marriage_that_names_no_spouse_writes_no_family(db: sqlite3.Connection) -> None:
    """A GEDCOM family needs two people. A conclusion that names only one has nowhere honest to go,
    so it is counted rather than half-written (mapping doc §3)."""
    corpus = Corpus(db)
    loner = corpus.person("Outeiro, Aurelio", given="Aurelio", surname="Outeiro")
    ClaimRepository(db).create(
        Claim(
            id=new_id(IdPrefix.CLAIM),
            claim_type=ClaimType.MARRIAGE,
            subject_person_id=loner,
            status=ClaimStatus.PROVEN,
            event_date="1879",
        ),
        [corpus.document("the register", "Aurelio married in 1879")],
        reason="fixture",
    )

    result = build_export(db)
    assert result.document.families == ()
    assert result.lineage_without_a_family == 1
    assert "name no couple" in render_export_report(result, None)


def test_a_claim_of_a_kind_the_writer_has_no_tag_for_is_reported(db: sqlite3.Connection) -> None:
    """`identity_match` is a real conclusion in this model and has no GEDCOM tag, so it is neither
    written nor silently dropped."""
    corpus = Corpus(db)
    ids = family(corpus)
    ClaimRepository(db).create(
        Claim(
            id=new_id(IdPrefix.CLAIM),
            claim_type=ClaimType.IDENTITY_MATCH,
            subject_person_id=ids["child"],
            status=ClaimStatus.PROVEN,
            value="the I1 in this file and the I9 in that one are the same person",
        ),
        [corpus.document("the hand-written notes", "cross-references in the margin")],
        reason="fixture",
    )

    result = build_export(db)
    entry = next(entry for entry in result.losses if entry.item == "identity-match conclusions")
    assert entry.count == 1
    assert "same person" in entry.reason


def test_a_name_variant_that_is_not_a_married_name_is_reported(db: sqlite3.Connection) -> None:
    """`_MARNM` is the only name variant 5.5.1 carries, so a nickname stays home."""
    corpus = Corpus(db)
    ids = family(corpus)
    db.execute(
        "INSERT INTO name_variant (id, person_id, variant_name, kind, created_at)"
        " VALUES (?, ?, ?, 'nickname', ?)",
        (new_id(IdPrefix.NAME_VARIANT), ids["child"], "Aurorita", MOMENT.isoformat()),
    )

    result = build_export(db)
    assert "Aurorita" not in result.data.decode()
    entry = next(
        entry
        for entry in result.losses
        if entry.item == "name variants that are not a married surname"
    )
    assert entry.count == 1


def test_an_export_that_cannot_write_leaves_no_half_registered_keys(tmp_path: Path) -> None:
    """A mutation that fails leaves nothing behind (SPEC §12). Destination unwritable means the
    identity keys registered before the write must roll back with it."""
    database = tmp_path / "fail.db"
    init_database(database)
    conn = connect(database)
    try:
        corpus = Corpus(conn)
        family(corpus)
        blocked = tmp_path / "out.ged"
        blocked.mkdir()  # a directory where a file should be

        with pytest.raises(OSError):
            write_export(conn, blocked)

        assert conn.execute("SELECT COUNT(*) FROM external_ref").fetchone()[0] == 0
    finally:
        conn.close()


def test_an_empty_database_exports_cleanly_and_reports_nothing_lost(tmp_path: Path) -> None:
    """An empty database is not an error, and the report invents no losses it does not have."""
    database = tmp_path / "empty.db"
    init_database(database)
    conn = connect(database)
    try:
        result = write_export(conn, tmp_path / "empty.ged")
        report = render_export_report(result, None)
        assert result.persons == 0
        assert "not in the file, and why:" not in report
        text = (tmp_path / "empty.ged").read_text(encoding="utf-8")
        assert text.startswith("0 HEAD")
        assert "0 TRLR" in text
    finally:
        conn.close()


def test_a_dry_run_writes_no_file_and_registers_no_keys(tmp_path: Path) -> None:
    database = tmp_path / "dry.db"
    init_database(database)
    conn = connect(database)
    try:
        corpus = Corpus(conn)
        family(corpus)
        result = write_export(conn, tmp_path / "should_not_exist.ged", dry_run=True)

        assert not (tmp_path / "should_not_exist.ged").exists()
        assert conn.execute("SELECT COUNT(*) FROM external_ref").fetchone()[0] == 0
        assert result.persons == 3
    finally:
        conn.close()


def test_a_lineage_conclusion_about_a_retired_person_is_left_out_and_named(
    db: sqlite3.Connection,
) -> None:
    """SPEC §6 rule 4: a retired person supports nothing, and a pointer at a record the file does
    not contain is a broken link. The conclusion still stands here, so the report says so."""
    corpus = Corpus(db)
    family(corpus)
    retired_subject = corpus.person("Seoane, Manuel", given="Manuel", surname="Seoane")
    corpus.event(ClaimType.BIRTH, retired_subject, date="1890")
    corpus.retire("person", retired_subject)

    result = build_export(db)
    assert retired_subject not in {person.uid for person in result.document.persons}
    entry = next(
        entry for entry in result.losses if entry.item == "conclusions about a retired person"
    )
    assert entry.count == 1
    assert "broken link" in entry.reason
    assert "1890" not in result.data.decode()


def test_a_lineage_conclusion_with_no_second_person_is_counted_not_invented(
    db: sqlite3.Connection,
) -> None:
    """A GEDCOM family needs two people. A parentage claim naming only the child has nowhere honest
    to go, so it is counted as a lineage with no family rather than written as a lone `HUSB`."""
    corpus = Corpus(db)
    child = corpus.person("Outeiro, Aurora", given="Aurora", surname="Outeiro")
    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(db).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=child,
            status=ClaimStatus.PROVEN,
        ),
        [corpus.document("the baptism", "baptism entry")],
        reason="fixture",
    )

    result = build_export(db)
    assert result.document.families == ()
    assert result.lineage_without_a_family == 1
    assert "will not invent the second one" in render_export_report(result, None)


def test_a_third_parent_is_left_out_of_the_family_and_reported(db: sqlite3.Connection) -> None:
    """GEDCOM families hold two spouses. A claim naming three parents loses one, and the export says
    so rather than choosing silently (mapping doc §6)."""
    corpus = Corpus(db)
    father = corpus.person("Seoane, Jacinto", given="Jacinto", surname="Seoane")
    mother = corpus.person("Outeiro, Rosa", given="Rosa", surname="Outeiro")
    child = corpus.person("Outeiro, Aurora", given="Aurora", surname="Outeiro")
    stepfather = corpus.person("Lions, Hugo", given="Hugo", surname="Lions")
    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(db).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=child,
            status=ClaimStatus.PROVEN,
        ),
        [corpus.document("the baptism", "baptism entry")],
        attachments=ClaimAttachments(
            roles=(
                ClaimRole(claim_id, child, str(LineageRole.CHILD)),
                ClaimRole(claim_id, father, str(LineageRole.FATHER)),
                ClaimRole(claim_id, mother, str(LineageRole.MOTHER)),
                ClaimRole(claim_id, stepfather, str(LineageRole.PARENT)),
            )
        ),
        reason="fixture",
    )

    result = build_export(db)
    assert result.parents_left_out == 1
    assert "beyond the two a GEDCOM family" in render_export_report(result, None)
    pointers = {person.uid: person.record for person in result.document.persons}
    family_text = next(f for f in result.data.decode().split("\n0 @") if f.startswith("F1@ FAM"))
    assert f"@{pointers[stepfather]}@" not in family_text
    spouses = [
        line
        for line in family_text.splitlines()
        if line.startswith("1 HUSB") or line.startswith("1 WIFE")
    ]
    assert len(spouses) == 2
    assert f"@{pointers[child]}@" in family_text  # the child is still a `CHIL`, not a spouse


def test_a_lineage_claim_about_a_retired_person_writes_no_family(db: sqlite3.Connection) -> None:
    """The child is retired, so the pointers the family would name do not exist in the file. The
    conclusion is counted as a lineage with no family rather than written as a dangling pointer."""
    corpus = Corpus(db)
    father = corpus.person("Seoane, Jacinto", given="Jacinto", surname="Seoane")
    mother = corpus.person("Outeiro, Rosa", given="Rosa", surname="Outeiro")
    child = corpus.person("Outeiro, Aurora", given="Aurora", surname="Outeiro")
    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(db).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=child,
            status=ClaimStatus.PROVEN,
        ),
        [corpus.document("the baptism", "baptism entry")],
        attachments=ClaimAttachments(
            roles=(
                ClaimRole(claim_id, child, str(LineageRole.CHILD)),
                ClaimRole(claim_id, father, str(LineageRole.FATHER)),
                ClaimRole(claim_id, mother, str(LineageRole.MOTHER)),
            )
        ),
        reason="fixture",
    )
    corpus.retire("person", child)

    result = build_export(db)
    assert result.lineage_without_a_family == 1
    assert result.document.families == ()
    assert result.parents_left_out == 0


def test_a_failed_write_inside_a_caller_transaction_leaves_the_caller_to_undo_it(
    tmp_path: Path,
) -> None:
    """The exporter does not end a transaction it did not open, so a failure mid-export leaves the
    keys in the caller's hands: roll back and they are gone, the file was never written."""
    database = tmp_path / "nested-fail.db"
    init_database(database)
    conn = connect(database)
    try:
        corpus = Corpus(conn)
        family(corpus)
        conn.execute("BEGIN")
        blocked = tmp_path / "out.ged"
        blocked.mkdir()
        with pytest.raises(OSError):
            write_export(conn, blocked)
        conn.execute("ROLLBACK")
        assert conn.execute("SELECT COUNT(*) FROM external_ref").fetchone()[0] == 0
    finally:
        conn.close()


def test_write_export_joins_a_transaction_it_does_not_own(tmp_path: Path) -> None:
    """A caller that opens a transaction owns it. If the exporter committed on its own, the
    caller's rollback could not undo the identity keys the export registered (SPEC §12)."""
    database = tmp_path / "nested.db"
    init_database(database)
    conn = connect(database)
    try:
        corpus = Corpus(conn)
        family(corpus)
        conn.execute("BEGIN")
        result = write_export(conn, tmp_path / "nested.ged")
        assert conn.execute("SELECT COUNT(*) FROM external_ref WHERE tag = '_UID'").fetchone()[0]
        conn.execute("ROLLBACK")
        assert (
            conn.execute("SELECT COUNT(*) FROM external_ref WHERE tag = '_UID'").fetchone()[0] == 0
        )
        assert result.identity_keys == 6  # three people, two sources, one media
    finally:
        conn.close()
