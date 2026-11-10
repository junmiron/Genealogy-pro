"""Setting a pack changes how a database reads (SPEC §7; Task 1.8 wiring).

The pack loader validated region files and the vocabularies were built to be extended by them, but
nothing chose a pack at runtime, so a new geography still meant editing `normalization/dates.py`.
These tests run the whole chain — `gpro pack set`, then `gpro gedcom import`, then the person page —
and show that a month spelling only the pack declares is understood after the pack is bound, and
refused before it is.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

from genealogy_pro.app.cli import EXIT_FAILURE, EXIT_OK, main
from genealogy_pro.app.person_page import load_person_page
from genealogy_pro.capture.evidence import EvidenceOptions, add_evidence
from genealogy_pro.domain.enums import ClaimType, ScoreComponent
from genealogy_pro.gedcom.importer import ImportRequest, import_gedcom
from genealogy_pro.gedcom.repair import FindingCode
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.pack_binding import set_active_pack

#: A record whose birth date is written in a spelling the shipped vocabulary does not know.
#: `yanvar` is Uzbek for January: a real month word from a region this project does not ship,
#: which is exactly the case a pack is supposed to cover.
GEDCOM = (
    b"0 HEAD\r\n"
    b"1 SOUR Testpack\r\n"
    b"1 CHAR UTF-8\r\n"
    b"0 @I1@ INDI\r\n"
    b"1 NAME Test/Person/G\r\n"
    b"1 BIRT\r\n"
    b"2 DATE 12 yanvar 1884\r\n"
    b"0 TRLR\r\n"
)

PACK: dict[str, object] = {
    "id": "uz",
    "languages": ["uz"],
    "record_types": [{"id": "civil_birth", "tier": 1, "expected_fields": ["name", "date"]}],
    "naming": {"surname_order": ["family"]},
    "months": {1: ("yanvar", "yan")},
    "place_levels": {"keywords": {"mahalla": "hamlet"}, "abbreviations": {}},
    "name_variant_rules": ["b_v_swap"],
}


@pytest.fixture
def packs_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A pack the project does not ship, reachable through the packs-directory override."""
    root = tmp_path / "packs"
    (root / "uz").mkdir(parents=True)
    (root / "uz" / "pack.yaml").write_text(yaml.safe_dump(PACK), encoding="utf-8")
    monkeypatch.setenv("GPRO_PACKS_DIR", str(root))
    return root


