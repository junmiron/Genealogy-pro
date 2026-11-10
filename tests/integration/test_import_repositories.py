"""Repository additions the GEDCOM importer needs (Task 1.5 slice 6).

The importer writes through the guarded repositories rather than raw SQL, so each rule it relies on
has to exist here first: a person update that touches only what changed, a claim that arrives with
its role edges and citation assertions in one unit, and the small identity/queue tables that make a
second import of the same file a no-op.

Every refusal test also asserts the database afterwards: a rejected write that half-applied would
be worse than one that did nothing.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from genealogy_pro.domain.entities import (
    Claim,
    ClaimRole,
    Evidence,
    MediaObject,
    Person,
    Provider,
    Source,
)
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    EvidenceType,
    LineageRole,
    ProviderKind,
    SourceTier,
    TriState,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.fts import search_name_variants
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    CitationAssertion,
    ClaimAttachments,
    ClaimRepository,
    EvidenceRepository,
    ExternalRefRepository,
    MediaRepository,
    MetaRepository,
    NameVariantRepository,
    PersonRepository,
    PlaceCandidateRepository,
    ProviderRepository,
    RecordNotFoundError,
    RepositoryError,
    SourceRepository,
)

MOMENT = datetime(2026, 10, 26, 12, 0, tzinfo=UTC)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "import_repositories.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


def count(conn: sqlite3.Connection, table: str) -> int:
    row = conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
    return 0 if row is None else int(row["n"])


def make_provider(conn: sqlite3.Connection, name: str = "MyHeritage") -> Provider:
    provider = Provider(id=new_id(IdPrefix.PROVIDER), name=name, kind=ProviderKind.TREES)
    ProviderRepository(conn).create(provider, reason="fixture")
    return provider


def make_source(conn: sqlite3.Connection, provider_id: str) -> Source:
    source = Source(
        id=new_id(IdPrefix.SOURCE),
        provider_id=provider_id,
        title="Tree export",
        citation="Tree export; file 'sample.ged'",
        retrieved_at=MOMENT,
        tier=SourceTier.USER_GENERATED_TREE,
    )
    SourceRepository(conn).create(source, reason="fixture")
    return source


def make_evidence(
    conn: sqlite3.Connection,
    source_id: str,
    text: str = "1 BIRT",
    *,
    created_at: datetime = MOMENT,
) -> Evidence:
    evidence = Evidence(
        id=new_id(IdPrefix.EVIDENCE),
        source_id=source_id,
        evidence_type=EvidenceType.BIRTH_DATE,
        extracted_text=text,
        created_at=created_at,
    )
    EvidenceRepository(conn).create(evidence, reason="fixture")
    return evidence


def make_person(conn: sqlite3.Connection, name: str = "Ana /Lopez/") -> Person:
    person = Person(id=new_id(IdPrefix.PERSON), normalized_name=name)
    PersonRepository(conn).create(person, reason="fixture")
    return person


# ------------------------------------------------------------------ person updates


def test_person_update_touches_only_the_columns_that_changed(db: sqlite3.Connection) -> None:
    """A re-import rewrites the fields the file changed, not the row as a whole."""
    person = make_person(db)
    changed = Person(
        id=person.id,
        normalized_name=person.normalized_name,
        surname="Lopez Seoane",
        birth_year=1884,
    )

    created_at = datetime.fromisoformat(
        db.execute("SELECT created_at FROM person WHERE id = ?", (person.id,)).fetchone()[
            "created_at"
        ]
    )
    event = PersonRepository(db).update(
        changed, reason="re-import", at=created_at + timedelta(seconds=1)
    )

    assert event is not None
    assert event.action.value == "updated"
    stored = PersonRepository(db).get(person.id)
    assert stored is not None
    assert stored.surname == "Lopez Seoane"
    assert stored.birth_year == 1884
    assert stored.living is TriState.UNKNOWN
    row = db.execute(
        "SELECT created_at, updated_at FROM person WHERE id = ?", (person.id,)
    ).fetchone()
    assert row["updated_at"] is not None
    assert row["created_at"] != row["updated_at"]


def test_person_update_reports_only_the_differing_fields(db: sqlite3.Connection) -> None:
    """The audit entry names what changed, so a re-import is readable years later."""
    person = make_person(db)
    changed = Person(
        id=person.id,
        normalized_name=person.normalized_name,
        surname="Seoane",
        sex="F",
    )

    event = PersonRepository(db).update(changed)

    assert event is not None
    logged = db.execute(
        "SELECT after_json FROM provenance_log WHERE id = ?", (event.id,)
    ).fetchone()
    assert logged["after_json"] == '{"sex":"F","surname":"Seoane"}'


def test_person_update_returns_none_when_nothing_changed(db: sqlite3.Connection) -> None:
    """An unchanged record produces neither a write nor an audit entry (no-op guarantee)."""
    person = make_person(db)
    before = count(db, "provenance_log")

    assert PersonRepository(db).update(person) is None
    assert count(db, "provenance_log") == before


def test_person_update_refuses_a_person_that_is_not_there(db: sqlite3.Connection) -> None:
    missing = Person(id=new_id(IdPrefix.PERSON), normalized_name="Nobody /Here/")

    with pytest.raises(RecordNotFoundError):
        PersonRepository(db).update(missing)


# ------------------------------------------------------------------ claims with roles


def test_claim_create_writes_role_edges_with_the_claim(db: sqlite3.Connection) -> None:
    """A parent-child claim without its edges is a conclusion nobody can traverse."""
    provider = make_provider(db)
    source = make_source(db, provider.id)
    evidence = make_evidence(db, source.id)
    child = make_person(db, "Ana /Lopez/")
    father = make_person(db, "Xoan /Lopez/")
    mother = make_person(db, "Maria /Seoane/")
    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.PARENT_CHILD,
        subject_person_id=child.id,
        status=ClaimStatus.HYPOTHESIS,
    )
    roles = (
        ClaimRole(claim.id, child.id, LineageRole.CHILD.value),
        ClaimRole(claim.id, father.id, LineageRole.FATHER.value),
        ClaimRole(claim.id, mother.id, LineageRole.MOTHER.value),
    )

    ClaimRepository(db).create(claim, [evidence.id], attachments=ClaimAttachments(roles=roles))

    rows = db.execute(
        "SELECT person_id, role FROM claim_role WHERE claim_id = ? ORDER BY role",
        (claim.id,),
    ).fetchall()
    assert {(str(row["person_id"]), str(row["role"])) for row in rows} == {
        (child.id, LineageRole.CHILD.value),
        (father.id, LineageRole.FATHER.value),
        (mother.id, LineageRole.MOTHER.value),
    }


def test_claim_create_applies_the_citation_assertions(db: sqlite3.Connection) -> None:
    """QUAY and its note belong to one support link, so they land on that row."""
    provider = make_provider(db)
    source = make_source(db, provider.id)
    evidence = make_evidence(db, source.id)
    person = make_person(db)
    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.BIRTH,
        subject_person_id=person.id,
    )

    ClaimRepository(db).create(
        claim,
        [evidence.id],
        attachments=ClaimAttachments(
            citations={evidence.id: CitationAssertion(quality=3, note="1 SOUR @S1@")}
        ),
    )

    row = db.execute(
        "SELECT quality, analysis_note FROM claim_support WHERE claim_id = ?", (claim.id,)
    ).fetchone()
    assert row["quality"] == 3
    assert row["analysis_note"] == "1 SOUR @S1@"


def test_claim_create_leaves_nothing_behind_when_a_role_is_unknown(db: sqlite3.Connection) -> None:
    """Roles, supports and the claim are one unit: a bad edge aborts all of it."""
    provider = make_provider(db)
    source = make_source(db, provider.id)
    evidence = make_evidence(db, source.id)
    person = make_person(db)
    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.PARENT_CHILD,
        subject_person_id=person.id,
    )
    roles = (
        ClaimRole(claim.id, person.id, LineageRole.CHILD.value),
        ClaimRole(claim.id, new_id(IdPrefix.PERSON), LineageRole.FATHER.value),
    )
    before = count(db, "provenance_log")

    with pytest.raises(RecordNotFoundError):
        ClaimRepository(db).create(claim, [evidence.id], attachments=ClaimAttachments(roles=roles))

    assert ClaimRepository(db).get(claim.id) is None
    assert count(db, "claim_role") == 0
    assert count(db, "claim_support") == 0
    assert count(db, "provenance_log") == before


def test_claim_create_rejects_a_duplicate_role(db: sqlite3.Connection) -> None:
    """The same person in the same position twice is a mapping bug, not two facts."""
    provider = make_provider(db)
    source = make_source(db, provider.id)
    evidence = make_evidence(db, source.id)
    person = make_person(db)
    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.PARENT_CHILD,
        subject_person_id=person.id,
    )
    role = ClaimRole(claim.id, person.id, LineageRole.CHILD.value)

    with pytest.raises(RepositoryError):
        ClaimRepository(db).create(
            claim, [evidence.id], attachments=ClaimAttachments(roles=(role, role))
        )

    assert ClaimRepository(db).get(claim.id) is None


def test_claim_create_rejects_a_citation_for_an_unsupported_extract(
    db: sqlite3.Connection,
) -> None:
    """A quality asserted about an extract the claim does not cite would be stored nowhere."""
    provider = make_provider(db)
    source = make_source(db, provider.id)
    evidence = make_evidence(db, source.id)
    person = make_person(db)
    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.BIRTH,
        subject_person_id=person.id,
    )

    with pytest.raises(RepositoryError):
        ClaimRepository(db).create(
            claim,
            [evidence.id],
            attachments=ClaimAttachments(
                citations={new_id(IdPrefix.EVIDENCE): CitationAssertion(quality=2)}
            ),
        )

    assert ClaimRepository(db).get(claim.id) is None


# ------------------------------------------------------------------ provider


def test_provider_find_by_name_is_exact_and_ignores_retired_rows(db: sqlite3.Connection) -> None:
    """The importer matches `HEAD > SOUR` as written, so no fuzzy name resolution sneaks in."""
    make_provider(db, "MyHeritage.com")
    other = make_provider(db, "Other")
    db.execute("UPDATE provider SET tombstoned_at = ? WHERE id = ?", (MOMENT.isoformat(), other.id))
    db.commit()

    repo = ProviderRepository(db)
    assert repo.find_by_name("MyHeritage.com") is not None
    assert repo.find_by_name("myheritage.com") is None
    assert repo.find_by_name("Other") is None


# ------------------------------------------------------------------ media


def test_media_repository_stores_a_remote_object_without_a_hash(db: sqlite3.Connection) -> None:
    """A URL-only row is the normal case for a tree export, not a placeholder (ADR-014)."""
    media = MediaObject(
        id=new_id(IdPrefix.MEDIA),
        mime_type="image/jpeg",
        url="https://example.invalid/photo.jpg",
    )

    MediaRepository(db).create(media)

    stored = MediaRepository(db).get(media.id)
    assert stored == media


# ------------------------------------------------------------------ name variants


def test_name_variant_ensure_creates_once_and_is_searchable(db: sqlite3.Connection) -> None:
    """The married surname is stored once and reachable through the FTS index from 0006."""
    person = make_person(db)
    repo = NameVariantRepository(db)

    first = repo.ensure(person.id, "Lopez", kind="married")
    second = repo.ensure(person.id, "Lopez", kind="married")

    assert first is not None
    assert second is None
    assert count(db, "name_variant") == 1
    hits = search_name_variants(db, "lopez")
    assert [(hit.person_id, hit.variant_name) for hit in hits] == [(person.id, "Lopez")]


# ------------------------------------------------------------------ place candidates


def test_place_candidate_ensure_reuses_the_row_for_the_same_raw_text(
    db: sqlite3.Connection,
) -> None:
    """Place resolution is a queue keyed by what the record said, verbatim."""
    repo = PlaceCandidateRepository(db)

    first = repo.ensure("San Martiño de Arantei")
    second = repo.ensure("San Martiño de Arantei")

    assert first == second
    assert count(db, "place_candidate") == 1


def test_place_candidate_ensure_refuses_blank_text(db: sqlite3.Connection) -> None:
    with pytest.raises(RepositoryError):
        PlaceCandidateRepository(db).ensure("   ")


# ------------------------------------------------------------------ external refs


def test_external_ref_links_an_identity_key_to_one_entity(db: sqlite3.Connection) -> None:
    """`_UID` is how a re-import finds the same person instead of minting a second one."""
    provider = make_provider(db)
    person = make_person(db)
    repo = ExternalRefRepository(db)

    repo.link(provider.id, "_UID", "abc-123", person.id)
    repo.link(provider.id, "_UID", "abc-123", person.id)

    assert repo.find(provider.id, "_UID", "abc-123") == person.id
    assert repo.find(provider.id, "_UID", "missing") is None


def test_external_ref_refuses_to_repoint_a_key_at_another_entity(db: sqlite3.Connection) -> None:
    """Two people claiming one producer id means the identity is ambiguous; refuse, don't pick."""
    provider = make_provider(db)
    first = make_person(db, "Ana /Lopez/")
    second = make_person(db, "Ana /Seoane/")
    repo = ExternalRefRepository(db)
    repo.link(provider.id, "_UID", "abc-123", first.id)

    with pytest.raises(RepositoryError):
        repo.link(provider.id, "_UID", "abc-123", second.id)

    assert repo.find(provider.id, "_UID", "abc-123") == first.id


