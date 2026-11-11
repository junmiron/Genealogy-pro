"""`gpro ai draft`: SPEC §1 story 6's proof argument, with SPEC §6's rules enforced end to end.

The model is a stub, so what is tested is not the prose quality. It is the corridor around the
prose: the draft is built from the same deterministic chain the CLI and the API show, the
database is opened read-only so a draft can never become a research row, the verdict in the
header is the gate's sentence rather than the model's, and a draft that cites something the
package never supplied is refused whole — before anything is written or saved.
"""

from __future__ import annotations

import json
import re
import signal
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest

from genealogy_pro.ai.backends import Backend, Preflight
from genealogy_pro.ai.lmstudio import ModelCapabilities
from genealogy_pro.app import draft_commands
from genealogy_pro.app.cli import EXIT_FAILURE, EXIT_OK, main
from genealogy_pro.domain.entities import Claim, Evidence
from genealogy_pro.domain.enums import ClaimStatus, ClaimType, EvidenceType, SourceTier
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import ClaimRepository, EvidenceRepository
from tests.integration.test_chain_read import (
    MOMENT,
    _extract,
    _person,
    _provider,
    _record,
    build_conclusion,
)

#: Prose the stub "writes". Every identifier and year in it is one the stub read out of the
#: evidence block it was sent, so the guard has nothing to object to.
PROSE = (
    "Two documents name the child. The parish register of Santiago gives the baptism, and the "
    "civil index of A Coruña gives the birth in 1884; both are quoted above with their folio and "
    "entry numbers, so each claim can be re-checked at the archive."
)

#: A draft that cites an evidence row the chain never handed it. Real-looking, and invented.
INVENTED = "EVI-11111111-1111-1111-1111-111111111111"
CLAIMS_PROOF = (
    "The notebook alone settles it: the parentage is proven, and no further source is needed."
)


class _Gateway(BaseHTTPRequestHandler):
    """A stand-in model server: a model list, an engine config, and a chat that writes prose."""

    draft: ClassVar[str] = PROSE
    embeddings_only: ClassVar[bool] = False
    cut_off: ClassVar[bool] = False
    context: ClassVar[str] = "128K"
    requests: ClassVar[list[str]] = []
    prompts: ClassVar[list[str]] = []
    models: ClassVar[list[str]] = ["q2_0"]
    usage: ClassVar[Any] = {"prompt_tokens": 1210, "completion_tokens": 188}
    #: Called while the draft is being generated, standing in for the researcher pressing Ctrl-C.
    interrupt: ClassVar[Any] = None

    def do_GET(self) -> None:  # BaseHTTPRequestHandler API
        if self.path == "/v1/models":
            self._json(
                {
                    "object": "list",
                    "data": [{"id": m, "object": "model"} for m in type(self).models],
                }
            )
        elif self.path == "/api/engine":
            self._json({"expert": [{"id": "ctx.length", "value": type(self).context}]})
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", 0))
        body: dict[str, Any] = json.loads(self.rfile.read(length) or b"{}")
        type(self).requests.append(self.path)
        if self.path == "/v1/embeddings":
            if type(self).embeddings_only:
                self._json({"data": [{"embedding": [0.1, 0.2]}]})
            else:
                self.send_error(404, "No route for POST /v1/embeddings")
            return
        prompt = str(body["messages"][0]["content"])
        type(self).prompts.append(prompt)
        if type(self).interrupt is not None:
            # The interrupt arrives before the answer is sent: the run is stopped at the moment
            # the model is thinking, which is when a researcher actually reaches for Ctrl-C.
            type(self).interrupt()
        choice: dict[str, Any] = {
            "index": 0,
            "message": {"role": "assistant", "content": type(self).draft},
        }
        if type(self).cut_off:
            choice["finish_reason"] = "length"
        payload: dict[str, Any] = {"model": body["model"], "choices": [choice]}
        if type(self).usage is not None:
            payload["usage"] = type(self).usage
        self._json(payload)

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
    _Gateway.draft = PROSE
    _Gateway.embeddings_only = False
    _Gateway.cut_off = False
    _Gateway.context = "128K"
    _Gateway.models = ["q2_0"]
    _Gateway.usage = {"prompt_tokens": 1210, "completion_tokens": 188}
    _Gateway.interrupt = None
    _Gateway.requests = []
    _Gateway.prompts = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Gateway)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    thread.join(timeout=5)


