"""Full-text search over the SQLite index (Task 0.9).

Search is where a research tool earns trust or loses it quietly, so these tests aim at the two ways
an index lies:

**It answers in a language the researcher did not speak.** FTS5's `MATCH` operand is itself a query
language. Typing `Seoane OR`, `-foo`, `(unbalanced` or one stray quote must give results or nothing:
never an SQLite syntax error surfaced in a search box, and never `content:person` meaning something
the researcher did not ask for.

**It goes stale.** The index is a copy of facts held elsewhere. Renaming a person has to move the
index, retiring a record must not delete it (so "show me what I retired" stays answerable), and a
database that already holds records when migration 0003 runs must become searchable immediately --
otherwise everything imported before this migration is invisible forever.

Accent folding is checked in both directions because this is a Galician corpus: the researcher types
`Nunez`, the record says `Núñez`, and neither should be privileged.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.domain.entities import Evidence, Person, Source
from genealogy_pro.domain.enums import (
    EvidenceType,
    ProviderKind,
    SourceTier,
    TriState,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage import fts
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import default_migrations, init_database, migrate
from genealogy_pro.storage.repositories import (
    EvidenceRepository,
    PersonRepository,
    SourceRepository,
)

MOMENT = datetime(2026, 10, 24, 9, 30, tzinfo=UTC)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "search.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


class Seeder:
    """Records through the repositories, so triggers fire exactly as they do in production."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        provider_id = new_id(IdPrefix.PROVIDER)
        conn.execute(
            "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
            (provider_id, "MyHeritage", str(ProviderKind.TREES), MOMENT.isoformat()),
        )
        self.provider_id = provider_id

    def person(
        self, normalized_name: str, *, given: str | None = None, surname: str | None = None
    ) -> str:
        person_id = new_id(IdPrefix.PERSON)
        PersonRepository(self.conn).create(
            Person(
                id=person_id,
                normalized_name=normalized_name,
                given_name=given,
                surname=surname,
                living=TriState.UNKNOWN,
            ),
            reason="fixture",
        )
        return person_id

    def source(self, title: str, citation: str) -> str:
        source_id = new_id(IdPrefix.SOURCE)
        SourceRepository(self.conn).create(
            Source(
                id=source_id,
                provider_id=self.provider_id,
                title=title,
                citation=citation,
                retrieved_at=MOMENT,
                tier=SourceTier.PRIMARY,
            ),
            reason="fixture",
        )
        return source_id

    def evidence(self, source_id: str, text: str) -> str:
        evidence_id = new_id(IdPrefix.EVIDENCE)
        EvidenceRepository(self.conn).create(
            Evidence(
                id=evidence_id,
                source_id=source_id,
                evidence_type=EvidenceType.BIRTH_DATE,
                extracted_text=text,
                created_at=MOMENT,
            ),
            reason="fixture",
        )
        return evidence_id


@pytest.fixture
def seeder(db: sqlite3.Connection) -> Seeder:
    return Seeder(db)


def marked(text: str) -> str:
    """Snippet with the invisible hit markers shown, so a failing assert is readable."""
    return text.replace(fts.MATCH_OPEN, "[").replace(fts.MATCH_CLOSE, "]")


# ------------------------------------------------------------------ existing rows are searchable


def test_migration_makes_records_that_predate_it_searchable(tmp_path: Path) -> None:
    """The claim in 0003's `rebuild` statements, tested rather than asserted.

    A database at version 2 with rows in it is exactly the state every existing file will be in when
    this migration ships. Without the backfill those people would stay invisible to search forever,
    and nothing would ever report an error.
    """
    path = tmp_path / "upgrade.db"
    before_fts = tuple(m for m in default_migrations() if m.version < 3)
    init_database(path, migrations=before_fts)

    conn = connect(path)
    elder = new_id(IdPrefix.PERSON)
    conn.execute(
        "INSERT INTO person (id, normalized_name, living, created_at)"
        " VALUES (?, 'Seoane Otero, Encarnacion', 'unknown', ?)",
        (elder, MOMENT.isoformat()),
    )

    report = migrate(conn, default_migrations())

    # Derived rather than spelled out: what this test claims is that nothing *before* the FTS
    # migration replayed onto a database that already had it. Naming [3] would say that only until
    # the next migration exists, and then fail for a reason unrelated to search.
    pending_after_version_two = [m.version for m in default_migrations() if m.version >= 3]
    assert [item.version for item in report.applied] == pending_after_version_two
    hits = fts.search_people(conn, "encarnacion")
    assert [hit.person_id for hit in hits] == [elder]
    conn.close()