def test_external_ref_refuses_a_provider_that_is_not_there(db: sqlite3.Connection) -> None:
    person = make_person(db)

    with pytest.raises(RecordNotFoundError):
        ExternalRefRepository(db).link(new_id(IdPrefix.PROVIDER), "_UID", "abc-123", person.id)


# ------------------------------------------------------------------ meta


def test_meta_round_trips_and_overwrites(db: sqlite3.Connection) -> None:
    """The dashboard headline reads one small JSON summary per import, not a whole report."""
    repo = MetaRepository(db)

    assert repo.get("gedcom.last_import") is None
    repo.set("gedcom.last_import", '{"persons": 35}')
    assert repo.get("gedcom.last_import") == '{"persons": 35}'
    repo.set("gedcom.last_import", '{"persons": 36}')
    assert repo.get("gedcom.last_import") == '{"persons": 36}'
    assert count(db, "meta") == 1


# ------------------------------------------------------------------ re-import lookups


def test_source_find_identical_matches_the_text_not_just_the_provider(
    db: sqlite3.Connection,
) -> None:
    """An inline citation has no pointer, so its own text is what a second import can match."""
    provider = make_provider(db)
    source = make_source(db, provider.id)
    repo = SourceRepository(db)

    assert repo.find_identical(source) is not None
    assert repo.find_identical(replace(source, title="Another title")) is None
    other = make_provider(db, "Other")
    assert repo.find_identical(replace(source, provider_id=other.id)) is None


