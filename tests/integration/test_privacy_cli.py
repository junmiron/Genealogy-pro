"""`gpro privacy` end to end (Task 2.1, SPEC §4, SPEC §14 acceptance 3, AD-13).

The claims worth testing are the ones a family historian would be burned by: the tool says who
is living and shows the record that says so; deriving a verdict never overwrites a person's own
answer; the same database and the same reference year produce the same answer twice; and the data
subject's export contains every row the database holds about one named person, including
the rows the model retired.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import pytest

from genealogy_pro.app import erasure, export_view
from genealogy_pro.app.cli import EXIT_FAILURE, EXIT_OK, main
from genealogy_pro.domain.entities import Claim, Evidence, Person, Source
from genealogy_pro.domain.enums import (
    ActorKind,
    ClaimStatus,
    ClaimType,
    EvidenceType,
    ProvenanceAction,
    ProviderKind,
    SourceTier,
    TriState,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.privacy.living import LIVING_WINDOW_YEARS
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    EvidenceRepository,
    PersonRepository,
    SourceRepository,
)

MOMENT: Final[datetime] = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = tmp_path / "privacy.db"
    init_database(path)
    connection = connect(path)
    connection.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
        (new_id(IdPrefix.PROVIDER), "ARCHIP", str(ProviderKind.RECORDS), MOMENT.isoformat()),
    )
    try:
        yield connection
    finally:
        connection.close()


# -------------------------------------------------------------- erasure (GDPR Article 17)


def add_variant(conn: sqlite3.Connection, person_id: str, name: str) -> str:
    """A name variant row, the kind a re-import or a marriage record writes."""
    variant_id = new_id(IdPrefix.NAME_VARIANT)
    conn.execute(
        "INSERT INTO name_variant (id, person_id, variant_name, kind, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (variant_id, person_id, name, "married", MOMENT.isoformat()),
    )
    return variant_id


def add_media(conn: sqlite3.Connection, person_id: str) -> str:
    """A photograph attached to the person, so the erasure has to reach it too."""
    media_id = new_id(IdPrefix.MEDIA)
    link_id = new_id(IdPrefix.MEDIA_LINK)
    conn.execute(
        "INSERT INTO media_object (id, path, mime_type, sha256, created_at) VALUES (?, ?, ?, ?, ?)",
        (media_id, f"photos/{media_id}.jpg", "image/jpeg", "0" * 64, MOMENT.isoformat()),
    )
    conn.execute(
        "INSERT INTO media_link (id, media_id, person_id, role, created_at) VALUES (?, ?, ?, ?, ?)",
        (link_id, media_id, person_id, "portrait", MOMENT.isoformat()),
    )
    return link_id


def add_contradiction(conn: sqlite3.Connection, person_id: str) -> str:
    contradiction_id = new_id(IdPrefix.CONTRADICTION)
    conn.execute(
        "INSERT INTO contradiction (id, subject_kind, subject_id, field_name, explanation,"
        " created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (
            contradiction_id,
            "person",
            person_id,
            "birth_year",
            "two records give different years",
            MOMENT.isoformat(),
        ),
    )
    return contradiction_id


def add_proposal(conn: sqlite3.Connection, person_id: str, source_id: str) -> str:
    proposal_id = new_id(IdPrefix.PROPOSAL)
    conn.execute(
        "INSERT INTO proposed_evidence (id, source_id, claim_type, subject_person_id,"
        " extracted_text, status, model_id, prompt_hash, created_at)"
        " VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?)",
        (
            proposal_id,
            source_id,
            str(ClaimType.BIRTH),
            person_id,
            "the register says born 1884",
            "stub-vision-1",
            "0" * 64,
            MOMENT.isoformat(),
        ),
    )
    return proposal_id


def live_rows(conn: sqlite3.Connection) -> dict[str, int]:
    """How many rows of each kind every live view can still read."""
    return {
        name: int(
            conn.execute(f"SELECT count(*) FROM {name} WHERE tombstoned_at IS NULL").fetchone()[0]
        )
        for name in (
            "person",
            "claim",
            "media_link",
            "name_variant",
            "contradiction",
            "proposed_evidence",
        )
    }


def test_erase_retires_the_person_and_every_conclusion_about_them(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    person = add_person(db, "Living, Ana", birth_year=1968)
    claim = add_claim(db, person, ClaimType.BIRTH, date="1968", place="Ferrol")
    _ = add_claim(db, person, ClaimType.RESIDENCE, date="1991", place="Vigo")
    source = db.execute("SELECT id FROM source LIMIT 1").fetchone()[0]
    add_variant(db, person, "Ana Pérez")
    add_media(db, person)
    add_contradiction(db, person)
    add_proposal(db, person, source)

    assert (
        main(["privacy", "erase", person, "--reason", "subject request", "--db", path_of(db)])
        == EXIT_OK
    )

    output = capsys.readouterr().out
    assert "7 row(s) retired" in output, "the report must count what it retired"
    remaining = live_rows(db)
    assert remaining["person"] == 0, "the person must leave every live view"
    assert remaining["claim"] == 0, "SPEC 6 rule 4: no live conclusion may outlive its subject"
    assert remaining["media_link"] == 0, "the photograph must not stay attached"
    assert remaining["name_variant"] == 0
    assert remaining["contradiction"] == 0
    assert remaining["proposed_evidence"] == 0, "an unreviewed machine output is not left pending"
    del claim


def test_a_dry_run_reports_the_scope_and_writes_nothing(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    person = add_person(db, "Living, Ana", birth_year=1968)
    add_claim(db, person, ClaimType.BIRTH, date="1968")
    before = live_rows(db)

    assert main(["privacy", "erase", person, "--dry-run", "--db", path_of(db)]) == EXIT_OK
    assert "would retire 2 row(s)" in capsys.readouterr().out
    assert live_rows(db) == before, "a dry run is a dry run: the database is untouched"


def test_the_erase_is_written_in_the_audit_trail(db: sqlite3.Connection) -> None:
    person = add_person(db, "Living, Ana", birth_year=1968)
    claim = add_claim(db, person, ClaimType.BIRTH, date="1968")

    assert (
        main(["privacy", "erase", person, "--reason", "subject request", "--db", path_of(db)])
        == EXIT_OK
    )

    entries = db.execute(
        "SELECT entity_id, actor_kind, reason FROM provenance_log WHERE action = ?",
        (str(ProvenanceAction.TOMBSTONED),),
    ).fetchall()
    assert {row["entity_id"] for row in entries} == {person, claim}
    assert all(row["reason"] == "subject request" for row in entries)
    assert all(row["actor_kind"] == str(ActorKind.USER) for row in entries), (
        "the researcher made the request, so the audit trail says a person asked"
    )
    del claim


def test_a_failure_halfway_through_an_erasure_writes_nothing(
    db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SPEC 12: an erasure either happens or does not, never half of it."""
    person = add_person(db, "Living, Ana", birth_year=1968)
    add_claim(db, person, ClaimType.BIRTH, date="1968")
    add_variant(db, person, "Ana Pérez")
    add_media(db, person)
    add_contradiction(db, person)
    before = live_rows(db)

    original = erasure._retire
    calls = {"n": 0}

    def fail_on_the_second_row(
        conn: sqlite3.Connection,
        table: str,
        entity_id: str,
        audit: erasure._Audit,
        *,
        before: object | None = None,
    ) -> None:
        calls["n"] += 1
        if calls["n"] == 2:
            raise sqlite3.Error("simulated write failure")
        original(conn, table, entity_id, audit, before=before)

    monkeypatch.setattr(erasure, "_retire", fail_on_the_second_row)

    with pytest.raises(sqlite3.Error):
        erasure.erase_person(db, person, reason="subject request")

    assert live_rows(db) == before, "a rolled-back erasure must leave the database as it was"
    assert (
        db.execute(
            "SELECT count(*) FROM provenance_log WHERE action = ?",
            (str(ProvenanceAction.TOMBSTONED),),
        ).fetchone()[0]
        == 0
    ), "the audit trail is part of the transaction, not written before it"