# ------------------------------------------------------------------ what a researcher types


@pytest.mark.parametrize(
    "query", ["Seoane", "seoane", "SEOANE", "Nunez", "NUÑEZ", "Núñez Seoane", "seoan"]
)
def test_a_person_is_found_whatever_the_capitalisation_or_accent(
    seeder: Seeder, db: sqlite3.Connection, query: str
) -> None:
    person_id = seeder.person("Núñez Seoane, Aurora", given="Aurora", surname="Núñez")

    hits = fts.search_people(db, query)

    assert [hit.person_id for hit in hits] == [person_id]


def test_a_stem_finds_the_name_it_starts(seeder: Seeder, db: sqlite3.Connection) -> None:
    person_id = seeder.person("Fandiño Vila, Xose")

    assert [h.person_id for h in fts.search_people(db, "fandin")] == [person_id]


def test_a_query_that_matches_nothing_returns_nothing(
    seeder: Seeder, db: sqlite3.Connection
) -> None:
    seeder.person("Outeiro Seoane, Aurora")

    assert fts.search_people(db, "ferrol") == ()


def test_a_blank_query_returns_no_rather_than_everyone(
    seeder: Seeder, db: sqlite3.Connection
) -> None:
    """Answering an empty box with the whole tree is indistinguishable from a real result set."""
    seeder.person("Outeiro Seoane, Aurora")

    assert fts.search_people(db, "") == ()
    assert fts.search_people(db, "   \t ") == ()
    assert fts.search_all(db, "").total == 0


def test_every_term_must_match_unless_the_researcher_asks_for_any(
    seeder: Seeder, db: sqlite3.Connection
) -> None:
    aurora = seeder.person("Outeiro Seoane, Aurora")
    belen = seeder.person("Otero Vilar, Belén")

    both = fts.search_people(db, "outeiro seoane")
    either = fts.search_people(db, "outeiro vilar", match_all=False)

    assert [hit.person_id for hit in both] == [aurora]
    assert {hit.person_id for hit in either} == {belen, aurora}


# ------------------------------------------------------------------ input is data, never syntax


HOSTILE = [
    "Seoane OR",
    "AND Seoane",
    "-foo",
    "(unbalanced",
    "unbalanced)",
    '"trailing',
    '"',
    '""',
    "a AND",
    ":",
    "^",
    "*",
    "content:person",
    "NEAR(a b)",
    "fuzzy~2",
    'x"y"z',
    "NOT Seoane",
    '"quoted" -excluded',
]


@pytest.mark.parametrize("query", HOSTILE)
def test_operator_syntax_is_matched_as_text_not_executed(
    seeder: Seeder, db: sqlite3.Connection, query: str
) -> None:
    """None of these may raise, and none of them finds this fixture. Quoting turns every one into an
    ordinary phrase search: `content:person` and `NEAR(a b)` are the dangerous ones because they are
    valid FTS5 and would silently mean something other than what was typed, and both become text.

    `Seoane OR` finds nothing for a reason worth stating -- it asks for rows matching "seoan*" AND
    "or*", and no token in this fixture starts with those two letters. An operator left dangling is
    matched as a word, which is what the researcher typed.
    """
    seeder.person("Outeiro Seoane, Aurora")

    assert fts.search_people(db, query) == ()