def _counts(db_path: Path) -> dict[str, int]:
    conn = sqlite3.connect(db_path)
    try:
        return {
            table: int(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
            for table in (
                "claim",
                "evidence",
                "proposed_evidence",
                "transcript_segment",
                "provenance_log",
            )
        }
    finally:
        conn.close()


def run(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, str, str]:
    try:
        code = main(argv)
    except SystemExit as exc:
        code = 2 if exc.code is None else int(exc.code)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.fixture()
def proven_claim(tmp_path: Path) -> tuple[str, Path]:
    """A parentage with two documents, a scan and its transcription: the chain a draft reads."""
    db_path = tmp_path / "family.db"
    init_database(db_path)
    conn = connect(db_path)
    claim_id = build_conclusion(conn).claim_id
    conn.close()
    return claim_id, db_path


@pytest.fixture()
def shaky_claim(tmp_path: Path) -> tuple[str, Path]:
    """A conclusion resting only on family memory: the gate cannot call it proven (SPEC §5)."""
    db_path = tmp_path / "memory.db"
    init_database(db_path)
    conn = connect(db_path)
    provider = _provider(conn, "Grandmother's notebook")
    source = _record(conn, provider, "Notebook kept by Rosa Outeiro", SourceTier.ORAL_HISTORY)
    subject = _person(conn, "Outeiro, Aurora")
    memory_id = new_id(IdPrefix.EVIDENCE)
    EvidenceRepository(conn).create(
        Evidence(
            id=memory_id,
            source_id=source,
            evidence_type=EvidenceType.PARENT_RELATIONSHIP,
            extracted_text="Aurora was Jacinto's daughter, everyone in the family said",
            created_at=MOMENT,
            confidence=None,
            transcript_segment_ids=(),
        ),
        reason="fixture",
    )
    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(conn).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=subject,
            status=ClaimStatus.HYPOTHESIS,
            event_date=None,
        ),
        (memory_id,),
        reason="fixture",
    )
    conn.close()
    return claim_id, db_path


@pytest.fixture()
def crowded_claim(tmp_path: Path) -> tuple[str, Path]:
    """A conclusion with more evidence than a small model can carry in one window."""
    db_path = tmp_path / "crowded.db"
    init_database(db_path)
    conn = connect(db_path)
    claim = build_conclusion(conn)
    provider = _provider(conn, "Parish of A Coruña")
    register = _record(conn, provider, "Second parish register of A Coruña", SourceTier.PRIMARY)
    extra = (
        "Aurora Outeiro, baptized in the parish of A Coruña, daughter of Jacinto Outeiro and "
        "Maria Fernanda, in the entry that the vicar wrote in the margin of the same folio",
        "the marriage of Jacinto Outeiro and Maria Fernanda, witnesses named in full, the entry "
        "copied by the parish clerk into the index that survives in the diocesan archive today",
        "the death record of Jacinto Outeiro, which names his wife and his children, and states "
        "the age at death in the hand of the priest who buried him in the churchyard of the parish",
    )
    for text in extra:
        evidence_id = _extract(conn, register, text)
        ClaimRepository(conn).add_support(claim.claim_id, evidence_id, reason="more evidence")
    conn.close()
    return claim.claim_id, db_path


def test_ctrl_c_during_drafting_prints_and_saves_nothing(
    proven_claim: tuple[str, Path],
    gateway: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """SPEC 11's cancellation clause at the CLI: Ctrl-C mid-generation writes nothing.

    The handler the command installs is captured and fired by the stub, so this drives the real
    signal path rather than setting an event the command never saw. A half-written proof argument
    is the worst possible output: it reads like an argument. Nothing is printed, and the file the
    researcher asked for is never created.
    """
    claim_id, db_path = proven_claim
    out = tmp_path / "argument.md"
    handlers: list[Any] = []

    def capture_handler(signum: int, handler: Any) -> Any:
        handlers.append(handler)
        return signal.getsignal(signum)

    monkeypatch.setattr(signal, "signal", capture_handler)
    _Gateway.interrupt = lambda: handlers[-1](signal.SIGINT, None)

    code, out_text, err_text = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--base-url",
            gateway,
            "--out",
            str(out),
            "--backend",
            "strata",
        ],
    )

    assert code == EXIT_FAILURE
    assert out_text == "", "an interrupted draft prints no prose"
    assert "discarded" in err_text
    assert not out.exists(), "the file the researcher asked for was never created"
    assert _counts(db_path)["claim"] >= 1, "drafting never touches the research rows it read"
    assert not _counts(db_path)["proposed_evidence"]