def test_erasing_a_person_twice_says_so(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    person = add_person(db, "Living, Ana", birth_year=1968)
    assert main(["privacy", "erase", person, "--db", path_of(db)]) == EXIT_OK
    capsys.readouterr()
    assert main(["privacy", "erase", person, "--db", path_of(db)]) == EXIT_FAILURE
    assert "no live person" in capsys.readouterr().err


def test_an_erased_person_is_gone_from_the_tree_and_the_export(db: sqlite3.Connection) -> None:
    person = add_person(db, "Living, Ana", birth_year=1968)
    spouse = add_person(db, "Spouse, Paco", birth_year=1900, death_year=1970)
    add_claim(db, person, ClaimType.MARRIAGE, date="1991", place="Vigo")
    conn = db
    conn.execute(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?, ?, ?)",
        (conn.execute("SELECT id FROM claim ORDER BY id").fetchone()[0], spouse, "spouse"),
    )

    assert main(["privacy", "erase", person, "--db", path_of(db)]) == EXIT_OK

    document, _couples, _orphans = export_view.build_document(export_view.read_corpus(conn))
    assert all(record.uid != person for record in document.persons), (
        "a retired person cannot appear in an export"
    )


def path_of(conn: sqlite3.Connection) -> str:
    """The file the fixture opened, so the CLI can be invoked against the same database."""
    return str(conn.execute("PRAGMA database_list").fetchone()[2])


