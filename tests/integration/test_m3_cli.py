"""M3 CLI wiring: archive discovery and a human-reviewed candidate queue."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

from genealogy_pro.app import archive_commands as commands
from genealogy_pro.app.cli import EXIT_OK, main
from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.providers.base import (
    ProviderCapabilities,
    ProviderTier,
    RateLimit,
    SearchField,
    TermsOfServiceCheck,
)
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import PersonRepository

STAMP = datetime(2026, 11, 18, tzinfo=UTC)


class StubProvider:
    def capabilities(self):
        return ProviderCapabilities(
            provider_id="test-free",
            display_name="Test free provider",
            search_fields=frozenset({SearchField.NAME}),
            supports_fetch=True,
            requires_credentials=False,
            provider_tier=ProviderTier.FREE_NO_CREDENTIALS,
            rate_limit=RateLimit(1.0),
            terms_of_service=TermsOfServiceCheck(
                date.fromisoformat("2026-11-18"),
                "https://example.test/terms",
                "reviewed test provider",
            ),
        )


class StubRegistry:
    def registered(self):
        return ("test-free",)

    def provider(self, provider_id):
        assert provider_id == "test-free"
        return StubProvider()


def test_archive_providers_cli_shows_terms(monkeypatch, capsys) -> None:
    monkeypatch.setattr(commands, "default_registry", StubRegistry)
    assert main(["archive", "providers"]) == EXIT_OK
    output = capsys.readouterr().out
    assert "test-free" in output
    assert "https://example.test/terms" in output


def test_merge_suggest_and_review_cli_never_merge_people(tmp_path: Path, capsys) -> None:
    db = tmp_path / "family.db"
    init_database(db)
    person_a, person_b = new_id(IdPrefix.PERSON), new_id(IdPrefix.PERSON)
    with connect(db) as conn:
        repo = PersonRepository(conn)
        repo.create(Person(id=person_a, normalized_name="nunez, aurora"), at=STAMP)
        repo.create(Person(id=person_b, normalized_name="nunez, aurora"), at=STAMP)

    signals = json.dumps(
        {
            "parents": 1,
            "name": 1,
            "birth_year": 1,
            "birth_place": 1,
            "spouse": 1,
            "residence": 1,
        }
    )
    assert (
        main(
            [
                "merge",
                "suggest",
                person_a,
                person_b,
                "--provider",
                "openarchieven",
                "--reference",
                "openarchives:record-42",
                "--signals",
                signals,
                "--note",
                "source-backed comparison",
                "--db",
                str(db),
            ]
        )
        == EXIT_OK
    )
    out = capsys.readouterr().out
    candidate_id = out.split("queued ", 1)[1].split(":", 1)[0]
    assert "score 100" in out

    assert main(["merge", "queue", "--db", str(db)]) == EXIT_OK
    assert candidate_id in capsys.readouterr().out
    assert (
        main(
            ["merge", "accept", candidate_id, "--note", "the cited record matches", "--db", str(db)]
        )
        == EXIT_OK
    )
    assert "no Person rows were merged" in capsys.readouterr().out
    with connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM person").fetchone()[0] == 2
        assert (
            conn.execute("SELECT status FROM identity_merge_candidate").fetchone()[0] == "confirmed"
        )
