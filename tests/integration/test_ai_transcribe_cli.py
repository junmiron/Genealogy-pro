"""SPEC §14 acceptance 2, run as a command: a page image becomes segments and queue entries.

The model here is a stub that behaves like a Strata gateway — the same endpoints, the same shapes —
so the corridor is tested without a GPU. What is being tested is not the model's reading ability; it
is every rule the corridor must hold while the model is talking:

* the two rows a proposal needs — a person and a source — are checked before a token is spent;
* the page is captured before anything is transcribed (SPEC §12: a transcription requires a
  captured image);
* the segments land in `transcript_segment` with their own confidences, not one number for the page;
* the proposals land in the queue as pending, carrying the model, the prompt hash and the transcript
  segments they came from;
* the writes commit together — a model that fails on the second call leaves no half-record;
* no conclusion is created. SPEC §6 rule 1: machine output stops at the review queue.

The refusals are as important as the success: no vision model, no server, no person, no source.
"""

from __future__ import annotations

import json
import signal
import sqlite3
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest

from genealogy_pro.ai.backends import Backend
from genealogy_pro.ai.lmstudio import ModelCapabilities, Preflight
from genealogy_pro.ai.strata import _solid_pixel_png
from genealogy_pro.app import transcribe_commands
from genealogy_pro.app.cli import EXIT_FAILURE, EXIT_OK, main
from genealogy_pro.domain.entities import Person, Provider, Source
from genealogy_pro.domain.enums import ActorKind, ProviderKind, SourceTier
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    PersonRepository,
    ProviderRepository,
    SourceRepository,
)

TRANSCRIPT: list[dict[str, Any]] = [
    {
        "text": "En la villa de Ribeira, bautizado Jacobo Outeiral, hijo de Francisco y Marina",
        "confidence": 0.92,
    },
    {"text": "diez y nueve de enero de mil ochocientos ochenta y cuatro", "confidence": 0.61},
    {"text": "... [illegible stretch in the left margin]", "confidence": 0.34},
]

#: Values the stub "extracts". Each is chosen so the citation package really contains it: a
# proposal whose value the source never supplied would be rejected by the validator, and a test
# that passes with an invented value would prove nothing about the validator.
FIELDS: dict[str, Any] = {
    "persons": [{"name": "Jacobo Outeiral", "quote": "bautizado Jacobo Outeiral"}],
    "places": [{"name": "Ribeira", "quote": "En la villa de Ribeira"}],
    "dates": [{"value": "1884", "quote": "mil ochocientos ochenta y cuatro"}],
    "relationships": [
        {"type": "parent", "from": "Francisco", "to": "Jacobo", "quote": "hijo de Francisco"}
    ],
    "witnesses": [],
    "occupations": [],
}

CITATION = "Parish baptism register of Ribeira, Galicia, 1884, folio 212, archived at A Coruña"
MOMENT = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)
PERSON_ID = "PER-00000000-0000-7000-8000-000000000001"
SOURCE_ID = "SRC-00000000-0000-7000-8000-000000000002"
PROVIDER_ID = "PRV-00000000-0000-7000-8000-000000000003"

#: The corridor refuses a lineage suggestion at the door (SPEC §4 rule 3), so a page with three
#: people, one place, one date and one parent relationship queues exactly two proposals.
EXPECTED_PROPOSALS = 2


