"""SPEC §14 acceptance 7: the bridge is off, and the deterministic tool still works.

The question here is not whether the AI layer behaves. It is whether the *rest* of the tool behaves
when the AI layer is absent. These run the real `gpro` parser against a real database with the
bridge pointed at a port nothing listens on: capture, tree, person, chain, conflicts, coverage,
review and GEDCOM export all still succeed, and `gpro ai preflight` reports the absence as a state
with a fix rather than a failure.

The reachable half is exercised too, against a stub that answers like LM Studio: the report has to
say what is loaded, and "reachable but nothing loaded" has to read as "off", not as "ready".
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from genealogy_pro.ai.lmstudio import Preflight
from genealogy_pro.app.ai_commands import render_preflight
from genealogy_pro.app.cli import EXIT_OK, main
from genealogy_pro.domain.entities import Claim, Evidence, Person, Source
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    EvidenceType,
    ProviderKind,
    SourceTier,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    EvidenceRepository,
    PersonRepository,
    SourceRepository,
)

MOMENT = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
#: A port nothing listens on. LM Studio's real default is localhost:1234; the suite never requires
#: it to be up, so an unreachable address is the honest stand-in for "the bridge is off".
DEAD_BASE_URL = "http://127.0.0.1:12345"

#: Three shapes a local server can have, and the report has to tell them apart: models loaded,
#: nothing loaded anywhere, and reachable only through the OpenAI listing, which cannot see vision
#: or context. Each is a different thing to tell a researcher.
LOADED: list[dict[str, Any]] = [
    {
        "id": "qwen-vlm",
        "type": "llm",
        "state": "loaded",
        "max_context_length": 16384,
        "loaded_context_length": 8192,
        "mmproj": {"file_name": "mmproj.gguf"},
    },
    {"id": "bge-embed", "type": "embeddings", "state": "loaded", "max_context_length": 512},
    {"id": "not-running", "type": "llm", "state": "installed", "max_context_length": 4096},
]
LISTED: list[dict[str, Any]] = [{"id": "listed-model", "object": "model"}]


@contextmanager
def stub_server(
    native: list[dict[str, Any]] | None,
    listing: list[dict[str, Any]] | None,
    native_status: int | None = None,
) -> Iterator[str]:
    """A stand-in LM Studio: the caller decides which endpoint answers and with what."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # BaseHTTPRequestHandler API
            if self.path == "/api/v0/models":
                if native_status is not None:
                    self.send_error(native_status)
                else:
                    self._json(native if native is not None else [])
            elif self.path == "/v1/models":
                self._json({"object": "list", "data": listing if listing is not None else []})
            else:
                self.send_error(404)

        def _json(self, payload: Any) -> None:
            raw = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format: str, *args: Any) -> None:  # silence the stub
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        thread.join(timeout=5)


@pytest.fixture()
def seeded(tmp_path: Path) -> tuple[Path, str, str]:
    """One person, one primary source, one extract, one hypothesis awaiting review."""
    path = tmp_path / "m1.db"
    init_database(path)
    conn = connect(path)
    provider_id = new_id(IdPrefix.PROVIDER)
    conn.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
        (
            provider_id,
            "Archivo Diocesano de Santiago",
            str(ProviderKind.RECORDS),
            MOMENT.isoformat(),
        ),
    )
    person_id = new_id(IdPrefix.PERSON)
    PersonRepository(conn).create(
        Person(id=person_id, normalized_name="lions, hugo", given_name="Hugo", surname="Lions"),
        reason="fixture",
    )
    source_id = new_id(IdPrefix.SOURCE)
    SourceRepository(conn).create(
        Source(
            id=source_id,
            provider_id=provider_id,
            title="Registro Civil de Vigo",
            citation="Registro Civil de Vigo, leg. 1234",
            retrieved_at=MOMENT,
            tier=SourceTier.PRIMARY,
            created_or_published="1884",
            repository_reference="Shelf 12",
        ),
        reason="fixture",
    )
    evidence_id = new_id(IdPrefix.EVIDENCE)
    EvidenceRepository(conn).create(
        Evidence(
            id=evidence_id,
            source_id=source_id,
            evidence_type=EvidenceType.BIRTH_DATE,
            extracted_text="born 3 Jan 1884",
            created_at=MOMENT,
        ),
        reason="fixture",
    )
    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(conn).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.BIRTH,
            subject_person_id=person_id,
            status=ClaimStatus.HYPOTHESIS,
            event_date="3 Jan 1884",
        ),
        [evidence_id],
        reason="fixture",
    )
    conn.commit()
    conn.close()
    return path, person_id, claim_id


def test_preflight_reports_an_unreachable_server_as_a_state_not_an_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main(["ai", "preflight", "--base-url", DEAD_BASE_URL, "--timeout", "1"])
    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert "not reachable" in captured.out
    assert "AI features are disabled" in captured.out
    #: Every affordance SPEC §6 lists is named, one by one: an ordered sentence can be reworded
    #: without a test noticing, a missing name cannot (SPEC §14 acceptance 7).
    for affordance in (
        "page transcription",
        "field extraction",
        "place resolution",
        "proof argument drafting",
        "embedding search",
    ):
        assert affordance in captured.out, f"{affordance} is not named as off"
    assert "to enable:" in captured.out
    assert "AI features: disabled" in captured.err