def test_a_name_with_punctuation_is_found_anyway(seeder: Seeder, db: sqlite3.Connection) -> None:
    """`unicode61` splits on the apostrophe, so this name indexes as o | brien | lopez | uxia.

    Three consequences of that one fact, each checked rather than assumed: the part after the
    apostrophe finds the record; gluing both halves together does not, since no such token exists;
    pasting the name as written still works, because the builder quotes the whole term and SQLite
    re-tokenises it the way it tokenised the row.
    """
    person_id = seeder.person("O'Brien López, Uxía")

    assert [h.person_id for h in fts.search_people(db, "brien")] == [person_id]
    assert [h.person_id for h in fts.search_people(db, "uxia")] == [person_id]
    assert [h.person_id for h in fts.search_people(db, "O'Brien")] == [person_id]
    assert fts.search_people(db, "obrien") == ()


# ------------------------------------------------------------------ liveness and staleness


def test_retired_people_are_hidden_until_asked_for(seeder: Seeder, db: sqlite3.Connection) -> None:
    """Retiring is an UPDATE, so the row stays indexed and only the query-time join hides it.

    Both people share a surname token deliberately. Searching something only one of them has would
    pass for the wrong reason: an empty result looks identical whether liveness filtered it or the
    index never held the row. The same query must return one person, then both on request.
    """
    keep = seeder.person("Outeiro Seoane, Aurora")
    retired = seeder.person("Outeiro Vilar, Belén")

    db.execute("UPDATE person SET tombstoned_at = ? WHERE id = ?", (MOMENT.isoformat(), retired))

    assert {h.person_id for h in fts.search_people(db, "outeiro")} == {keep}

    with_retired = fts.search_people(db, "outeiro", include_retired=True)
    assert {hit.person_id for hit in with_retired} == {keep, retired}
    flags = {hit.person_id: hit.retired for hit in with_retired}
    assert (flags[keep], flags[retired]) == (False, True)


def test_renaming_a_person_moves_the_index_with_the_row(
    seeder: Seeder, db: sqlite3.Connection
) -> None:
    """The failure mode of every derived index: the row changed and the copy did not."""
    person_id = seeder.person("Outeiro Seoane, Aurora")

    db.execute(
        "UPDATE person SET normalized_name = 'Castro Fandiño, Aurora' WHERE id = ?", (person_id,)
    )

    assert fts.search_people(db, "outeiro") == ()
    assert [h.person_id for h in fts.search_people(db, "castro")] == [person_id]


def test_deleting_a_row_takes_it_out_of_the_index(seeder: Seeder, db: sqlite3.Connection) -> None:
    person_id = seeder.person("Outeiro Seoane, Aurora")

    # Hard delete bypasses the tombstone rule on purpose: this tests the AFTER DELETE trigger.
    db.execute("DELETE FROM person WHERE id = ?", (person_id,))

    assert fts.search_people(db, "outeiro") == ()


# ------------------------------------------------------------------ sources and evidence


def test_a_source_is_found_by_its_title_or_its_shelfmark(
    seeder: Seeder, db: sqlite3.Connection
) -> None:
    source_id = seeder.source(
        title="Bautismos 1878-1882",
        citation="AHCA, Parroquial de San Bartolomeu de Rosais, libro 12, f.47v",
    )

    assert [h.source_id for h in fts.search_sources(db, "bautismos")] == [source_id]
    assert [h.source_id for h in fts.search_sources(db, "f.47v")] == [source_id]


def test_evidence_is_found_by_the_words_in_the_quotation(
    seeder: Seeder, db: sqlite3.Connection
) -> None:
    source_id = seeder.source(title="Bautismos", citation="AHCA libro 12")
    evidence_id = seeder.evidence(source_id, "Aurora, filla de Ramón Outeiro e de Rosa Fandiño")

    hits = fts.search_evidence(db, "filla")

    assert [hit.evidence_id for hit in hits] == [evidence_id]
    assert marked(hits[0].snippets[0].text) == "Aurora, [filla] de Ramón Outeiro e de Rosa Fandiño"


# ------------------------------------------------------------------ snippets and ranking


def test_snippets_mark_only_the_field_that_matched(seeder: Seeder, db: sqlite3.Connection) -> None:
    person_id = seeder.person("Núñez Seoane, Aurora", given="Aurora", surname="Núñez")

    (hit,) = fts.search_people(db, "aurora")

    assert hit.person_id == person_id
    assert {snippet.field for snippet in hit.snippets} == {"normalized_name", "given_name"}
    by_field = {snippet.field: marked(snippet.text) for snippet in hit.snippets}
    assert by_field["normalized_name"] == "Núñez Seoane, [Aurora]"
    assert by_field["given_name"] == "[Aurora]"