def add_person(
    conn: sqlite3.Connection,
    name: str,
    *,
    living: TriState = TriState.UNKNOWN,
    birth_year: int | None = None,
    death_year: int | None = None,
) -> str:
    """A person row in the shape the importer writes, so the rule reads real columns."""
    given, surname = (part.strip() for part in name.split(",", 1))
    person_id = new_id(IdPrefix.PERSON)
    PersonRepository(conn).create(
        Person(
            id=person_id,
            normalized_name=name,
            given_name=given,
            surname=surname,
            sex="F",
            living=living,
            birth_year=birth_year,
            death_year=death_year,
        ),
        reason="fixture",
    )
    return person_id


def add_claim(
    conn: sqlite3.Connection,
    person_id: str,
    kind: ClaimType,
    *,
    date: str | None = None,
    place: str | None = None,
) -> str:
    """A conclusion with one supporting extract, the smallest chain the privacy rule can read."""
    claim_id = new_id(IdPrefix.CLAIM)
    source_id = new_id(IdPrefix.SOURCE)
    evidence_id = new_id(IdPrefix.EVIDENCE)
    SourceRepository(conn).create(
        Source(
            id=source_id,
            provider_id=conn.execute("SELECT id FROM provider LIMIT 1").fetchone()[0],
            title=f"{kind} register",
            citation=f"{kind} register",
            retrieved_at=MOMENT,
            tier=SourceTier.PRIMARY,
        ),
        reason="fixture",
    )
    EvidenceRepository(conn).create(
        Evidence(
            id=evidence_id,
            source_id=source_id,
            evidence_type=EvidenceType.BIRTH_DATE,
            extracted_text="the register says so",
            created_at=MOMENT,
            confidence=4,
        ),
        reason="fixture",
    )
    place_id = None
    if place:
        place_id = new_id(IdPrefix.PLACE)
        conn.execute(
            "INSERT INTO place (id, label, label_folded, authority_id, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (place_id, place, place.lower(), None, MOMENT.isoformat()),
        )
    ClaimRepository(conn).create(
        Claim(
            id=claim_id,
            claim_type=kind,
            subject_person_id=person_id,
            status=ClaimStatus.PROVEN,
            event_date=date,
            place_id=place_id,
        ),
        [evidence_id],
        reason="fixture",
    )
    return claim_id


def flags(conn: sqlite3.Connection) -> dict[str, str]:
    return {
        row["normalized_name"]: row["living"]
        for row in conn.execute(
            "SELECT normalized_name, living FROM person ORDER BY normalized_name"
        )
    }