def test_preflight_lists_what_a_running_server_actually_loaded(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with stub_server(LOADED, []) as url:
        assert main(["ai", "preflight", "--base-url", url, "--timeout", "2"]) == EXIT_OK
    captured = capsys.readouterr()
    printed = captured.out
    assert "2 loaded model(s)" in printed  # the installed-but-unloaded one is not counted
    assert "not-running" not in printed
    assert "qwen-vlm — loaded, 8192 tokens, vision" in printed
    assert "bge-embed — loaded, 512 tokens, embeddings" in printed
    assert "chat: qwen-vlm" in printed
    assert "vision (transcription): qwen-vlm" in printed
    assert "embeddings: bge-embed" in printed
    assert "AI features: disabled" not in captured.err


def test_preflight_says_a_reachable_server_with_no_model_is_still_off(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Reachable is not usable. The report must not let a researcher assume otherwise."""
    with stub_server([], []) as url:
        assert main(["ai", "preflight", "--base-url", url, "--timeout", "2"]) == EXIT_OK
    printed = capsys.readouterr().out
    assert "reachable, but no model is loaded" in printed
    assert "AI features stay off until one is" in printed


def test_preflight_reports_a_capability_blind_server_without_claiming_vision(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """When only the OpenAI listing answers, the report says capabilities are unknown."""
    with stub_server(None, LISTED, native_status=404) as url:
        assert main(["ai", "preflight", "--base-url", url, "--timeout", "2"]) == EXIT_OK
    printed = capsys.readouterr().out
    assert "note: capabilities unknown" in printed
    assert "listed-model — loaded, context unknown, text only" in printed
    assert "vision (transcription): none" in printed


def test_preflight_writes_nothing_to_the_database(tmp_path: Path) -> None:
    """The probe reads a server and touches no rows: SPEC §6 rule 1, seen from the command line."""
    path = tmp_path / "untouched.db"
    init_database(path)
    assert main(["ai", "preflight", "--base-url", DEAD_BASE_URL, "--timeout", "1"]) == EXIT_OK
    conn = sqlite3.connect(path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM provenance_log").fetchone()[0] == 0
    finally:
        conn.close()


def test_every_deterministic_surface_runs_with_the_bridge_off(
    seeded: tuple[Path, str, str],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db, person_id, claim_id = seeded
    image = tmp_path / "note.jpg"
    image.write_bytes(bytes(range(256)))
    export = tmp_path / "out.ged"

    verbs = [
        [
            "capture",
            "media",
            str(image),
            "--db",
            str(db),
            "--library",
            str(tmp_path / "media"),
            "--person",
            person_id,
        ],
        ["tree", person_id, "--db", str(db)],
        ["person", person_id, "--db", str(db)],
        ["chain", claim_id, "--db", str(db)],
        ["conflicts", "--db", str(db)],
        ["conflicts", "scan", "--db", str(db)],
        ["coverage", "--db", str(db)],
        ["review", "queue", "--db", str(db)],
        ["gedcom", "export", str(export), "--db", str(db)],
    ]
    for verb in verbs:
        assert main(verb) == EXIT_OK, verb

    printed = capsys.readouterr().out
    assert f"tree for {person_id}" in printed
    assert "no open disagreements in this database" in printed
    assert "source coverage:" in printed
    assert "review queue: nothing pending" in printed
    assert export.read_text(encoding="utf-8").startswith("0 HEAD")


def test_a_handwritten_note_becomes_evidence_without_any_model(
    seeded: tuple[Path, str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """SPEC §14 item 2's deterministic half: typed evidence needs no transcription at all."""
    db, person_id, _ = seeded
    code = main(
        [
            "capture",
            "evidence",
            "--db",
            str(db),
            "--person",
            person_id,
            "--type",
            "residence",
            "--extract",
            "living in Rúa Uría, Vigo",
            "--citation",
            "told by my aunt",
            "--title",
            "oral tradition",
            "--tier",
            "5",
        ]
    )
    assert code == EXIT_OK
    assert "HYPOTHESIS — awaiting review" in capsys.readouterr().out

    conn = connect(db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM claim").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM proposed_evidence").fetchone()[0] == 0
    finally:
        conn.close()


def test_a_preflight_with_no_explanation_still_says_what_is_off() -> None:
    """A result can arrive with neither a reason nor guidance — a catalog that answered but listed
    nothing usable. The report must still be readable rather than printing `None`, because a
    researcher who runs `gpro ai preflight` needs a sentence, not a blank line."""
    result = Preflight(available=False, base_url="http://127.0.0.1:1234/v1", models=())

    text = render_preflight(result)

    assert "not reachable" in text
    assert "None" not in text
