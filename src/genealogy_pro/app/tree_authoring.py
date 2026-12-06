"""Direct visual tree authoring with synthesized baseline evidence.

Enables researchers to fluidly sketch and edit their family tree directly
(creating people, linking parents/children, and connecting spouses) while
preserving 100% of the underlying high-assurance provenance and graph invariants.
"""

from __future__ import annotations

import contextlib
import sqlite3
from datetime import UTC, datetime
from typing import Any, Final

from genealogy_pro.domain.entities import (
    Claim,
    ClaimRole,
    Evidence,
    Person,
    Provider,
    Source,
)
from genealogy_pro.domain.enums import (
    ActorKind,
    ClaimStatus,
    ClaimType,
    EvidenceType,
    ProviderKind,
    SourceTier,
    TriState,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.normalization.names import parse_name
from genealogy_pro.storage.repositories import (
    ClaimAttachments,
    ClaimRepository,
    EvidenceRepository,
    PersonRepository,
    ProviderRepository,
    SourceRepository,
)

USER_PROVIDER_ID: Final[str] = "PRV-USER-CANVAS"
USER_SOURCE_ID: Final[str] = "SRC-USER-DIRECT-ENTRY"


def _ensure_user_provider_and_source(conn: sqlite3.Connection) -> str:
    """Ensure baseline provider and source exist for direct tree entries."""
    provider_repo = ProviderRepository(conn, actor=ActorKind.USER)
    source_repo = SourceRepository(conn, actor=ActorKind.USER)

    existing_provider = provider_repo.get(USER_PROVIDER_ID)
    if existing_provider is None:
        provider_repo.create(
            Provider(
                id=USER_PROVIDER_ID,
                name="Direct Canvas Authoring",
                kind=ProviderKind.MANUAL,
                country=None,
                url=None,
            ),
            reason="System provider for direct visual family tree entries",
        )

    existing_source = source_repo.get(USER_SOURCE_ID)
    if existing_source is None:
        source_repo.create(
            Source(
                id=USER_SOURCE_ID,
                provider_id=USER_PROVIDER_ID,
                title="Direct Canvas Entry / Personal Knowledge",
                citation="Direct entry by researcher in family tree workspace",
                retrieved_at=datetime.now(UTC),
                tier=SourceTier.USER_GENERATED_TREE,
                source_type="personal_knowledge",
            ),
            reason="System source for direct user-asserted claims",
        )

    return USER_SOURCE_ID


def _get_or_create_user_evidence(
    conn: sqlite3.Connection,
    person_id: str,
    evidence_type: EvidenceType = EvidenceType.PARENT_RELATIONSHIP,
) -> str:
    """Create or return an evidence row for direct assertions about a person."""
    source_id = _ensure_user_provider_and_source(conn)
    evidence_repo = EvidenceRepository(conn, actor=ActorKind.USER)

    row = conn.execute(
        "SELECT id FROM evidence WHERE source_id = ? AND evidence_type = ? "
        "AND extracted_text LIKE ? AND tombstoned_at IS NULL LIMIT 1",
        (source_id, evidence_type.value, f"%Subject: {person_id}%"),
    ).fetchone()
    if row is not None:
        return str(row["id"])

    evidence_id = new_id(IdPrefix.EVIDENCE)
    evidence_repo.create(
        Evidence(
            id=evidence_id,
            source_id=source_id,
            evidence_type=evidence_type,
            extracted_text=f"Direct entry by researcher for Subject: {person_id}",
            created_at=datetime.now(UTC),
            confidence=50,
        ),
        reason="Baseline evidence for direct visual canvas entry",
    )
    return evidence_id


def create_person_canvas(  # noqa: PLR0913
    conn: sqlite3.Connection,
    *,
    given_name: str,
    surname: str,
    sex: str | None = None,
    birth_year: int | None = None,
    death_year: int | None = None,
    living: str = "unknown",
) -> Person:
    """Create a person on the canvas and attach initial baseline evidence."""
    person_repo = PersonRepository(conn, actor=ActorKind.USER)
    raw_name = (
        f"{surname.strip()}, {given_name.strip()}"
        if surname.strip() and given_name.strip()
        else (surname.strip() or given_name.strip() or "Unknown")
    )
    norm = parse_name(raw_name).raw

    person_id = new_id(IdPrefix.PERSON)
    living_val = (
        TriState(living.lower()) if living.lower() in ("yes", "no", "unknown") else TriState.UNKNOWN
    )

    person = Person(
        id=person_id,
        normalized_name=norm or "Unknown",
        given_name=given_name.strip() or None,
        surname=surname.strip() or None,
        sex=sex.strip().upper() if sex and sex.strip().upper() in ("M", "F") else None,
        birth_year=birth_year,
        death_year=death_year,
        living=living_val,
    )

    person_repo.create(person, reason="Direct canvas person creation")

    claim_repo = ClaimRepository(conn, actor=ActorKind.USER)
    if birth_year is not None:
        birth_ev_id = _get_or_create_user_evidence(conn, person_id, EvidenceType.BIRTH_DATE)
        claim_repo.create(
            Claim(
                id=new_id(IdPrefix.CLAIM),
                claim_type=ClaimType.BIRTH,
                subject_person_id=person_id,
                status=ClaimStatus.HYPOTHESIS,
                event_date=str(birth_year),
            ),
            supporting_evidence_ids=(birth_ev_id,),
            reason="Direct canvas birth year assertion",
        )

    if death_year is not None:
        death_ev_id = _get_or_create_user_evidence(conn, person_id, EvidenceType.DEATH_DATE)
        claim_repo.create(
            Claim(
                id=new_id(IdPrefix.CLAIM),
                claim_type=ClaimType.DEATH,
                subject_person_id=person_id,
                status=ClaimStatus.HYPOTHESIS,
                event_date=str(death_year),
            ),
            supporting_evidence_ids=(death_ev_id,),
            reason="Direct canvas death year assertion",
        )

    conn.commit()
    return person


def link_parent_child(
    conn: sqlite3.Connection,
    *,
    child_id: str,
    parent_id: str,
) -> Claim:
    """Assert a parent-child relationship between two people."""
    person_repo = PersonRepository(conn, actor=ActorKind.USER)
    child = person_repo.get(child_id)
    if child is None:
        raise ValueError(f"Child person '{child_id}' does not exist.")
    parent = person_repo.get(parent_id)
    if parent is None:
        raise ValueError(f"Parent person '{parent_id}' does not exist.")

    evidence_id = _get_or_create_user_evidence(conn, child_id, EvidenceType.PARENT_RELATIONSHIP)
    claim_repo = ClaimRepository(conn, actor=ActorKind.USER)

    claim_id = new_id(IdPrefix.CLAIM)
    claim = Claim(
        id=claim_id,
        claim_type=ClaimType.PARENT_CHILD,
        subject_person_id=child_id,
        status=ClaimStatus.HYPOTHESIS,
        value=f"Child: {child.normalized_name}, Parent: {parent.normalized_name}",
    )

    parent_role = "father" if parent.sex == "M" else ("mother" if parent.sex == "F" else "parent")
    roles = (
        ClaimRole(claim_id=claim_id, person_id=child_id, role="child"),
        ClaimRole(claim_id=claim_id, person_id=parent_id, role=parent_role),
    )

    claim_repo.create(
        claim,
        supporting_evidence_ids=(evidence_id,),
        attachments=ClaimAttachments(roles=roles),
        reason=f"Direct canvas parentage link: {parent.normalized_name} -> {child.normalized_name}",
    )
    conn.commit()
    return claim


def link_spouses(
    conn: sqlite3.Connection,
    *,
    person_a_id: str,
    person_b_id: str,
    marriage_year: int | None = None,
) -> Claim:
    """Assert a marriage/union relationship between two people."""
    person_repo = PersonRepository(conn, actor=ActorKind.USER)
    a = person_repo.get(person_a_id)
    if a is None:
        raise ValueError(f"Person '{person_a_id}' does not exist.")
    b = person_repo.get(person_b_id)
    if b is None:
        raise ValueError(f"Person '{person_b_id}' does not exist.")

    evidence_id = _get_or_create_user_evidence(
        conn, person_a_id, EvidenceType.MARRIAGE_RELATIONSHIP
    )
    claim_repo = ClaimRepository(conn, actor=ActorKind.USER)

    claim_id = new_id(IdPrefix.CLAIM)
    claim = Claim(
        id=claim_id,
        claim_type=ClaimType.MARRIAGE,
        subject_person_id=person_a_id,
        status=ClaimStatus.HYPOTHESIS,
        value=f"Marriage: {a.normalized_name} & {b.normalized_name}",
        event_date=str(marriage_year) if marriage_year else None,
    )

    roles = (
        ClaimRole(claim_id=claim_id, person_id=person_a_id, role="spouse"),
        ClaimRole(claim_id=claim_id, person_id=person_b_id, role="spouse"),
    )

    claim_repo.create(
        claim,
        supporting_evidence_ids=(evidence_id,),
        attachments=ClaimAttachments(roles=roles),
        reason=f"Direct canvas marriage link: {a.normalized_name} and {b.normalized_name}",
    )
    conn.commit()
    return claim


def add_person_milestone(
    conn: sqlite3.Connection,
    *,
    person_id: str,
    event_type: str,
    event_date: str | None = None,
    value: str | None = None,
) -> Claim:
    """Assert a life milestone or vital event for a person."""
    person_repo = PersonRepository(conn, actor=ActorKind.USER)
    person = person_repo.get(person_id)
    if person is None:
        raise ValueError(f"Person '{person_id}' does not exist.")

    normalized_type = event_type.strip().lower()
    type_map = {
        "birth": ClaimType.BIRTH,
        "baptism": ClaimType.BIRTH,
        "death": ClaimType.DEATH,
        "burial": ClaimType.DEATH,
        "marriage": ClaimType.MARRIAGE,
        "residence": ClaimType.RESIDENCE,
        "occupation": ClaimType.OCCUPATION,
        "migration": ClaimType.MIGRATION,
        "immigration": ClaimType.MIGRATION,
        "name_variant": ClaimType.NAME_VARIANT,
    }
    claim_type = type_map.get(normalized_type, ClaimType.RESIDENCE)

    ev_type_map = {
        ClaimType.BIRTH: EvidenceType.BIRTH_DATE,
        ClaimType.DEATH: EvidenceType.DEATH_DATE,
        ClaimType.RESIDENCE: EvidenceType.RESIDENCE,
        ClaimType.OCCUPATION: EvidenceType.OCCUPATION,
        ClaimType.MIGRATION: EvidenceType.IMMIGRATION,
        ClaimType.NAME_VARIANT: EvidenceType.NAME_VARIANT,
        ClaimType.MARRIAGE: EvidenceType.MARRIAGE_RELATIONSHIP,
    }
    ev_type = ev_type_map.get(claim_type, EvidenceType.RESIDENCE)
    evidence_id = _get_or_create_user_evidence(conn, person_id, ev_type)

    claim_repo = ClaimRepository(conn, actor=ActorKind.USER)
    claim_id = new_id(IdPrefix.CLAIM)
    claim = Claim(
        id=claim_id,
        claim_type=claim_type,
        subject_person_id=person_id,
        status=ClaimStatus.HYPOTHESIS,
        value=value,
        event_date=event_date,
    )
    claim_repo.create(
        claim,
        supporting_evidence_ids=(evidence_id,),
        reason=f"Direct milestone entry ({claim_type.value}) for {person.normalized_name}",
    )
    conn.commit()
    return claim


def update_person_canvas(  # noqa: PLR0913
    conn: sqlite3.Connection,
    *,
    person_id: str,
    given_name: str | None = None,
    surname: str | None = None,
    sex: str | None = None,
    birth_year: int | None = None,
    death_year: int | None = None,
    living: str | None = None,
) -> Person:
    """Update person details, vital years, and names on the canvas."""
    person_repo = PersonRepository(conn, actor=ActorKind.USER)
    existing = person_repo.get(person_id)
    if existing is None:
        raise ValueError(f"Person '{person_id}' does not exist.")

    new_given = given_name.strip() if given_name is not None else existing.given_name
    new_surname = surname.strip() if surname is not None else existing.surname
    raw_name = (
        f"{new_surname}, {new_given}"
        if new_surname and new_given
        else (new_surname or new_given or existing.normalized_name)
    )
    norm = parse_name(raw_name).raw or existing.normalized_name

    new_sex = (
        sex.strip().upper()
        if sex and sex.strip().upper() in ("M", "F")
        else (existing.sex if sex is None else None)
    )

    living_val = (
        TriState(living.lower())
        if living and living.lower() in ("yes", "no", "unknown")
        else existing.living
    )

    updated_person = Person(
        id=person_id,
        normalized_name=norm,
        given_name=new_given or None,
        surname=new_surname or None,
        sex=new_sex,
        birth_year=birth_year if birth_year is not None else existing.birth_year,
        death_year=death_year if death_year is not None else existing.death_year,
        living=living_val,
    )

    person_repo.update(updated_person, reason="Direct canvas edit by user")

    claim_repo = ClaimRepository(conn, actor=ActorKind.USER)
    if birth_year is not None and birth_year != existing.birth_year:
        birth_ev_id = _get_or_create_user_evidence(conn, person_id, EvidenceType.BIRTH_DATE)
        existing_birth_claim = conn.execute(
            "SELECT id FROM claim WHERE subject_person_id = ? AND claim_type = 'birth' "
            "AND tombstoned_at IS NULL LIMIT 1",
            (person_id,),
        ).fetchone()
        if existing_birth_claim:
            claim_repo.tombstone(
                str(existing_birth_claim["id"]),
                reason="Replaced by updated birth year on canvas",
            )
        claim_repo.create(
            Claim(
                id=new_id(IdPrefix.CLAIM),
                claim_type=ClaimType.BIRTH,
                subject_person_id=person_id,
                status=ClaimStatus.HYPOTHESIS,
                event_date=str(birth_year),
            ),
            supporting_evidence_ids=(birth_ev_id,),
            reason="Updated birth year on canvas",
        )

    if death_year is not None and death_year != existing.death_year:
        death_ev_id = _get_or_create_user_evidence(conn, person_id, EvidenceType.DEATH_DATE)
        existing_death_claim = conn.execute(
            "SELECT id FROM claim WHERE subject_person_id = ? AND claim_type = 'death' "
            "AND tombstoned_at IS NULL LIMIT 1",
            (person_id,),
        ).fetchone()
        if existing_death_claim:
            claim_repo.tombstone(
                str(existing_death_claim["id"]),
                reason="Replaced by updated death year on canvas",
            )
        claim_repo.create(
            Claim(
                id=new_id(IdPrefix.CLAIM),
                claim_type=ClaimType.DEATH,
                subject_person_id=person_id,
                status=ClaimStatus.HYPOTHESIS,
                event_date=str(death_year),
            ),
            supporting_evidence_ids=(death_ev_id,),
            reason="Updated death year on canvas",
        )

    conn.commit()
    return updated_person


def get_person_relationships(
    conn: sqlite3.Connection,
    person_id: str,
) -> list[dict[str, Any]]:
    """Retrieve all active parent, child, and spouse relationships for a person."""
    query = """
    SELECT
        c.id AS claim_id,
        c.claim_type,
        c.status,
        c.event_date,
        cr_me.role AS my_role,
        cr_other.person_id AS other_person_id,
        cr_other.role AS other_role,
        p.normalized_name AS other_name,
        p.given_name AS other_given_name,
        p.surname AS other_surname,
        p.sex AS other_sex,
        p.birth_year AS other_birth_year,
        p.death_year AS other_death_year
    FROM claim c
    JOIN claim_role cr_me
        ON cr_me.claim_id = c.id AND cr_me.person_id = :person_id
    JOIN claim_role cr_other
        ON cr_other.claim_id = c.id AND cr_other.person_id != :person_id
    JOIN person p
        ON p.id = cr_other.person_id AND p.tombstoned_at IS NULL
    WHERE c.tombstoned_at IS NULL
      AND c.claim_type IN ('parent_child', 'marriage')
    ORDER BY c.claim_type, cr_other.role
    """
    rows = conn.execute(query, {"person_id": person_id}).fetchall()
    results: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    for r in rows:
        claim_id = str(r["claim_id"])
        claim_type = str(r["claim_type"])
        my_role = str(r["my_role"]).lower()
        other_role = str(r["other_role"]).lower()
        other_id = str(r["other_person_id"])
        other_name = str(r["other_name"])
        other_sex = str(r["other_sex"] or "")
        by = r["other_birth_year"]
        dy = r["other_death_year"]
        lifespan = f"{by or '?'} - {dy or 'Presente'}" if (by or dy) else None

        if (claim_id, other_id) in seen:
            continue
        seen.add((claim_id, other_id))

        if claim_type == "parent_child":
            if my_role == "child":
                label = (
                    "Padre"
                    if other_role == "father" or other_sex == "M"
                    else ("Madre" if other_role == "mother" or other_sex == "F" else "Padre/Madre")
                )
                rel_role = "parent"
            elif my_role in ("father", "mother", "parent"):
                if other_role == "child":
                    label = "Hijo/a"
                    rel_role = "child"
                else:
                    label = "Cónyuge / Pareja (Co-padre)"
                    rel_role = "co_parent"
            else:
                label = "Pariente"
                rel_role = "relative"
        elif claim_type == "marriage":
            label = "Cónyuge"
            rel_role = "spouse"
        else:
            label = "Relación"
            rel_role = "other"

        results.append(
            {
                "claim_id": claim_id,
                "claim_type": claim_type,
                "role": rel_role,
                "label": label,
                "person_id": other_id,
                "name": other_name,
                "sex": other_sex,
                "birth_year": by,
                "death_year": dy,
                "lifespan": lifespan,
                "event_date": r["event_date"],
            }
        )

    return results


def remove_relationship_canvas(
    conn: sqlite3.Connection,
    *,
    claim_id: str,
    person_a_id: str | None = None,
    person_b_id: str | None = None,
) -> bool:
    """Tombstone a relationship claim between two people, cleanly unlinking them."""
    claim_repo = ClaimRepository(conn, actor=ActorKind.USER)
    claim = claim_repo.get(claim_id)
    if claim is None:
        raise ValueError(f"Claim '{claim_id}' does not exist.")

    if claim.claim_type == ClaimType.PARENT_CHILD and person_a_id and person_b_id:
        roles_rows = conn.execute(
            "SELECT person_id, role FROM claim_role WHERE claim_id = ?",
            (claim_id,),
        ).fetchall()
        child_ids = [r["person_id"] for r in roles_rows if r["role"] == "child"]
        parent_ids = [
            r["person_id"] for r in roles_rows if r["role"] in ("father", "mother", "parent")
        ]

        remaining_parents = [p for p in parent_ids if p not in (person_a_id, person_b_id)]

        claim_repo.tombstone(claim_id, reason="Removed relationship by user in visual canvas")

        if child_ids and remaining_parents:
            child = child_ids[0]
            for rem_parent in remaining_parents:
                link_parent_child(conn, child_id=child, parent_id=rem_parent)
    else:
        claim_repo.tombstone(claim_id, reason="Removed relationship by user in visual canvas")

    conn.commit()
    return True


def delete_person_canvas(
    conn: sqlite3.Connection,
    person_id: str,
) -> bool:
    """Tombstone a person and all direct relationship claims referencing them."""
    person_repo = PersonRepository(conn, actor=ActorKind.USER)
    claim_repo = ClaimRepository(conn, actor=ActorKind.USER)

    person = person_repo.get(person_id)
    if person is None:
        raise ValueError(f"Person '{person_id}' does not exist.")

    rel_rows = conn.execute(
        "SELECT DISTINCT claim_id FROM claim_role WHERE person_id = ?",
        (person_id,),
    ).fetchall()
    for r in rel_rows:
        with contextlib.suppress(Exception):
            claim_repo.tombstone(r["claim_id"], reason=f"Tombstoned with person {person_id}")

    subj_claims = conn.execute(
        "SELECT id FROM claim WHERE subject_person_id = ? AND tombstoned_at IS NULL",
        (person_id,),
    ).fetchall()
    for sc in subj_claims:
        with contextlib.suppress(Exception):
            claim_repo.tombstone(sc["id"], reason=f"Tombstoned with person {person_id}")

    person_repo.tombstone(person_id, reason="Deleted person by user in visual canvas")
    conn.commit()
    return True
