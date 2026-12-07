from datetime import UTC, datetime

from genealogy_pro.domain.entities import Person, ProposedEvidence, Provider, Source
from genealogy_pro.domain.enums import ClaimType, ProposalStatus, ProviderKind, SourceTier
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.review.queue import accept
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import default_migrations, migrate
from genealogy_pro.storage.repositories import (
    PersonRepository,
    ProposalRepository,
    ProviderRepository,
    SourceRepository,
)


def _setup_db(tmp_path):
    conn = connect(tmp_path / "t.db")
    migrate(conn, default_migrations())
    return conn


def test_accept_auto_rejects_uncertain_siblings(tmp_path) -> None:
    conn = _setup_db(tmp_path)
    try:
        provider = Provider(id=new_id(IdPrefix.PROVIDER), name="P", kind=ProviderKind.MANUAL)
        ProviderRepository(conn).create(provider)
        source = Source(
            id=new_id(IdPrefix.SOURCE),
            provider_id=provider.id,
            title="S",
            citation="c",
            retrieved_at=datetime.now(UTC),
            tier=SourceTier.PRIMARY,
        )
        SourceRepository(conn).create(source)
        p1 = Person(id=new_id(IdPrefix.PERSON), normalized_name="john smith")
        p2 = Person(id=new_id(IdPrefix.PERSON), normalized_name="john smith")
        PersonRepository(conn).create(p1)
        PersonRepository(conn).create(p2)
        # evidence for source link sanity not required; accept creates it
        group = "grp-1"

        def mk(person_id: str) -> ProposedEvidence:
            return ProposedEvidence(
                id=new_id(IdPrefix.PROPOSAL),
                source_id=source.id,
                subject_person_id=person_id,
                claim_type=ClaimType.BIRTH.value,
                extracted_text="born 1900",
                model_id="m",
                prompt_hash="0" * 64,
                status=ProposalStatus.PENDING,
                value="1900",
                event_date="1900",
                match_group_id=group,
                match_status="uncertain",
                match_reason="ambiguous",
            )

        a = mk(p1.id)
        b = mk(p2.id)
        ProposalRepository(conn).record(a)
        ProposalRepository(conn).record(b)

        accept(conn, a.id, note="accepted after review")
        pa = ProposalRepository(conn).get(a.id)
        pb = ProposalRepository(conn).get(b.id)
        assert pa.status == ProposalStatus.ACCEPTED
        assert pb.status == ProposalStatus.REJECTED
        assert "auto-rejected" in (pb.decision_note or "")
    finally:
        conn.close()