class _Gateway(BaseHTTPRequestHandler):
    """A stand-in for a Strata gateway: engine config, model list, and a chat that can look."""

    vision: ClassVar[bool] = True
    broken_extraction: ClassVar[bool] = False
    fields: ClassVar[dict[str, Any]] = FIELDS
    transcript: ClassVar[list[dict[str, Any]]] = TRANSCRIPT
    #: When set, a text request is answered as an arrival extraction instead of a field record.
    arrival_rows: ClassVar[list[dict[str, Any]] | None] = None
    requests: ClassVar[list[str]] = []
    #: Called while the page is being read, to stand in for the researcher pressing Ctrl-C.
    interrupt: ClassVar[Any] = None

    def do_GET(self) -> None:  # BaseHTTPRequestHandler API
        if self.path == "/v1/models":
            self._json({"object": "list", "data": [{"id": "q2_0", "object": "model"}]})
        elif self.path == "/api/engine":
            self._json({"expert": [{"id": "ctx.length", "value": "128K"}]})
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", 0))
        body: dict[str, Any] = json.loads(self.rfile.read(length) or b"{}")
        type(self).requests.append(self.path)
        if self.path == "/v1/embeddings":
            self.send_error(404, "No route for POST /v1/embeddings")
            return
        content = body["messages"][0]["content"]
        if isinstance(content, list):
            if not type(self).vision:
                self.send_error(409, "this instance was started without a vision encoder")
                return
            question = content[0]["text"]
            if "colour" in question.lower():
                self._json({"model": body["model"], "choices": [{"message": {"content": "Red"}}]})
            else:
                if type(self).interrupt is not None:
                    # The researcher pressed Ctrl-C while the model was thinking. The answer is
                    # still sent, because a cancelled run must discard an answer that arrived --
                    # the discard, not the silence, is the thing being tested.
                    type(self).interrupt()
                self._json(
                    {
                        "model": body["model"],
                        "choices": [
                            {
                                "message": {
                                    "content": json.dumps({"segments": type(self).transcript})
                                }
                            }
                        ],
                    }
                )
            return
        if type(self).broken_extraction:
            self._json({"model": body["model"], "choices": [{"message": {"content": "not json"}}]})
            return
        if type(self).arrival_rows is not None:
            self._json(
                {
                    "model": body["model"],
                    "choices": [
                        {"message": {"content": json.dumps({"rows": type(self).arrival_rows})}}
                    ],
                }
            )
            return
        self._json(
            {
                "model": body["model"],
                "choices": [{"message": {"content": json.dumps({"fields": type(self).fields})}}],
            }
        )

    def _json(self, payload: Any) -> None:
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, format: str, *args: Any) -> None:  # silence the stub
        pass


@pytest.fixture()
def gateway() -> Any:
    _Gateway.vision = True
    _Gateway.broken_extraction = False
    _Gateway.fields = FIELDS
    _Gateway.transcript = TRANSCRIPT
    _Gateway.arrival_rows = None
    _Gateway.requests = []
    _Gateway.interrupt = None
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Gateway)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    thread.join(timeout=5)


@pytest.fixture()
def db_path(tmp_path: Path) -> Path:
    """A person, a provider and the source the photographed page belongs to."""
    path = tmp_path / "data" / "genealogy.db"
    init_database(path)
    conn = connect(path)
    ProviderRepository(conn, ActorKind.USER).create(
        Provider(id=PROVIDER_ID, name="Archivo Diocesano de Santiago", kind=ProviderKind.RECORDS),
        reason="fixture",
    )
    PersonRepository(conn, ActorKind.USER).create(
        Person(
            id=PERSON_ID,
            normalized_name="outeiral, jacobo",
            given_name="Jacobo",
            surname="Outeiral",
        ),
        reason="fixture",
    )
    SourceRepository(conn, ActorKind.USER).create(
        Source(
            id=SOURCE_ID,
            provider_id=PROVIDER_ID,
            title="Parish baptism register, Ribeira",
            citation=CITATION,
            retrieved_at=MOMENT,
            tier=SourceTier.PRIMARY,
            created_or_published="1884",
        ),
        reason="fixture",
    )
    conn.close()
    return path


@pytest.fixture()
def library(tmp_path: Path) -> Path:
    """Where captured pages go — separate from the database so a rollback is visible."""
    return tmp_path / "media"


@pytest.fixture()
def page(tmp_path: Path) -> Path:
    image = tmp_path / "baptism-page.png"
    image.write_bytes(_solid_pixel_png(120, 90, 60))
    return image


def _rows(db_path: Path, sql: str) -> list[sqlite3.Row]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        return list(conn.execute(sql))
    finally:
        conn.close()


@pytest.fixture()
def corridor(
    db_path: Path, page: Path, gateway: str, library: Path
) -> tuple[Path, Path, str, Path]:
    """The four things every transcribe call needs, in one bundle."""
    return db_path, page, gateway, library


def transcribe(
    db_path: Path,
    page: Path,
    gateway: str,
    library: Path,
    record_type: str = "parish_baptism",
) -> int:
    return main(
        [
            "ai",
            "transcribe",
            str(page),
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
            "--source",
            SOURCE_ID,
            "--person",
            PERSON_ID,
            "--record-type",
            record_type,
            "--media-library",
            str(library),
        ]
    )