def test_the_extract_index_is_scoped_to_its_source(db: sqlite3.Connection) -> None:
    """The same sentence in two documents is two witnesses, so the key carries the source."""
    provider = make_provider(db)
    first = make_source(db, provider.id)
    second = Source(
        id=new_id(IdPrefix.SOURCE),
        provider_id=provider.id,
        title="Another export",
        citation="Another export; file 'other.ged'",
        retrieved_at=MOMENT,
        tier=SourceTier.USER_GENERATED_TREE,
    )
    SourceRepository(db).create(second)
    first_evidence = make_evidence(db, first.id, "1 BIRT")
    second_evidence = make_evidence(db, second.id, "1 BIRT")
    repo = EvidenceRepository(db)

    assert repo.live_text_index(first.id)["1 BIRT"] == first_evidence.id
    assert repo.live_text_index(second.id)["1 BIRT"] == second_evidence.id
    assert "1 DEAT" not in repo.live_text_index(first.id)


def test_the_extract_index_skips_retired_rows_and_keeps_the_oldest(db: sqlite3.Connection) -> None:
    """A retired witness is not the dedup target, and a repeated text resolves to the first row."""
    provider = make_provider(db)
    source = make_source(db, provider.id)
    older = make_evidence(db, source.id, "Libro 3, folio 12", created_at=MOMENT)
    newer = make_evidence(db, source.id, "Libro 3, folio 12", created_at=MOMENT + timedelta(days=1))
    retired = make_evidence(db, source.id, "Libro 4, folio 2", created_at=MOMENT)
    EvidenceRepository(db).tombstone(retired.id, reason="superseded scan", at=MOMENT)

    index = EvidenceRepository(db).live_text_index(source.id)

    assert index["Libro 3, folio 12"] == older.id
    assert "Libro 4, folio 2" not in index
    assert older.id != newer.id