def test_the_better_match_comes_first(seeder: Seeder, db: sqlite3.Connection) -> None:
    exact = seeder.person("Seoane Otero, Aurora", given="Aurora", surname="Seoane")
    partial = seeder.person("Otero Vilar, Belén")

    hits = fts.search_people(db, "seoane otero", match_all=False)

    assert [hit.person_id for hit in hits] == [exact, partial]


def test_equal_ranks_come_back_in_the_same_order_every_time(
    seeder: Seeder, db: sqlite3.Connection
) -> None:
    """Rank alone leaves ties, and an arbitrary tie order makes a result set unreproducible.

    Both rows carry identical indexed text, so their bm25 scores cannot differ: the tie comes from
    the data rather than luck, which makes the id tie-break observable instead of accidental.
    """
    first = seeder.person("Seoane, Aurora")
    second = seeder.person("Seoane, Aurora")

    runs = [fts.search_people(db, "seoane") for _ in range(5)]

    orders = [[hit.person_id for hit in run] for run in runs]
    assert all(order == orders[0] for order in orders)
    assert orders[0] == sorted([first, second])


def test_limit_caps_the_list_without_losing_ranking(seeder: Seeder, db: sqlite3.Connection) -> None:
    for index in range(6):
        seeder.person(f"Seoane, Persoa {index}")

    assert len(fts.search_people(db, "seoane", limit=2)) == 2


# ------------------------------------------------------------------ the global search box


def test_search_all_returns_each_kind_separately_and_totals(
    seeder: Seeder, db: sqlite3.Connection
) -> None:
    person_id = seeder.person("Outeiro Seoane, Aurora")
    source_id = seeder.source(title="Bautismos Outeiro", citation="AHCA libro 12")
    evidence_id = seeder.evidence(source_id, "Outeiro, fillo de Xoan")

    results = fts.search_all(db, "outeiro")

    assert [hit.person_id for hit in results.people] == [person_id]
    assert [hit.source_id for hit in results.sources] == [source_id]
    assert [hit.evidence_id for hit in results.evidence] == [evidence_id]
    assert results.total == 3


# ------------------------------------------------------------------ index health


def test_a_missing_trigger_makes_rows_unsearchable_and_rebuild_repairs_it(
    seeder: Seeder, db: sqlite3.Connection
) -> None:
    """What a broken index looks like, and the only honest way back.

    Triggers cannot be switched off in SQLite, so dropping one stands for how an index really goes
    stale: someone edits the schema by hand, or an index is built after rows already exist -- what
    migration 0003 repairs with `rebuild`, as the first test above shows. Recovery works from the
    records alone, because they are the source of truth.
    """
    db.execute("DROP TRIGGER person_fts_after_insert")
    person_id = seeder.person("Outeiro Seoane, Aurora")

    assert fts.search_people(db, "outeiro") == ()

    assert fts.rebuild_search_index(db) == (
        "person_fts",
        "name_variant_fts",
        "source_fts",
        "evidence_fts",
    )

    (hit,) = fts.search_people(db, "outeiro")
    assert hit.person_id == person_id
    assert hit.normalized_name == "Outeiro Seoane, Aurora"