def test_the_draft_is_written_from_the_chain_the_researcher_can_see(
    proven_claim, gateway, capsys
) -> None:
    claim_id, db_path = proven_claim

    code, out, err = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
        ],
    )

    assert code == EXIT_OK, err
    assert "# Proof argument for claim" in out
    assert "Verdict: proven" in out, "the header states the gate's verdict, not the model's opinion"
    assert "Model: q2_0" in out
    assert "Two documents name the child." in out
    drafted = _Gateway.prompts[-1]
    assert drafted.startswith("You are writing a proof argument")
    assert "Aurora, fillo de Jacinto Outeiro" in drafted, "the model is shown the extract"
    assert "Tokens: 1210 in, 188 out" in out


def test_the_draft_never_becomes_a_research_row(proven_claim, gateway, capsys) -> None:
    """SPEC 6 rule 1: model output stops at prose. It does not enter the database."""
    claim_id, db_path = proven_claim
    before = _counts(db_path)

    code, _out, _err = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
        ],
    )

    assert code == EXIT_OK
    assert _counts(db_path) == before, "drafting wrote nothing"
    assert _counts(db_path)["proposed_evidence"] == 0


def test_a_saved_draft_is_the_same_text_the_researcher_read(
    proven_claim, gateway, capsys, tmp_path
) -> None:
    claim_id, db_path = proven_claim
    out_file = tmp_path / "notes" / "argument.md"

    code, out, err = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
            "--out",
            str(out_file),
        ],
    )

    assert code == EXIT_OK, err
    printed = out.splitlines()[:-1]  # the last line is the 'saved to' note, not part of the draft
    assert out_file.read_text(encoding="utf-8").splitlines() == printed
    assert f"saved to {out_file}" in out


def test_a_draft_about_a_living_person_sends_the_model_no_personal_detail(
    gateway, capsys, tmp_path
) -> None:
    """AD-13 has to reach the request body, not just the file on the desk.

    `gpro ai draft` is an export surface twice over: it writes a file a researcher may email, and it
    POSTs the evidence package to a model server that may be remote. Redacting only the writer would
    leave the quotation travelling out through the prompt, which is the same leak with a different
    exit.
    """
    db_path = tmp_path / "living.db"
    init_database(db_path)
    conn = connect(db_path)
    conclusion = build_conclusion(conn)
    conn.execute("UPDATE person SET living = 'yes' WHERE id = ?", (conclusion.child,))
    conn.commit()
    conn.close()

    out_file = tmp_path / "argument.md"
    code, _, err = run(
        capsys,
        [
            "ai",
            "draft",
            conclusion.claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
            "--out",
            str(out_file),
        ],
    )
    assert code == EXIT_OK, err

    #: prompts[0] is the vision probe that proves the backend can see; the draft is the real ask.
    prompt = _Gateway.prompts[-1]
    assert "fillo de Jacinto" not in prompt, "the verbatim extract left the machine"
    assert "nacida el 3 de enero" not in prompt
    assert "Quotation withheld" in prompt, "the package says why the quote is not there"
    assert "Parish register of Santiago" in prompt, (
        "the source is still named, so it can be checked"
    )

    saved = out_file.read_text(encoding="utf-8")
    assert "fillo de Jacinto" not in saved


def test_a_draft_the_filesystem_refuses_to_write_reports_the_path(
    proven_claim, gateway, capsys, tmp_path
) -> None:
    """`--out` aimed at a directory is a mistake the researcher makes; it must not read as success.

    The draft was produced and printed, so the only failure left is the save. Saying "saved to"
    while writing nothing would be the worst outcome: the researcher goes looking for a file that
    is not there.
    """
    claim_id, db_path = proven_claim
    directory = tmp_path / "drafts"
    directory.mkdir()

    code, out, err = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
            "--out",
            str(directory),
        ],
    )

    assert code == EXIT_FAILURE
    assert "could not write" in err
    assert str(directory) in err
    assert "saved to" not in out


def test_a_draft_citing_an_identifier_the_package_never_supplied_is_refused_whole(
    proven_claim, gateway, capsys, tmp_path
) -> None:
    """SPEC 6 rule 2: a fluent paragraph with an invented citation is not a draft worth reading."""
    claim_id, db_path = proven_claim
    _Gateway.draft = f"The register and {INVENTED} both name the child, so 1884 stands."
    out_file = tmp_path / "should_not_exist.md"

    code, _out, err = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
            "--out",
            str(out_file),
        ],
    )

    assert code == EXIT_FAILURE
    assert INVENTED in err and "does not contain" in err
    assert not out_file.exists(), "a refused draft is never saved"
    assert _counts(db_path)["proposed_evidence"] == 0