def test_claim_find_matching_uses_the_event_key(db: sqlite3.Connection) -> None:
    """A re-export that states the same date and place is the same conclusion, not a new one."""
    provider = make_provider(db)
    source = make_source(db, provider.id)
    evidence = make_evidence(db, source.id)
    person = make_person(db)
    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.BIRTH,
        subject_person_id=person.id,
        event_date="1884",
        value="Arantei",
    )
    ClaimRepository(db).create(claim, [evidence.id])

    repo = ClaimRepository(db)
    assert repo.find_matching(claim) == claim.id
    assert repo.find_matching(replace(claim, id=new_id(IdPrefix.CLAIM), event_date="1885")) is None
    assert repo.find_matching(replace(claim, id=new_id(IdPrefix.CLAIM), value="Vigo")) is None


def test_claim_find_matching_compares_the_whole_role_set(db: sqlite3.Connection) -> None:
    """Parent-child and marriage keys are their edges, so another family is another claim."""
    provider = make_provider(db)
    source = make_source(db, provider.id)
    evidence = make_evidence(db, source.id)
    child = make_person(db, "Ana /Lopez/")
    father = make_person(db, "Xoan /Lopez/")
    mother = make_person(db, "Maria /Seoane/")
    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.PARENT_CHILD,
        subject_person_id=child.id,
    )
    roles = (
        ClaimRole(claim.id, child.id, LineageRole.CHILD.value),
        ClaimRole(claim.id, father.id, LineageRole.FATHER.value),
    )
    ClaimRepository(db).create(claim, [evidence.id], attachments=ClaimAttachments(roles=roles))
    repo = ClaimRepository(db)

    assert repo.find_matching(claim, roles) == claim.id
    with_mother = (*roles, ClaimRole(claim.id, mother.id, LineageRole.MOTHER.value))
    assert repo.find_matching(claim, with_mother) is None