def derived_writes(conn: sqlite3.Connection) -> int:
    """How many living flags the machine wrote, and under whose name it wrote them."""
    return int(
        conn.execute(
            "SELECT count(*) FROM provenance_log"
            " WHERE actor_kind = ? AND reason LIKE 'living status derived%'",
            (str(ActorKind.SYSTEM),),
        ).fetchone()[0]
    )


# -------------------------------------------------------------- reading the verdicts


def test_living_reports_a_verdict_and_the_record_behind_it(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    juana = add_person(db, "Muñoz, Juana", birth_year=1931)
    aunt = add_person(db, "Valverde, Rosa")
    add_claim(db, aunt, ClaimType.DEATH, date="3 JAN 1901")
    db.commit()

    assert main(["privacy", "living", "--db", path_of(db), "--year", "2026"]) == EXIT_OK
    output = capsys.readouterr().out
    assert "reference year 2026" in output
    assert "yes" in output and "born 1931 (95 years), no death record" in output
    assert "no" in output and "a death record exists (3 JAN 1901)" in output
    assert "0 undecidable" in output
    assert "%" not in output
    assert juana in output


def test_undecidable_people_are_listed_as_undecidable(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    add_person(db, "Unknown, Person")
    db.commit()

    assert main(["privacy", "living", "--db", path_of(db), "--year", "2026"]) == EXIT_OK
    output = capsys.readouterr().out
    assert "1 undecidable" in output
    assert "no birth year, no death record" in output


def test_a_dated_record_inside_the_window_decides_someone_with_no_birth_year(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    person_id = add_person(db, "Blanco, Nieves")
    add_claim(db, person_id, ClaimType.RESIDENCE, date="1981")
    db.commit()

    main(["privacy", "living", "--db", path_of(db), "--year", "2026"])
    output = capsys.readouterr().out
    assert "yes" in output and "residence is dated 1981 -- evidence of recent life" in output


def test_a_person_flagged_by_a_relative_is_reported_as_overridden(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    add_person(db, "Rivas, Paco", living=TriState.NO, birth_year=1970)
    db.commit()
    main(["privacy", "living", "--db", path_of(db), "--year", "2026"])
    assert "the record says no" in capsys.readouterr().out


def test_retired_people_are_out_unless_the_caller_asks_for_them(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    path = path_of(db)
    juana = add_person(db, "Muñoz, Juana", birth_year=1931)
    add_person(db, "Santos, Isabel", birth_year=1801)
    db.commit()
    PersonRepository(db).tombstone(juana, reason="duplicate record")
    db.commit()

    assert main(["privacy", "living", "--db", path, "--year", "2026"]) == EXIT_OK
    assert "1 person(s), reference year 2026" in capsys.readouterr().out
    assert (
        main(["privacy", "living", "--db", path, "--year", "2026", "--include-retired"]) == EXIT_OK
    )
    assert "2 person(s), reference year 2026" in capsys.readouterr().out


def test_the_verdict_is_a_function_of_the_year_it_was_asked_about(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    """Same database, same rule, two reference years: the difference is the year, not the clock."""
    path = path_of(db)
    add_person(db, "Muñoz, Juana", birth_year=1931)
    db.commit()

    def verdict(year: int) -> str:
        capsys.readouterr()
        main(["privacy", "living", "--db", path, "--year", str(year)])
        return capsys.readouterr().out

    assert verdict(2026) == verdict(2026)
    assert "yes" in verdict(2026)
    assert "no" in verdict(2026 + LIVING_WINDOW_YEARS + 1)


def test_living_can_be_read_as_json_without_deciding_anything(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    add_person(db, "Muñoz, Juana", birth_year=1931)
    db.commit()
    main(["privacy", "living", "--db", path_of(db), "--year", "2026", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["reference_year"] == 2026
    assert payload["counts"]["living"] == 1
    assert payload["counts"]["undecidable"] == 0
    assert payload["counts"]["decided_by_the_rule"] == 1
    first = payload["people"][0]
    assert first["effective"] == "yes"
    assert first["redacted_on_export"] is True
    assert first["stored"] == "unknown"
    assert flags(db)["Muñoz, Juana"] == "unknown"


def test_a_missing_database_is_named_and_not_traced(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["privacy", "living", "--db", str(tmp_path / "no-such.db")]) == EXIT_FAILURE
    assert "no database" in capsys.readouterr().err
    assert "Traceback" not in capsys.readouterr().err


# -------------------------------------------------------------- deriving, and what it may not do


def test_derive_writes_the_verdict_for_people_nobody_decided_about(db: sqlite3.Connection) -> None:
    path = path_of(db)
    add_person(db, "Muñoz, Juana", birth_year=1931)
    add_person(db, "Santos, Isabel", birth_year=1801)
    add_person(db, "Valverde, Rosa")
    db.commit()

    assert main(["privacy", "derive", "--db", path, "--year", "2026"]) == EXIT_OK
    assert flags(db)["Muñoz, Juana"] == "yes"
    assert flags(db)["Santos, Isabel"] == "no"
    assert flags(db)["Valverde, Rosa"] == "unknown"
    assert derived_writes(db) == 2


def test_derive_never_overwrites_a_person_who_said_so(db: sqlite3.Connection) -> None:
    path = path_of(db)
    add_person(db, "Rivas, Paco", living=TriState.NO, birth_year=1970)
    db.commit()

    assert main(["privacy", "derive", "--db", path, "--year", "2026"]) == EXIT_OK
    assert flags(db)["Rivas, Paco"] == "no"
    assert derived_writes(db) == 0


def test_derive_is_idempotent(db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]) -> None:
    path = path_of(db)
    add_person(db, "Muñoz, Juana", birth_year=1931)
    db.commit()

    assert main(["privacy", "derive", "--db", path, "--year", "2026"]) == EXIT_OK
    capsys.readouterr()
    assert main(["privacy", "derive", "--db", path, "--year", "2026"]) == EXIT_OK
    assert derived_writes(db) == 1
    assert "derived 0" in capsys.readouterr().out


def test_a_dry_run_proves_the_change_without_making_it(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    path = path_of(db)
    add_person(db, "Muñoz, Juana", birth_year=1931)
    db.commit()

    assert main(["privacy", "derive", "--db", path, "--year", "2026", "--dry-run"]) == EXIT_OK
    assert flags(db)["Muñoz, Juana"] == "unknown"
    assert derived_writes(db) == 0
    assert "would write 1 living flag" in capsys.readouterr().out


# -------------------------------------------------------------- the data subject's export


def test_a_researcher_can_decide_and_the_record_keeps_saying_so(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    """SPEC 4: the flag is overridable by the user, and the override is what an export obeys."""
    # Born 1930 with no death record: the rule alone would call her living. A researcher who
    # has the certificate says otherwise, and the rule has to stay out of the way.
    ana = add_person(db, "Fernández, Aurora", birth_year=1930)
    add_claim(db, ana, ClaimType.BIRTH, date="1930")
    db.commit()

    assert (
        main(
            [
                "privacy",
                "decide",
                ana,
                "--no",
                "--note",
                "death certificate in the family box",
                "--db",
                str(path_of(db)),
            ]
        )
        == EXIT_OK
    )
    out = capsys.readouterr().out
    assert "is now recorded as not living" in out

    stored = db.execute("SELECT living FROM person WHERE id = ?", (ana,)).fetchone()[0]
    assert stored == "no", "the decision is a row, not a runtime opinion"

    audit = db.execute(
        "SELECT reason, actor_kind FROM provenance_log WHERE entity_id = ? ORDER BY id",
        (ana,),
    ).fetchall()
    assert audit[-1][0] == "death certificate in the family box", (
        "the audit trail carries the researcher's reason"
    )
    assert audit[-1][1] == "user", "a human decision is logged as a human's, not the system's"

    # A decision survives a derive run: the rule cannot speak over a person (SPEC 6 rule 1).
    main(["privacy", "derive", "--year", "2026", "--db", str(path_of(db))])
    assert db.execute("SELECT living FROM person WHERE id = ?", (ana,)).fetchone()[0] == "no", (
        "the rule's inference did not speak over the researcher"
    )


def test_deciding_a_person_makes_the_export_write_them_in_full(
    db: sqlite3.Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The verdict changes the file, not only the terminal report."""
    ana = add_person(db, "Outeiro, Ana", living=TriState.NO)
    add_claim(db, ana, ClaimType.BIRTH, date="1884", place="Vigo")
    db.commit()
    export = str(tmp_path / "out.ged")

    assert main(["gedcom", "export", export, "--db", str(path_of(db))]) == EXIT_OK
    recorded_dead = Path(export).read_text(encoding="utf-8")
    assert "1884" in recorded_dead and "Vigo" in recorded_dead, (
        "a person the record says is not living is written in full"
    )
    assert "Details withheld" not in recorded_dead

    assert main(["privacy", "decide", ana, "--yes", "--db", str(path_of(db))]) == EXIT_OK
    assert main(["gedcom", "export", export, "--db", str(path_of(db))]) == EXIT_OK
    written_living = Path(export).read_text(encoding="utf-8")
    assert "Details withheld" in written_living
    assert "1884" not in written_living and "Vigo" not in written_living, (
        "the date and the place leave the file, not just the screen"
    )
    capsys.readouterr()


def test_decide_refuses_a_person_who_is_not_there(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    """A verdict about a row that does not exist is a typo, and a typo is named."""
    assert main(["privacy", "decide", "no-such-person", "--yes", "--db", str(path_of(db))]) == (
        EXIT_FAILURE
    )
    assert "no live person no-such-person" in capsys.readouterr().err


def test_decide_refuses_to_choose_neither(db: sqlite3.Connection) -> None:
    """`--yes` and `--no` are mutually exclusive: a verdict is one of two things."""
    with pytest.raises(SystemExit):
        main(["privacy", "decide", "PER-00000001"])


def test_the_export_contains_every_row_about_one_person(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    path = path_of(db)
    juana = add_person(db, "Muñoz, Juana", birth_year=1931)
    add_claim(db, juana, ClaimType.BIRTH, date="12 MAY 1931", place="A Coruña")
    add_claim(db, juana, ClaimType.MARRIAGE, date="1955")
    add_person(db, "Someone, Else")
    db.commit()

    assert main(["privacy", "export", juana, "--db", path, "--format", "json"]) == EXIT_OK
    text = capsys.readouterr().out
    payload = json.loads(text)
    assert payload["request"] == "person data export (GDPR Art. 15 / 20)"
    assert payload["person_id"] == juana
    assert len(payload["sections"]["claims"]) == 2
    assert len(payload["sections"]["person"]) == 1
    assert len(payload["sections"]["evidence"]) == 2
    assert len(payload["sections"]["sources"]) == 2
    assert payload["record_count"] >= 6
    assert "Someone, Else" not in text


def test_retired_rows_are_in_the_export(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    """Right of access means the whole file, not the part the model currently likes."""
    path = path_of(db)
    juana = add_person(db, "Muñoz, Juana", birth_year=1931)
    claim_id = add_claim(db, juana, ClaimType.BIRTH, date="12 MAY 1931")
    db.execute("UPDATE claim SET tombstoned_at = ? WHERE id = ?", (MOMENT.isoformat(), claim_id))
    db.commit()

    assert main(["privacy", "export", juana, "--db", path, "--format", "csv"]) == EXIT_OK
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    claim_rows = [row for row in rows if row["section"] == "claims"]
    assert claim_rows, "the retired conclusion is missing from the subject's own export"
    assert any(row["field"] == "id" and row["value"] == claim_id for row in claim_rows)
    assert any(row["field"] == "tombstoned_at" and row["value"] for row in claim_rows)


def test_the_export_is_byte_for_byte_the_same_twice(db: sqlite3.Connection, tmp_path: Path) -> None:
    path = path_of(db)
    juana = add_person(db, "Muñoz, Juana", birth_year=1931)
    add_claim(db, juana, ClaimType.BIRTH, date="12 MAY 1931", place="Cambados")
    db.commit()

    first, second = tmp_path / "dossier-1.json", tmp_path / "dossier-2.json"
    main(["privacy", "export", juana, "--db", path, "--out", str(first)])
    main(["privacy", "export", juana, "--db", path, "--out", str(second)])
    assert first.read_bytes() == second.read_bytes()


def test_an_unknown_or_malformed_person_id_is_refused(
    db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    path = path_of(db)
    add_person(db, "Muñoz, Juana")
    db.commit()

    bad = "PER-00000000-0000-7000-8000-000000000009"
    assert main(["privacy", "export", bad, "--db", path]) == EXIT_FAILURE
    assert "no person" in capsys.readouterr().err
    assert main(["privacy", "export", "juana", "--db", path]) == EXIT_FAILURE
    assert "not a person id" in capsys.readouterr().err


def test_the_export_file_is_written_and_reported(
    db: sqlite3.Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = path_of(db)
    juana = add_person(db, "Muñoz, Juana", birth_year=1931)
    db.commit()
    destination = tmp_path / "nested" / "juana.json"

    assert main(["privacy", "export", juana, "--db", path, "--out", str(destination)]) == EXIT_OK
    payload = json.loads(destination.read_text(encoding="utf-8"))
    assert payload["person_id"] == juana
    assert str(destination) in capsys.readouterr().out


def test_a_directory_as_the_output_path_fails_loudly(
    db: sqlite3.Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = path_of(db)
    juana = add_person(db, "Muñoz, Juana")
    db.commit()
    assert main(["privacy", "export", juana, "--db", path, "--out", str(tmp_path)]) == EXIT_FAILURE
    assert "cannot write" in capsys.readouterr().err


def test_an_erasure_inside_someone_els_transaction_leaves_the_commit_to_them(
    db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The transaction the caller opened is the caller's to close (SPEC 12).

    `erase_person` is also used by code that already holds a transaction. Joining that transaction
    rather than starting a new one is the only way the whole operation can be atomic; rolling back
    inside it would undo work the caller has not yet seen.
    """
    person = add_person(db, "Living, Ana", birth_year=1968)
    add_claim(db, person, ClaimType.BIRTH, date="1968")
    add_variant(db, person, "Ana P\u00e9rez")
    add_contradiction(db, person)
    db.execute("BEGIN IMMEDIATE")
    assert db.in_transaction, "the caller owns the transaction here"

    original = erasure._retire
    calls = {"n": 0}

    def fail_on_the_second_row(
        conn: sqlite3.Connection,
        table: str,
        entity_id: str,
        audit: erasure._Audit,
        *,
        before: object | None = None,
    ) -> None:
        calls["n"] += 1
        if calls["n"] == 2:
            raise sqlite3.Error("simulated write failure")
        original(conn, table, entity_id, audit, before=before)

    monkeypatch.setattr(erasure, "_retire", fail_on_the_second_row)
    with pytest.raises(sqlite3.Error):
        erasure.erase_person(db, person, reason="subject request")

    assert db.in_transaction, "the erasure did not close a transaction it did not open"
    db.rollback()
    assert live_rows(db)["person"] == 1, "nothing was written"


def test_an_erasure_the_caller_commits_is_not_committed_by_the_tool(db: sqlite3.Connection) -> None:
    """Two hands cannot commit one transaction (SPEC 12).

    When the erasure joins a transaction that is already open, committing it here would close the
    caller's work-in-progress as a side effect of a call that only asked for one person to be
    retired.
    """
    person = add_person(db, "Living, Ana", birth_year=1968)
    add_claim(db, person, ClaimType.BIRTH, date="1968")
    db.execute("BEGIN IMMEDIATE")
    report = erasure.erase_person(db, person, reason="subject request")
    assert report.total == 2
    assert (
        db.execute(
            "SELECT count(*) FROM provenance_log WHERE action = ?",
            (str(ProvenanceAction.TOMBSTONED),),
        ).fetchone()[0]
        == 2
    )
    db.commit()
    assert live_rows(db)["person"] == 0