def test_a_draft_that_calls_an_unproven_conclusion_proven_is_refused(
    shaky_claim, gateway, capsys
) -> None:
    """SPEC 5: the word 'proven' belongs to the gate. Prose cannot earn it."""
    claim_id, db_path = shaky_claim
    _Gateway.draft = CLAIMS_PROOF

    code, _out, err = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
        ],
    )

    assert code == EXIT_FAILURE
    assert "the gate says" in err
    assert "proven" not in err.split("the draft says")[0]


def test_a_draft_cut_at_the_response_ceiling_is_not_presented_as_an_argument(
    proven_claim, gateway, capsys
) -> None:
    claim_id, db_path = proven_claim
    _Gateway.cut_off = True
    _Gateway.draft = "Two documents name the child, and the model ran out of room mid"

    code, _out, err = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
        ],
    )

    assert code == EXIT_FAILURE
    assert "cut at the" in err


def test_a_server_with_only_an_embedding_model_says_so_instead_of_drafting(
    proven_claim, gateway, capsys
) -> None:
    """SPEC 6 rule 6: when the capability is not there, it is visibly not there."""
    claim_id, db_path = proven_claim
    _Gateway.embeddings_only = True

    code, _out, err = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
        ],
    )

    assert code == EXIT_FAILURE
    assert "no chat model loaded" in err


def test_a_conclusion_that_does_not_exist_is_named_before_the_model_is_asked(
    tmp_path, gateway, capsys
) -> None:
    db_path = tmp_path / "empty.db"
    init_database(db_path)

    code, _out, err = run(
        capsys,
        [
            "ai",
            "draft",
            "CLM-00000000-0000-7000-8000-0000000000FF",
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
        ],
    )

    assert code == EXIT_FAILURE
    assert "no live conclusion" in err
    assert _Gateway.requests == [], "the database was checked before a token was spent"


def test_a_missing_database_is_named_and_the_model_is_never_contacted(
    tmp_path, gateway, capsys
) -> None:
    code, _out, err = run(
        capsys,
        [
            "ai",
            "draft",
            "CLM-00000000-0000-7000-8000-0000000000FF",
            "--db",
            str(tmp_path / "nope.db"),
            "--backend",
            "strata",
            "--base-url",
            gateway,
        ],
    )

    assert code == EXIT_FAILURE
    assert "no database at" in err
    assert _Gateway.requests == []


def test_an_unreachable_model_server_is_reported_not_raised(proven_claim, capsys) -> None:
    """SPEC 14 acceptance 7: AI is optional, so a closed server is a sentence, not a crash."""
    claim_id, db_path = proven_claim

    code, _out, err = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            "http://127.0.0.1:9",
        ],
    )

    assert code == EXIT_FAILURE
    assert "not reachable" in err
    assert "to enable" in err


def test_the_report_never_prints_a_percentage(proven_claim, gateway, capsys) -> None:
    """SPEC 5: confidence is not a proof score, and the draft report does not dress it as one."""
    claim_id, db_path = proven_claim

    code, out, _err = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
        ],
    )

    assert code == EXIT_OK
    assert "%" not in out


def test_a_small_window_drafts_from_what_fits_and_names_what_did_not(
    crowded_claim, gateway, capsys
) -> None:
    """SPEC 6 rule 4: truncation is explicit, and the header reports it."""
    claim_id, db_path = crowded_claim
    _Gateway.context = 512  # 512 total, 128 reserved for the answer, 384 for the evidence
    _Gateway.draft = (
        "Several documents name the child and the parent, quoted above. The header of this report "
        "lists the legs the window could not carry, so the reader knows what was not read."
    )

    code, out, err = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
        ],
    )

    assert code == EXIT_OK, err
    assert "Not shown to the model" in out
    assert "leg(s) beyond the token budget" in out