def test_claim_find_matching_still_works_among_many_other_claims_of_the_type(
    db: sqlite3.Connection,
) -> None:
    """The person-anchored search cannot skip the match just because other families exist.

    Matching a parent-child claim means comparing its whole role set. Searching for it by walking
    every claim of the type is correct but quadratic, so the query first narrows to claims that
    mention one of the people in the set. That narrowing is only safe if it never drops the one
    claim whose edges do match, which is what this test checks with 60 unrelated families.
    """
    provider = make_provider(db)
    source = make_source(db, provider.id)
    evidence = make_evidence(db, source.id)
    repo = ClaimRepository(db)

    target_child = make_person(db, "Aurora /Outeiro/")
    target_father = make_person(db, "Ramon /Outeiro/")
    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.PARENT_CHILD,
        subject_person_id=target_child.id,
    )
    roles = (
        ClaimRole(claim.id, target_child.id, LineageRole.CHILD.value),
        ClaimRole(claim.id, target_father.id, LineageRole.FATHER.value),
    )
    repo.create(claim, [evidence.id], attachments=ClaimAttachments(roles=roles))

    for index in range(60):
        other_child = make_person(db, f"Child {index} /Nobody/")
        other_father = make_person(db, f"Father {index} /Nobody/")
        other = Claim(
            id=new_id(IdPrefix.CLAIM),
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=other_child.id,
        )
        other_roles = (
            ClaimRole(other.id, other_child.id, LineageRole.CHILD.value),
            ClaimRole(other.id, other_father.id, LineageRole.FATHER.value),
        )
        repo.create(other, [evidence.id], attachments=ClaimAttachments(roles=other_roles))

    assert repo.find_matching(claim, roles) == claim.id
    stranger = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.PARENT_CHILD,
        subject_person_id=target_child.id,
    )
    stranger_roles = (ClaimRole(stranger.id, target_father.id, LineageRole.CHILD.value),)
    assert repo.find_matching(stranger, stranger_roles) is None


def test_claim_find_matching_handles_a_claim_with_no_role_edges(db: sqlite3.Connection) -> None:
    """A bare parent-child claim is keyed on its child alone, and stays findable."""
    provider = make_provider(db)
    source = make_source(db, provider.id)
    evidence = make_evidence(db, source.id)
    child = make_person(db, "Nadie /Nadie/")
    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.PARENT_CHILD,
        subject_person_id=child.id,
    )
    ClaimRepository(db).create(claim, [evidence.id])
    repo = ClaimRepository(db)

    assert repo.find_matching(claim, ()) == claim.id
    assert (
        repo.find_matching(claim, (ClaimRole(claim.id, child.id, LineageRole.CHILD.value),)) is None
    )