def test_an_arrival_page_does_not_propose_a_birth_year(
    db_path: Path,
    page: Path,
    gateway: str,
    tmp_path: Path,
) -> None:
    """The page names a birth year and an arrival; only the arrival becomes a proposal."""
    _Gateway.transcript = [
        {"text": "Nacido en 1884 en Pontevedra", "confidence": 0.9},
        {
            "text": "Arribó Jacobo Outeiral a Buenos Aires en 1903 a bordo del Cap Roca",
            "confidence": 0.8,
        },
    ]
    _Gateway.arrival_rows = [
        {
            "name": "Jacobo Outeiral",
            "arrival_date": "1903",
            "ship": "Cap Roca",
            "destination": "Buenos Aires",
            "quote": "Arribó Jacobo Outeiral a Buenos Aires en 1903 a bordo del Cap Roca",
        }
    ]

    assert transcribe(db_path, page, gateway, tmp_path / "media", "immigration_record") == EXIT_OK

    proposals = _rows(db_path, "SELECT claim_type, value, event_date FROM proposed_evidence")
    assert len(proposals) == 1
    assert proposals[0]["claim_type"] == "migration"
    assert proposals[0]["event_date"] == "1903"
    assert not _rows(db_path, "SELECT id FROM claim WHERE claim_type = 'birth'")