@pytest.fixture
def database(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = tmp_path / "wiring.db"
    init_database(path)
    connection = connect(path)
    try:
        yield connection
    finally:
        connection.close()


def _birth_year(connection: sqlite3.Connection) -> int | None:
    """The year the import indexed on the person it created, straight from the row."""
    return connection.execute(
        "SELECT birth_year FROM person WHERE tombstoned_at IS NULL"
    ).fetchone()["birth_year"]


def test_without_a_pack_the_pack_only_date_is_kept_and_flagged(
    database: sqlite3.Connection, packs_root: Path
) -> None:
    result = import_gedcom(database, ImportRequest(data=GEDCOM, file_name="wiring.ged"))
    database.commit()

    assert not result.aborted
    codes = {finding.code for finding in result.findings}
    assert FindingCode.UNPARSED_DATE in codes, (
        "an unreadable date must be reported, not silently dropped (SPEC §12 repair report)"
    )
    assert _birth_year(database) is None


def test_binding_the_pack_makes_the_same_file_import_readable(
    database: sqlite3.Connection, packs_root: Path
) -> None:
    set_active_pack(database, "uz", root=packs_root)

    result = import_gedcom(database, ImportRequest(data=GEDCOM, file_name="wiring.ged"))
    database.commit()

    assert not result.aborted
    assert _birth_year(database) == 1884, (
        "the pack's month spelling reached the import: the claim is indexed to its year"
    )
    assert FindingCode.UNPARSED_DATE not in {finding.code for finding in result.findings}


def test_the_person_page_timeline_uses_the_bound_pack(
    database: sqlite3.Connection, packs_root: Path
) -> None:
    set_active_pack(database, "uz", root=packs_root)
    import_gedcom(database, ImportRequest(data=GEDCOM, file_name="wiring.ged"))
    database.commit()

    person_id = database.execute("SELECT id FROM person WHERE tombstoned_at IS NULL").fetchone()[
        "id"
    ]

    page = load_person_page(database, person_id)
    dated = [entry for entry in page.timeline.entries if not entry.undatable]
    assert len(dated) == 1, "the timeline anchors the date only the pack's vocabulary can read"
    assert dated[0].anchor_year == 1884


def test_the_cli_reports_the_pack_it_set_and_refuses_one_it_cannot_find(
    tmp_path: Path, packs_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "cli.db"
    init_database(path)

    assert main(["pack", "list", "--db", str(path), "--packs-dir", str(packs_root)]) == EXIT_OK
    listing = capsys.readouterr().out
    assert "uz" in listing and "no pack set" in listing

    assert main(["pack", "set", "uz", "--db", str(path), "--packs-dir", str(packs_root)]) == EXIT_OK
    assert "pack uz set" in capsys.readouterr().out

    assert main(["pack", "show", "uz", "--packs-dir", str(packs_root)]) == EXIT_OK
    shown = capsys.readouterr().out
    assert "months: 1: yanvar" in shown

    assert (
        main(["pack", "set", "nonexistent", "--db", str(path), "--packs-dir", str(packs_root)])
        == EXIT_FAILURE
    )
    refused = capsys.readouterr().err
    assert "nonexistent" in refused and "available: uz" in refused

    connection = connect(path)
    try:
        stored = connection.execute("SELECT value FROM meta WHERE key = 'active_pack'").fetchone()
    finally:
        connection.close()
    assert stored["value"] == "uz"


def test_a_shipped_pack_changes_reading_without_touching_policy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The pack the project actually ships is usable through the shipped CLI (SPEC §7)."""
    path = tmp_path / "galicia.db"
    init_database(path)

    assert main(["pack", "set", "es-ES.galicia", "--db", str(path)]) == EXIT_OK
    output = capsys.readouterr().out
    assert "note:" in output, (
        "the output says what a pack does and does not change, so a reader cannot mistake a "
        "vocabulary binding for a policy override (SPEC §12)"
    )

    galician = (
        b"0 HEAD\r\n1 SOUR Parroquia\r\n1 CHAR UTF-8\r\n"
        b"0 @I1@ INDI\r\n1 NAME Outeiro/Jacinto/G\r\n1 BIRT\r\n2 DATE 12 xaneiro 1884\r\n"
        b"0 TRLR\r\n"
    )
    conn = connect(path)
    try:
        result = import_gedcom(conn, ImportRequest(data=galician, file_name="parroquia.ged"))
        conn.commit()
        year = conn.execute("SELECT birth_year FROM person WHERE tombstoned_at IS NULL").fetchone()[
            "birth_year"
        ]
    finally:
        conn.close()

    assert not result.aborted
    assert year == 1884, "'xaneiro' is Galician January, declared by the shipped Galicia pack"

    assert main(["pack", "clear", "--db", str(path)]) == EXIT_OK
    capsys.readouterr()
    conn = connect(path)
    try:
        cleared = conn.execute("SELECT value FROM meta WHERE key = 'active_pack'").fetchone()
    finally:
        conn.close()
    assert cleared is None, "clearing a pack returns the database to the shipped defaults"


def test_a_pack_that_would_change_scoring_is_not_applied_silently(
    tmp_path: Path, packs_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A malformed pack is named and refused, not quietly half-loaded (SPEC §12)."""
    (packs_root / "bad").mkdir()
    (packs_root / "bad" / "pack.yaml").write_text(
        yaml.safe_dump({"id": "bad", "record_types": [{"id": "x", "tier": 9}]}),
        encoding="utf-8",
    )
    path = tmp_path / "bad.db"
    init_database(path)

    assert main(["pack", "set", "bad", "--db", str(path), "--packs-dir", str(packs_root)]) == (
        EXIT_FAILURE
    )
    error = capsys.readouterr().err
    assert "tier" in error, "the refusal names the field that made the pack invalid"
    conn = connect(path)
    try:
        assert conn.execute("SELECT value FROM meta WHERE key = 'active_pack'").fetchone() is None
    finally:
        conn.close()


def test_the_bound_pack_is_what_makes_the_score_read_the_date(
    database: sqlite3.Connection, packs_root: Path
) -> None:
    """A pack reaches scoring, not just display (SPEC §5, §7).

    Same hand-entered fact, same document, same policy: only the vocabulary differs. Without the
    pack the event date is unreadable and proximity is scored as unknown; with it, the document is
    one year from the event and scores as contemporary.
    """
    import_gedcom(database, ImportRequest(data=GEDCOM, file_name="wiring.ged"))
    database.commit()
    person_id = database.execute("SELECT id FROM person WHERE tombstoned_at IS NULL").fetchone()[
        "id"
    ]

    def proximity(title: str) -> float:
        captured = add_evidence(
            database,
            EvidenceOptions(
                person_id=person_id,
                claim_type=ClaimType.BIRTH,
                extracted_text="born 12 yanvar 1884",
                citation=f"Registry sheet {title}, entry 4",
                title=title,
                date="12 yanvar 1884",
                created_or_published="1885",
            ),
        )
        database.commit()
        return database.execute(
            "SELECT value FROM claim_score_component WHERE claim_id = ? AND component = ?",
            (captured.claim_id, ScoreComponent.EVENT_PROXIMITY.value),
        ).fetchone()["value"]

    before = proximity("without a pack")
    set_active_pack(database, "uz", root=packs_root)
    after = proximity("with the pack")

    assert before == 0.40, "unreadable event date scores proximity as unknown, never as zero"
    assert after == 1.00, "the pack's month spelling is what made the distance computable"


def test_pack_commands_refuse_a_database_that_is_not_there(
    tmp_path: Path, packs_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`pack set`/`pack clear` name the missing file instead of creating one (SPEC §8)."""
    missing = tmp_path / "never-created.db"
    assert main(["pack", "set", "uz", "--db", str(missing), "--packs-dir", str(packs_root)]) == (
        EXIT_FAILURE
    )
    assert "no database" in capsys.readouterr().err
    assert not missing.exists(), "a pack binding never creates a database as a side effect"

    assert main(["pack", "clear", "--db", str(missing)]) == EXIT_FAILURE
    assert "no database" in capsys.readouterr().err


def test_pack_list_with_no_database_named_reports_the_packs_only(
    tmp_path: Path, packs_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`--db ""` means "I am not looking at a database right now".

    A pack is bound to one database (SPEC §7), so a listing without one can only say what is on
    disk. It must not invent a binding, and it must not fail: the researcher is asking a different
    question.
    """
    assert main(["pack", "list", "--db", "", "--packs-dir", str(packs_root)]) == EXIT_OK

    out = capsys.readouterr().out
    assert "uz" in out
    assert "this database" not in out, "no database was named, so no binding can be reported"


def test_pack_list_names_the_pack_a_database_is_bound_to(
    tmp_path: Path, packs_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """After `pack set`, the listing says which pack this database uses (SPEC §7)."""
    path = tmp_path / "bound.db"
    init_database(path)
    assert main(["pack", "set", "uz", "--db", str(path), "--packs-dir", str(packs_root)]) == EXIT_OK

    assert main(["pack", "list", "--db", str(path), "--packs-dir", str(packs_root)]) == EXIT_OK
    out = capsys.readouterr().out
    assert "this database: uz" in out


def test_pack_list_names_a_pack_it_cannot_load_instead_of_skipping_it_silently(
    tmp_path: Path, packs_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A pack on disk that fails validation is reported, not vanished (SPEC §12)."""
    (packs_root / "broken").mkdir()
    (packs_root / "broken" / "pack.yaml").write_text(
        yaml.safe_dump({"id": "broken", "record_types": [{"id": "x", "tier": 9}]}),
        encoding="utf-8",
    )

    path = tmp_path / "list.db"
    init_database(path)
    assert main(["pack", "list", "--db", str(path), "--packs-dir", str(packs_root)]) == EXIT_OK
    captured = capsys.readouterr()
    out, err = captured.out, captured.err
    assert "broken: invalid pack" in err, "the invalid pack is named with its reason"
    assert "uz" in out, "the valid packs still get listed"

    assert main(["pack", "list", "--packs-dir", str(tmp_path / "nothing-here")]) == EXIT_FAILURE
    assert "no packs found" in capsys.readouterr().err


def test_pack_show_prints_every_declaration_the_loader_validated(
    packs_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The whole pack is shown, including the fields with no consumer yet (SPEC §7)."""
    (packs_root / "pl-PL" / "poland").mkdir(parents=True)
    (packs_root / "pl-PL" / "poland" / "pack.yaml").write_text(
        yaml.safe_dump(
            {
                "id": "pl-PL.poland",
                "languages": ["xx"],
                "record_types": [
                    {"id": "civil_birth", "tier": 1, "from_year": 1871, "to_year": 1900}
                ],
                "naming": {"surname_order": ["family"]},
                "months": {1: ["yanvar"]},
                "place_levels": {
                    "keywords": {"mahalla": "hamlet"},
                    "abbreviations": {"mh": "hamlet"},
                },
                "name_variant_rules": ["b_v_swap"],
                "hypocorisms": [["anna", "anyusha"]],
                "corridors": ["pl-PL.poland -> pl-PL.kuyavia"],
            }
        ),
        encoding="utf-8",
    )
    assert main(["pack", "show", "pl-PL.poland", "--packs-dir", str(packs_root)]) == EXIT_OK
    shown = capsys.readouterr().out
    for fragment in (
        "1871 to 1900",
        "place keywords: mahalla=hamlet",
        "place abbreviations: mh=hamlet",
        "name variant rules: b_v_swap",
        "hypocorisms: anna/anyusha",
        "emigration corridors: pl-PL.poland -> pl-PL.kuyavia",
    ):
        assert fragment in shown, f"pack show must report {fragment!r}"

    assert main(["pack", "show", "missing-pack", "--packs-dir", str(packs_root)]) == EXIT_FAILURE
    assert "no pack" in capsys.readouterr().err


def test_pack_list_reports_a_database_it_cannot_open(
    tmp_path: Path, packs_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The packs on disk are listed, then the binding lookup fails with the same message every
    other command uses — a typo in `--db` is not allowed to look like "no pack is set"."""
    assert (
        main(["pack", "list", "--db", str(tmp_path / "absent.db"), "--packs-dir", str(packs_root)])
        == EXIT_FAILURE
    )

    captured = capsys.readouterr()
    assert "packs available" in captured.out
    assert "no database" in captured.err


def test_pack_list_says_when_a_database_has_no_pack_bound(
    tmp_path: Path, packs_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A fresh database runs on shipped defaults, and the listing has to say so out loud rather
    than leave the researcher guessing which vocabulary a date was read with."""
    path = tmp_path / "unbound.db"
    init_database(path)

    assert main(["pack", "list", "--db", str(path), "--packs-dir", str(packs_root)]) == EXIT_OK

    out = capsys.readouterr().out
    assert "no pack set" in out
    assert "shipped defaults apply" in out


def test_pack_show_prints_only_what_a_pack_actually_declares(
    packs_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A pack with no months, no place keywords and no name rules gets no empty sections. Printing
    `months: ` for a pack that states none would read as a vocabulary the engine does have."""
    (packs_root / "xx-XX" / "bare").mkdir(parents=True)
    (packs_root / "xx-XX" / "bare" / "pack.yaml").write_text(
        yaml.safe_dump(
            {
                "id": "xx-XX.bare",
                "languages": ["xx"],
                "record_types": [{"id": "note", "tier": 3}],
            }
        ),
        encoding="utf-8",
    )

    assert main(["pack", "show", "xx-XX.bare", "--packs-dir", str(packs_root)]) == EXIT_OK

    out = capsys.readouterr().out
    for section in ("months:", "place keywords:", "name variant rules:", "hypocorisms:"):
        assert section not in out, f"a pack that states nothing claimed {section}"
    assert "note: tier 3" in out
    assert "scoring policy is unchanged" in out