def test_a_draft_citing_a_leg_the_window_dropped_is_refused(crowded_claim, gateway, capsys) -> None:
    """A real identifier the model was never shown is still an invented citation (SPEC 6 rule 2)."""
    claim_id, db_path = crowded_claim
    _Gateway.context = 512
    _Gateway.draft = "The documents quoted here name the child and the parent."
    code, out, err = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
        ],
    )
    assert code == EXIT_OK, err
    dropped = out.split("beyond the token budget):", 1)[1]
    invented = next(
        token for token in dropped.split(", ") if re.fullmatch(r"[A-Z]{3}-[0-9a-f-]{36}", token)
    )

    _Gateway.draft = f"{invented} is the strongest of the extracts."
    code, _out, err = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
        ],
    )
    assert code == EXIT_FAILURE
    assert invented in err and "does not contain" in err


def test_a_backend_with_no_fix_to_offer_prints_only_the_reason(
    proven_claim, monkeypatch, capsys
) -> None:
    """SPEC 12: a disabled capability is named, but advice is not invented.

    `Preflight.guidance` is optional. A backend that is unreachable and has nothing to suggest
    must still say why it is unreachable, and must not print a "to enable" line the researcher
    never asked for.
    """
    claim_id, db_path = proven_claim
    monkeypatch.setattr(
        draft_commands,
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

    code, _out, err = run(
        capsys,
        ["ai", "draft", claim_id, "--db", str(db_path), "--backend", "stub"],
    )

    assert code == EXIT_FAILURE
    assert "not reachable" in err and "no model" in err
    assert "to enable" not in err, "the corridor invented advice it was never given"


def test_a_server_with_no_chat_model_names_what_it_actually_said(
    proven_claim, monkeypatch, capsys
) -> None:
    """SPEC 6 rule 6: the reason a draft cannot run is the server's own sentence, not a guess."""
    claim_id, db_path = proven_claim
    monkeypatch.setattr(
        draft_commands,
        "resolve_backend",
        lambda name: Backend(
            name="quiet",
            env_var="QUIET_URL",
            default_base_url="http://127.0.0.1:1",
            probe=lambda base_url, *, transport=None, timeout=10.0: Preflight(
                available=True,
                base_url=base_url,
                models=(),
                note="the gateway is reachable but no model is loaded",
            ),
        ),
    )

    code, _out, err = run(
        capsys,
        ["ai", "draft", claim_id, "--db", str(db_path), "--backend", "quiet"],
    )

    assert code == EXIT_FAILURE
    assert "no chat model loaded" in err
    assert "what the server said: the gateway is reachable but no model is loaded" in err


def test_a_loaded_embedding_model_is_named_when_it_cannot_chat(
    proven_claim, monkeypatch, capsys
) -> None:
    """SPEC 6 rule 6: "no chat model" names the models that *are* there.

    A researcher who loaded an embedding model needs to see that name. A report that says
    "loaded: nothing" sends them hunting for a server that is already running, and the probe
    knows the difference: it saw the model, it only could not make it write prose.
    """
    claim_id, db_path = proven_claim
    monkeypatch.setattr(
        draft_commands,
        "resolve_backend",
        lambda name: Backend(
            name="embedder",
            env_var="EMBEDDER_URL",
            default_base_url="http://127.0.0.1:1",
            probe=lambda base_url, *, transport=None, timeout=10.0: Preflight(
                available=True,
                base_url=base_url,
                models=(
                    ModelCapabilities(
                        model_id="embed-large",
                        loaded=True,
                        context_length=8192,
                        vision=False,
                        embeddings=True,
                    ),
                ),
            ),
        ),
    )

    code, _out, err = run(
        capsys,
        ["ai", "draft", claim_id, "--db", str(db_path), "--backend", "embedder"],
    )

    assert code == EXIT_FAILURE
    assert "no chat model loaded (loaded: embed-large)" in err
    assert "nothing" not in err, "the report did not invent an empty server"


def test_a_server_that_reports_no_token_usage_says_so_rather_than_printing_zero(
    proven_claim, gateway, capsys
) -> None:
    """SPEC 4: a number the server never gave is not reported as a number it gave.

    The gateway omits `usage` entirely here. Printing "Tokens: 0 in, 0 out" would present an
    unknown as a measurement, so the line is simply absent.
    """
    claim_id, db_path = proven_claim
    _Gateway.usage = None

    code, out, err = run(
        capsys,
        [
            "ai",
            "draft",
            claim_id,
            "--db",
            str(db_path),
            "--backend",
            "strata",
            "--base-url",
            gateway,
        ],
    )

    assert code == EXIT_OK, err
    assert "Tokens:" not in out, "a count the server never returned was printed as one"