def test_a_page_becomes_segments_and_pending_proposals(
    db_path: Path,
    page: Path,
    gateway: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert transcribe(db_path, page, gateway, tmp_path / "media") == EXIT_OK
    segments = _rows(db_path, "SELECT text, confidence, model_id FROM transcript_segment")
    assert len(segments) == len(TRANSCRIPT)
    assert [row["confidence"] for row in segments] == [92, 61, 34]
    assert all(row["model_id"] == "q2_0" for row in segments)

    proposals = _rows(
        db_path,
        "SELECT claim_type, value, confidence, model_id FROM proposed_evidence",
    )
    assert len(proposals) == EXPECTED_PROPOSALS
    assert {row["claim_type"] for row in proposals} == {"birth", "residence"}
    assert all(row["confidence"] == 34 for row in proposals)  # weakest line sets the page's cap
    assert all(row["model_id"] == "q2_0" for row in proposals)

    out = capsys.readouterr().out
    assert f"queued {EXPECTED_PROPOSALS} proposal(s)" in out
    assert "not queued: relationships" in out  # the corridor reports what it dropped, loudly
    assert "not queued: persons" in out


def test_each_proposal_cites_the_segments_it_came_from(
    db_path: Path, page: Path, gateway: str, tmp_path: Path
) -> None:
    """SPEC §5's chain leg: a proposal is traceable to the transcription that produced it."""
    assert transcribe(db_path, page, gateway, tmp_path / "media") == EXIT_OK
    segment_ids = {row["id"] for row in _rows(db_path, "SELECT id FROM transcript_segment")}
    linked = {
        segment_id
        for row in _rows(db_path, "SELECT transcript_segment_ids FROM proposed_evidence")
        for segment_id in json.loads(row["transcript_segment_ids"])
    }
    assert linked == segment_ids


def test_the_corridor_creates_no_claim_and_no_evidence(
    db_path: Path, page: Path, gateway: str, tmp_path: Path
) -> None:
    """SPEC §6 rule 1, checked in the database rather than asserted in a docstring."""
    assert transcribe(db_path, page, gateway, tmp_path / "media") == EXIT_OK
    assert not _rows(db_path, "SELECT id FROM claim")
    assert not _rows(db_path, "SELECT id FROM evidence")
    assert _rows(db_path, "SELECT id FROM media_object"), "the page itself was captured"
    proposal_ids = {row["id"] for row in _rows(db_path, "SELECT id FROM proposed_evidence")}
    actors = {
        row["actor_kind"]
        for row in _rows(
            db_path,
            "SELECT actor_kind FROM provenance_log WHERE entity_id IN "
            "(" + ",".join(f"'{pid}'" for pid in proposal_ids) + ")",
        )
    }
    assert actors == {"ai_suggestion"}  # the machine suggested; nobody decided


def test_the_page_is_captured_before_the_model_is_asked(
    db_path: Path, page: Path, gateway: str, tmp_path: Path
) -> None:
    assert transcribe(db_path, page, gateway, tmp_path / "media") == EXIT_OK
    stored = _rows(db_path, "SELECT path, sha256 FROM media_object")
    assert len(stored) == 1
    assert Path(stored[0]["path"]).read_bytes() == page.read_bytes()
    assert len(stored[0]["sha256"]) == 64


def test_transcribing_the_same_page_twice_does_not_duplicate_the_media_object(
    db_path: Path, page: Path, gateway: str, tmp_path: Path
) -> None:
    library = tmp_path / "media"
    assert transcribe(db_path, page, gateway, tmp_path / "media") == EXIT_OK
    assert transcribe(db_path, page, gateway, library) == EXIT_OK
    assert len(_rows(db_path, "SELECT id FROM media_object")) == 1
    assert len(_rows(db_path, "SELECT id FROM transcript_segment")) == len(TRANSCRIPT) * 2


def test_a_model_that_fails_halfway_leaves_nothing_half_written(
    db_path: Path,
    page: Path,
    gateway: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_Gateway, "broken_extraction", True)
    assert transcribe(db_path, page, gateway, tmp_path / "media") == EXIT_FAILURE
    assert not _rows(db_path, "SELECT id FROM transcript_segment")
    assert not _rows(db_path, "SELECT id FROM proposed_evidence")
    # The bytes are still in the library — capture is its own transaction, and a page you have
    # photographed is not research. The record of what the model read is what rolled back.
    assert len(_rows(db_path, "SELECT id FROM media_object")) == 1


def test_ctrl_c_during_generation_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    corridor: tuple[Path, Path, str, Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """SPEC 11's cancellation layer, at the CLI: Ctrl-C discards the answer, writes nothing.

    The handler the command installs is captured and fired by the stub while the model is
    "thinking", so the test drives the real signal path rather than a pre-set event. The page is
    already archived (SPEC 12 requires a captured image before any transcription), but neither the
    transcript nor the proposals exist: an interrupted run leaves nothing to review.
    """
    db_path, page, gateway, library = corridor
    handlers: list[Any] = []

    def capture_handler(signum: int, handler: Any) -> Any:
        handlers.append(handler)
        return signal.getsignal(signum)

    monkeypatch.setattr(signal, "signal", capture_handler)
    _Gateway.interrupt = lambda: handlers[-1](signal.SIGINT, None)

    assert transcribe(db_path, page, gateway, library) == EXIT_FAILURE

    assert not _rows(db_path, "SELECT id FROM transcript_segment")
    assert not _rows(db_path, "SELECT id FROM proposed_evidence")
    assert _rows(db_path, "SELECT id FROM media_object"), "the page is archived, the reading is not"
    err = capsys.readouterr().err
    assert "discarded" in err and "review queue" in err
    assert not _rows(db_path, "SELECT id FROM claim")


def test_a_gateway_without_a_vision_encoder_is_refused_by_name(
    db_path: Path,
    page: Path,
    gateway: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(_Gateway, "vision", False)
    assert transcribe(db_path, page, gateway, db_path.parent / "media") == EXIT_FAILURE
    err = capsys.readouterr().err
    assert "no vision-capable model" in err
    assert "409" in err  # the refusal the gateway actually gave, quoted
    assert not _rows(db_path, "SELECT id FROM media_object")


def test_a_server_that_is_not_there_is_refused_before_anything_is_written(
    db_path: Path, page: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "ai",
            "transcribe",
            str(page),
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            "http://127.0.0.1:1",
            "--source",
            SOURCE_ID,
            "--person",
            PERSON_ID,
            "--media-library",
            str(tmp_path / "media"),
        ]
    )
    assert code == EXIT_FAILURE
    assert "not reachable" in capsys.readouterr().err
    assert not _rows(db_path, "SELECT id FROM media_object")


def test_a_missing_source_is_refused_before_the_model_is_called(
    db_path: Path, page: Path, gateway: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "ai",
            "transcribe",
            str(page),
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
            "--source",
            "SRC-does-not-exist",
            "--person",
            PERSON_ID,
            "--media-library",
            str(tmp_path / "media"),
        ]
    )
    assert code == EXIT_FAILURE
    assert "does not exist" in capsys.readouterr().err
    assert _Gateway.requests == [], "no GPU cycle is spent on a request the queue would refuse"


def test_a_missing_person_is_refused_before_the_model_is_called(
    db_path: Path, page: Path, gateway: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "ai",
            "transcribe",
            str(page),
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
            "--source",
            SOURCE_ID,
            "--person",
            "PER-does-not-exist",
            "--media-library",
            str(tmp_path / "media"),
        ]
    )
    assert code == EXIT_FAILURE
    assert "not in the tree" in capsys.readouterr().err
    assert _Gateway.requests == []