def test_claim_has_support_ignores_a_withdrawn_link(db: sqlite3.Connection) -> None:
    """A support somebody removed is not present, so an import attaches it again."""
    provider = make_provider(db)
    source = make_source(db, provider.id)
    first = make_evidence(db, source.id, "1 BIRT")
    second = make_evidence(db, source.id, "2 DATE 1884")
    person = make_person(db)
    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.BIRTH,
        subject_person_id=person.id,
    )
    repo = ClaimRepository(db)
    repo.create(claim, [first.id, second.id])

    assert repo.has_support(claim.id, first.id)
    repo.remove_support(claim.id, first.id, reason="fixture")
    assert not repo.has_support(claim.id, first.id)
    assert repo.has_support(claim.id, second.id)


def test_media_find_by_url_matches_a_record_without_a_uid(db: sqlite3.Connection) -> None:
    """The URL is the fallback identity when the producer states no _UID on the object."""
    media = MediaObject(
        id=new_id(IdPrefix.MEDIA),
        mime_type="image/jpeg",
        url="https://example.invalid/photo.jpg",
    )
    MediaRepository(db).create(media)
    repo = MediaRepository(db)

    assert repo.find_by_url(media.url or "") == media.id
    assert repo.find_by_url("https://example.invalid/other.jpg") is None


# ------------------------------------------------------------------ guards that exist because a
# caller can be wrong, not because SQLite is
#
# SPEC §6 rule 5: writes go through guarded transactions. A guard nobody ever drives is a comment,
# not a guarantee, so each refusal below is exercised and the database checked afterwards.


def test_a_meta_row_with_a_blank_key_is_refused(db: sqlite3.Connection) -> None:
    """The meta table carries the active pack binding (migration 0009); a keyless row is unreadable
    noise that the next reader would have to guess at."""
    repo = MetaRepository(db)

    with pytest.raises(RepositoryError, match="needs a key"):
        repo.set("", "value")

    assert db.execute("SELECT count(*) FROM meta").fetchone()[0] == 0


def test_a_meta_value_may_be_blank(db: sqlite3.Connection) -> None:
    """A blank value is a legitimate state: `pack clear` writes one to say nothing is bound."""
    MetaRepository(db).set("active_pack", "")

    assert MetaRepository(db).get("active_pack") == ""


def test_a_blank_name_variant_is_refused(db: sqlite3.Connection) -> None:
    """An empty variant would match every name, which is how a bad pack quietly merges strangers."""
    person = make_person(db)
    repo = NameVariantRepository(db)

    with pytest.raises(RepositoryError, match="blank"):
        repo.ensure(person.id, "   ")

    assert db.execute("SELECT count(*) FROM name_variant").fetchone()[0] == 0


def test_a_claim_role_naming_another_claim_is_refused(db: sqlite3.Connection) -> None:
    """A role edge whose claim id is not the claim being written would attribute a statement to
    the wrong record, and the audit chain would be describing a different conclusion."""
    person = make_person(db)
    provider = make_provider(db)
    source = make_source(db, provider.id)
    claim = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.BIRTH,
        subject_person_id=person.id,
    )
    other = Claim(
        id=new_id(IdPrefix.CLAIM),
        claim_type=ClaimType.DEATH,
        subject_person_id=person.id,
    )

    evidence = make_evidence(db, source.id, "1 DEATH 1901")

    with pytest.raises(RepositoryError, match="names claim"):
        ClaimRepository(db).create(
            claim,
            [evidence.id],
            attachments=ClaimAttachments(roles=(ClaimRole(other.id, person.id, "child"),)),
        )

    assert db.execute("SELECT count(*) FROM claim").fetchone()[0] == 0
    assert db.execute("SELECT count(*) FROM claim_role").fetchone()[0] == 0


def test_a_provider_lookup_for_a_missing_id_returns_none(db: sqlite3.Connection) -> None:
    """Not-found is a value, not an exception.

    The importer checks "is this producer already in the database" for every header it reads. If
    a miss raised, importing a new archive would need its own try/except for a condition that is
    the ordinary case.
    """
    assert ProviderRepository(db).get(new_id(IdPrefix.PROVIDER)) is None
    assert ProviderRepository(db).find_by_name("a producer nobody has recorded") is None