def test_row_counts_cannot_tell_a_stale_index_from_a_healthy_one(
    seeder: Seeder, db: sqlite3.Connection
) -> None:
    """Why this module offers no "is the index current?" function, recorded as evidence.

    An external-content FTS5 table answers `COUNT(*)` from the content table, so a row missing from
    the index still counts as present. SQLite's own `'integrity-check'` passes on such an index too
    (both measured on 3.49). A health check built on either would say "fine" about exactly the
    breakage it exists to catch -- trust the index has not earned, which is worse than no check.

    If anyone later adds a currency check, this test is the behaviour it has to explain past.
    """
    db.execute("DROP TRIGGER person_fts_after_insert")
    seeder.person("Outeiro Seoane, Aurora")

    content_rows = db.execute("SELECT COUNT(*) FROM person").fetchone()[0]
    counted_index_rows = db.execute("SELECT COUNT(*) FROM person_fts").fetchone()[0]
    assert (content_rows, counted_index_rows) == (1, 1)

    # SQLite's own check is as blind: it raises on a corrupt b-tree, never on a row never indexed.
    db.execute("INSERT INTO person_fts(person_fts) VALUES ('integrity-check')")

    assert fts.search_people(db, "outeiro") == ()

    # The counts described `person`, not what the index can find. Rebuilding changes the answer.
    fts.rebuild_search_index(db)
    assert len(fts.search_people(db, "outeiro")) == 1


# ------------------------------------------------------------------ married and alternate names
# SPEC §4 requires a name recorded as `_MARNM` to stay searchable in both forms. The person's own
# row carries the paternal surname, so without this index a search for the married one returns
# nothing -- and a Galician woman is indexed under each in different records.


def add_variant(
    conn: sqlite3.Connection,
    person_id: str,
    variant_name: str,
    *,
    kind: str | None = "married",
    tombstoned_at: str | None = None,
) -> str:
    variant_id = new_id(IdPrefix.NAME_VARIANT)
    conn.execute(
        "INSERT INTO name_variant (id, person_id, variant_name, kind, created_at, tombstoned_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (variant_id, person_id, variant_name, kind, MOMENT.isoformat(), tombstoned_at),
    )
    conn.commit()
    return variant_id


def test_a_married_name_finds_the_person_whose_row_holds_the_paternal_one(
    seeder: Seeder, db: sqlite3.Connection
) -> None:
    person_id = seeder.person("Pérez Seoane, María", given="María", surname="Pérez Seoane")
    add_variant(db, person_id, "López")

    assert fts.search_people(db, "lopez") == ()  # the person row does not say it
    (hit,) = fts.search_name_variants(db, "lopez")
    assert hit.person_id == person_id
    assert hit.variant_name == "López"
    assert hit.kind == "married"
    assert hit.retired is False
    assert [snippet.field for snippet in hit.snippets] == ["variant_name"]
    assert fts.MATCH_OPEN in hit.snippets[0].text


def test_both_name_forms_are_reachable_from_one_query(
    seeder: Seeder, db: sqlite3.Connection
) -> None:
    person_id = seeder.person("Pérez Seoane, María", surname="Pérez Seoane")
    add_variant(db, person_id, "López")

    results = fts.search_all(db, "perez")
    assert [hit.person_id for hit in results.people] == [person_id]
    results = fts.search_all(db, "lopez")
    assert [hit.person_id for hit in results.name_variants] == [person_id]
    assert results.total == 1


def test_a_retired_person_is_not_found_through_a_name_that_stayed_live(
    seeder: Seeder, db: sqlite3.Connection
) -> None:
    """Liveness is the record's, not the index row's: the variant was never retired."""
    person_id = seeder.person("Pérez Seoane, María")
    add_variant(db, person_id, "López")
    PersonRepository(db).tombstone(person_id, reason="merged into another person")

    assert fts.search_name_variants(db, "lopez") == ()
    (retired,) = fts.search_name_variants(db, "lopez", include_retired=True)
    assert retired.retired is True


def test_a_retired_variant_is_not_found(seeder: Seeder, db: sqlite3.Connection) -> None:
    person_id = seeder.person("Pérez Seoane, María")
    add_variant(db, person_id, "López", tombstoned_at=MOMENT.isoformat())

    assert fts.search_name_variants(db, "lopez") == ()
    assert len(fts.search_name_variants(db, "lopez", include_retired=True)) == 1


@pytest.mark.parametrize("query", HOSTILE)
def test_operator_syntax_is_data_on_the_name_variant_index(
    seeder: Seeder, db: sqlite3.Connection, query: str
) -> None:
    """The same payloads as the person index: a second search surface is a second place to leak."""
    person_id = seeder.person("Pérez Seoane, María")
    add_variant(db, person_id, "López")

    assert fts.search_name_variants(db, query) == ()