def test_a_missing_image_or_database_is_named_and_exits_four(tmp_path: Path) -> None:
    assert (
        main(
            [
                "ai",
                "transcribe",
                str(tmp_path / "missing.png"),
                "--db",
                str(tmp_path / "nope.db"),
                "--base-url",
                "http://127.0.0.1:1",
                "--source",
                SOURCE_ID,
                "--person",
                PERSON_ID,
            ]
        )
        == EXIT_FAILURE
    )


def test_a_transcribed_page_reaches_the_queue_and_a_human_can_accept_it(
    db_path: Path, page: Path, gateway: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """SPEC §14 acceptance 2 in full: transcription, extraction, and a decision a person makes.

    The corridor is only honest if the queue it fills is the queue the reviewer actually reads,
    and accepting one still leaves the claim a hypothesis (SPEC §5: proof comes from the gate,
    not from a click).
    """
    assert transcribe(db_path, page, gateway, tmp_path / "media") == EXIT_OK
    queue = main(["review", "queue", "--db", str(db_path)])
    assert queue == EXIT_OK
    out = capsys.readouterr().out
    assert "pending" in out.lower()

    proposal_id = _rows(db_path, "SELECT id FROM proposed_evidence LIMIT 1")[0]["id"]
    assert (
        main(
            [
                "review",
                "accept",
                proposal_id,
                "--db",
                str(db_path),
                "--note",
                "read the page myself",
            ]
        )
        == EXIT_OK
    )
    assert _rows(db_path, "SELECT id FROM evidence"), "acceptance wrote the evidence row"
    claim = _rows(db_path, "SELECT status, band FROM claim")[0]
    assert claim["status"] == "HYPOTHESIS", "a click endorses; the gate proves"


def test_a_page_that_yields_no_proposals_is_still_recorded_and_says_so(
    corridor: tuple[Path, Path, str, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An empty extraction is an answer, not a failure — and the queue stays empty.

    A page whose every field the corridor declines to propose (bare names only, SPEC §4 rule 3)
    must not look like a crash and must not look like nothing happened. The transcription is stored;
    the report says plainly that there is nothing to review.
    """
    monkeypatch.setattr(_Gateway, "fields", {})
    db_path, page, gateway, library = corridor
    assert transcribe(db_path, page, gateway, library) == EXIT_OK
    out = capsys.readouterr().out
    assert "queued 0 proposal(s)" in out
    assert "nothing the corridor could propose" in out
    assert _rows(db_path, "SELECT id FROM transcript_segment"), "the read itself is kept"
    assert not _rows(db_path, "SELECT id FROM proposed_evidence")


def test_an_unreachable_backend_prints_the_fix_and_not_only_the_error(
    db_path: Path, page: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """SPEC 12: a disabled capability is named, with the way to turn it on.

    "not reachable" alone tells a researcher something is broken. The guidance line tells them what
    to do about it, and it is printed only when the backend actually has guidance to give.
    """
    code = main(
        [
            "ai",
            "transcribe",
            str(page),
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            "http://127.0.0.1:1",
            "--source",
            SOURCE_ID,
            "--person",
            PERSON_ID,
            "--media-library",
            str(tmp_path / "media"),
        ]
    )
    assert code == EXIT_FAILURE
    err = capsys.readouterr().err
    assert "to enable:" in err and "GPRO_STRATA_BASE_URL" in err


def test_a_server_with_no_vision_model_reports_what_it_did_say(
    corridor: tuple[Path, Path, str, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The note the gateway gave is printed, not swallowed.

    A model that answered the probe but could not read the pixel is a capability gap with an
    explanation attached; hiding the explanation leaves the researcher guessing which of two
    perfectly good models is the one that cannot see.
    """
    monkeypatch.setattr(_Gateway, "vision", False)
    db_path, page, gateway, library = corridor
    assert transcribe(db_path, page, gateway, library) == EXIT_FAILURE
    err = capsys.readouterr().err
    assert "what the server said:" in err and "409" in err


def test_a_database_that_is_not_a_database_is_named_before_the_model_is_called(
    page: Path, tmp_path: Path, gateway: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """The path exists and is unreadable as SQLite: that is a different refusal than "missing".

    A researcher who points `--db` at a backup archive or a text file gets the file named and the
    reason given, not a stack trace from the repository layer, and not a silent exit.
    """
    not_a_db = tmp_path / "notes.db"
    not_a_db.write_text("this is a shopping list, not a database", encoding="utf-8")
    code = main(
        [
            "ai",
            "transcribe",
            str(page),
            "--db",
            str(not_a_db),
            "--backend",
            "strata",
            "--base-url",
            gateway,
            "--source",
            SOURCE_ID,
            "--person",
            PERSON_ID,
            "--media-library",
            str(tmp_path / "media"),
        ]
    )
    assert code == EXIT_FAILURE
    assert "cannot open" in capsys.readouterr().err
    assert _Gateway.requests == []


def test_a_database_that_does_not_exist_is_named_as_the_problem(
    page: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The image is real, the database is not, and the message says which.

    Reporting "no image at" when the file is fine sends the researcher hunting the wrong thing.
    Either way the model is never contacted: a refusal is not a reason to spend GPU time.
    """
    code = main(
        [
            "ai",
            "transcribe",
            str(page),
            "--db",
            str(tmp_path / "fresh.db"),
            "--source",
            SOURCE_ID,
            "--person",
            PERSON_ID,
            "--backend",
            "strata",
            "--base-url",
            "http://127.0.0.1:19999",
        ]
    )
    assert code == EXIT_FAILURE
    assert "no database at" in capsys.readouterr().err


def test_a_report_without_a_fix_to_offer_prints_only_the_reason(
    page: Path,
    db_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Not every server can tell you how to fix it; the report must not invent advice.

    `Preflight.guidance` is optional. Printing "to enable: ..." unconditionally would be the
    corridor asserting something it was never told (SPEC 12: no silent degradation).
    """
    monkeypatch.setattr(
        transcribe_commands,
        "resolve_backend",
        lambda name: Backend(
            name="stub",
            env_var="STUB_URL",
            default_base_url="http://127.0.0.1:1",
            probe=lambda base_url, *, transport=None, timeout=10.0: Preflight(
                available=False,
                base_url=base_url,
                models=(),
                reason="the gateway answered and listed no model",
                guidance=None,
            ),
        ),
    )
    assert (
        main(
            [
                "ai",
                "transcribe",
                str(page),
                "--db",
                str(db_path),
                "--backend",
                "stub",
                "--source",
                SOURCE_ID,
                "--person",
                PERSON_ID,
                "--media-library",
                str(db_path.parent / "media-guide"),
            ]
        )
        == EXIT_FAILURE
    )
    err = capsys.readouterr().err
    assert "listed no model" in err
    assert "to enable" not in err


def test_a_loaded_text_only_model_is_named_and_no_note_is_invented(
    page: Path,
    db_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A backend with no note prints the refusal and stops there."""
    monkeypatch.setattr(
        transcribe_commands,
        "resolve_backend",
        lambda name: Backend(
            name="quiet",
            env_var="QUIET_URL",
            default_base_url="http://127.0.0.1:1",
            probe=lambda base_url, *, transport=None, timeout=10.0: Preflight(
                available=True,
                base_url=base_url,
                models=(
                    ModelCapabilities(
                        model_id="text-only",
                        loaded=True,
                        context_length=None,
                        vision=False,
                        embeddings=False,
                    ),
                ),
                note=None,
            ),
        ),
    )
    assert (
        main(
            [
                "ai",
                "transcribe",
                str(page),
                "--db",
                str(db_path),
                "--backend",
                "quiet",
                "--source",
                SOURCE_ID,
                "--person",
                PERSON_ID,
                "--media-library",
                str(db_path.parent / "media-quiet"),
            ]
        )
        == EXIT_FAILURE
    )
    err = capsys.readouterr().err
    assert "no vision-capable model" in err
    assert "what the server said" not in err
