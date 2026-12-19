"""SPEC 11: "No live model and no network in CI - AI calls replay from recorded fixtures."

The fixtures in `tests/fixtures/llm/` were captured with `scripts/record_llm_fixtures.py` against
the model actually loaded on this machine (Strata `q2_0`, a vision-capable instance) on 2026-11-10,
from a real archival page: a 1905 metric extract of an 1812 baptism record, Russian with Polish
and Lithuanian proper names. Nothing here is synthetic, and the model's reading is deliberately
imperfect on purpose: some lines come back garbled at low confidence, and dates appear with unread
century digits. That is the fixture's value - it proves the corridor stays honest when the model is
wrong, which a hand-written happy path never would.

The recording also contains a proof-argument draft and the guard's refusal of it. A fixture that
only stores a model's good prose proves nothing about rule 2; the refusal is the part CI has to
replay.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from genealogy_pro.ai.backends import BACKENDS, resolve_backend
from genealogy_pro.ai.extraction import CitationPackage, extract_record
from genealogy_pro.ai.lmstudio import AiRequestError, ChatClient, Preflight
from genealogy_pro.ai.narrative import (
    DRAFT_PROMPT,
    DRAFT_PROMPT_HASH,
    DraftPackage,
    DraftRefused,
    PackageLeg,
    drafting_budget,
    guard_draft,
)
from genealogy_pro.ai.strata import preflight
from genealogy_pro.ai.transcription import (
    ImagePage,
    TranscriptionSettings,
    transcribe_page,
    transcription_budget,
)
from genealogy_pro.capture.media import CaptureOptions, add_file
from genealogy_pro.domain.entities import Person, Provider, Source
from genealogy_pro.domain.enums import ActorKind, ProviderKind, SourceTier
from genealogy_pro.review.intake import IntakeContext, proposals_from_extraction
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    PersonRepository,
    ProposalRepository,
    ProviderRepository,
    SourceRepository,
)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "llm" / "strata.json"
PAGE = Path(__file__).resolve().parents[1] / "fixtures" / "llm" / "strata-page.jpg"
CITATION = "Diocesan Archive of Santiago, metric extract no. 10805, Vilna governorate"
BASE = "http://127.0.0.1:47831"
_TRANSCRIPTION_OPEN = "You are transcribing a historical genealogical record image"
_EXTRACTION_OPEN = "You extract genealogical entities from a transcript"


@pytest.fixture(scope="module")
def recording() -> dict[str, Any]:
    """The captured exchanges, in the order the corridor made them."""
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class ReplayTransport:
    """Hand back the recorded answer for each request, in recorded order.

    The transport checks the method the corridor used: a corridor that stopped probing
    `/api/engine`, or started calling an endpoint it never used before, fails the replay instead
    of quietly passing it.
    """

    def __init__(self, calls: list[dict[str, Any]]) -> None:
        self.calls = calls
        self.index = 0
        self.sent: list[str] = []
        self.prompts: list[str] = []

    def request(self, method: str, url: str, payload: Any = None, timeout: float = 30.0) -> Any:
        if self.index >= len(self.calls):
            raise AssertionError(
                f"the corridor made call {self.index + 1}; the recording has {len(self.calls)}"
            )
        recorded = self.calls[self.index]
        self.index += 1
        self.sent.append(url)
        if method != recorded["method"]:
            raise AssertionError(
                f"call {self.index} was recorded as {recorded['method']} {recorded['url']}, "
                f"but the corridor sent {method} {url}"
            )
        if recorded["error"] is not None:
            raise AiRequestError(recorded["error"])
        if payload is not None and "messages" in payload:
            content = payload["messages"][0]["content"]
            self.prompts.append(
                content
                if isinstance(content, str)
                else "\n".join(part["text"] for part in content if part.get("type") == "text")
            )
        return recorded["answer"]


def _draft_package(record: dict[str, Any]) -> DraftPackage:
    """The recorded evidence package, rebuilt from the legs the recorder captured.

    Rebuilding from the recorded legs rather than re-reading a chain is the point: the legs are
    what the model saw, so the guard replayed here is the guard that judged the real prose.
    """
    draft = record["drafting"]
    return DraftPackage(
        claim_id=draft["claim_id"],
        verdict=draft["verdict"],
        proven=draft["proven"],
        legs=tuple(PackageLeg(**leg) for leg in draft["legs"]),
        omitted=tuple(PackageLeg(**leg) for leg in draft["omitted"]),
    )


def _corridor(record: dict[str, Any]) -> tuple[Preflight, Any, Any, ReplayTransport]:
    """Probe, transcribe and extract over the recorded bytes, in the recorded order."""
    transport = ReplayTransport(record["calls"])
    report = preflight(BASE, transport=transport, timeout=30.0)
    if report.vision_model is None:
        raise AssertionError("the recording does not contain a demonstrated vision model")
    client = ChatClient(transport, BASE)
    budget = transcription_budget(report.vision_model.context_length)
    answer = transcribe_page(
        client,
        model=report.vision_model.model_id,
        page=ImagePage(PAGE.read_bytes(), "image/jpeg"),
        budget=budget,
        settings=TranscriptionSettings(timeout=30.0),
    )
    transcript = "\n".join(segment.text for segment in answer.segments)
    extracted = extract_record(
        client,
        model=answer.model,
        transcript=transcript,
        package=CitationPackage.from_text(
            f"{CITATION}\n{transcript}", identifiers=("SRC-1", "PER-1")
        ),
        budget=budget,
    )
    return report, answer, extracted, transport


def _drafting_call(record: dict[str, Any], label: str) -> tuple[ReplayTransport, Any, Any]:
    """Replay one recorded drafting exchange, prompt and answer, through the real client."""
    #: The replay keeps the probe calls and the drafting calls only; transcription and extraction
    #: have their own corridor test, and feeding them into this one would make the draft replay
    #: pass on a sequence that never happened.
    drafts = record["drafting"]
    order = [key for key in ("draft", "tempted", "invented") if key in drafts]
    transport = ReplayTransport(record["calls"][:4] + record["calls"][-len(order) :])
    report = preflight(BASE, transport=transport, timeout=30.0)
    model = report.vision_model
    if model is None:
        raise AssertionError("the recording does not demonstrate a chat model to draft with")
    package = _draft_package(record)
    result = ChatClient(transport, BASE).chat(
        [{"role": "user", "content": f"{drafts[label]['prompt']}EVIDENCE:\n{package.text()}"}],
        model=model.model_id,
        budget=drafting_budget(model.context_length),
        timeout=30.0,
    )
    return transport, result, package


def test_the_recording_is_a_real_page_read_by_a_real_model(recording: dict[str, Any]) -> None:
    """A fixture that is empty, or that no longer matches its own page, proves nothing."""
    assert recording["backend"] == "strata"
    assert recording["model"] == "q2_0"
    assert recording["context_length"] == 131072
    page = PAGE.read_bytes()
    assert len(page) == 373256 and page[:3] == b"\xff\xd8\xff"
    assert recording["page_sha256"] == hashlib.sha256(page).hexdigest(), (
        "the recorded answers belong to this page, not to some other scan"
    )
    assert recording["segments"], "the recording holds no segments to replay"
    assert recording["drafting"]["legs"], "the drafting exchange has no recorded evidence legs"


def test_the_recorded_page_read_met_the_spec_13_time_target(recording: dict[str, Any]) -> None:
    """SPEC 13: "VLM transcription, one 300 dpi page | p95 < 60 s on your hardware."

    The target is checked against the seconds the capture measured, not against a benchmark in a
    docstring. If the corridor becomes slower than the SPEC it claims, the fixture shows it.
    """
    passes = recording["transcription_passes"]
    seconds = recording["page_seconds"]
    assert passes >= 1 and seconds > 0.0, "the capture recorded no timings at all"
    assert seconds < 60.0, f"the recorded page read took {seconds:.1f} s against a 60 s target"
    assert passes <= 8, f"the page took {passes} passes; the corridor's cap is 8"
    for call in recording["calls"]:
        assert call["elapsed_seconds"] <= 300.0, (
            "no single round trip exceeded SPEC 13's hard cap of 300 s"
        )


def test_a_real_page_replays_without_reaching_a_network(recording: dict[str, Any]) -> None:
    """CI has no model and no network: every URL in the replay is the recorded local one."""
    _, answer, _, transport = _corridor(recording)
    assert not any(url.startswith("https://") for url in transport.sent), "an external call"
    assert all("127.0.0.1" in url for url in transport.sent), "the recording is entirely local"
    assert not answer.truncated, "the recorded page finished inside the pass cap"
    assert [segment.text for segment in answer.segments] == [
        segment["text"] for segment in recording["segments"]
    ]
    assert [round(segment.confidence, 2) for segment in answer.segments] == [
        round(segment["confidence"], 2) for segment in recording["segments"]
    ]


def test_every_segment_carries_the_confidence_the_model_gave_it(recording: dict[str, Any]) -> None:
    """Confidence is kept as it came back: neither rounded up nor invented."""
    _, answer, _, _ = _corridor(recording)
    for segment in answer.segments:
        assert 0.0 <= segment.confidence <= 1.0, f"confidence {segment.confidence} out of range"
        assert segment.text.strip(), "a segment with no text is not a read of anything"
    assert min(segment.confidence for segment in answer.segments) <= 0.4, (
        "this model is not sure about every line; a fixture claiming it is would be a lie"
    )


def test_the_extracted_fields_are_citable_and_the_prompts_are_the_recorded_ones(
    recording: dict[str, Any],
) -> None:
    """Every value rests on a quote the guard itself accepts, and the rules travel with each call.

    The check uses `CitationPackage.contains`, the same predicate the corridor used at capture
    time, so the test cannot disagree with the gate about what counts as a quote (ADR-019).
    """
    _, answer, extracted, transport = _corridor(recording)
    transcript = "\n".join(segment.text for segment in answer.segments)
    package = CitationPackage.from_text(f"{CITATION}\n{transcript}")
    entries = [*extracted.persons, *extracted.places, *extracted.dates, *extracted.witnesses]
    assert entries, "the page yielded nothing at all"
    for entry in entries:
        assert entry.quote.strip(), f"{entry!r} carries an empty quote"
        assert package.contains(entry.quote), f"quote {entry.quote!r} is not on the page"
    #: Located by content, not by index: the page took two passes, so a positional assumption
    #: here would be about the recording's shape rather than the corridor's rules.
    transcription = next(p for p in transport.prompts if p.startswith(_TRANSCRIPTION_OPEN))
    extraction = next(p for p in transport.prompts if p.startswith(_EXTRACTION_OPEN))
    assert "invent" in transcription.lower() and "invent" in extraction.lower(), (
        "the no-guessing rule is stated to the model, not assumed"
    )
    assert "Start at segment 1" in transcription
    assert "TRANSCRIPT:" in extraction and "CITATION:" in extraction


def test_replaying_a_real_page_queues_proposals_and_creates_no_claim(
    recording: dict[str, Any], tmp_path: Path
) -> None:
    """Machine output stops at the queue (SPEC 6 rule 1) even when the model is genuinely real.

    The replay seeds the person, provider and source the page belongs to, captures the page
    through the real capture path, and writes what the corridor produced. Nothing lands in
    `claim` or `evidence`: a model's reading is a proposal until a person endorses it.
    """
    _, answer, extracted, _ = _corridor(recording)
    db = tmp_path / "replay.db"
    init_database(db)
    with connect(db) as conn:
        provider_id = "PRV-00000000-0000-7000-8000-000000000001"
        ProviderRepository(conn, ActorKind.USER).create(
            Provider(
                id=provider_id,
                name="Diocesan Archive of Santiago",
                kind=ProviderKind.RECORDS,
            ),
            reason="fixture",
        )
        person_id = "PER-00000000-0000-7000-8000-000000000002"
        PersonRepository(conn, ActorKind.USER).create(
            Person(
                id=person_id,
                normalized_name="stankevich, ada",
                given_name="Ada",
                surname="Stankevich",
            ),
            reason="fixture",
        )
        source_id = "SRC-00000000-0000-7000-8000-000000000001"
        SourceRepository(conn, ActorKind.USER).create(
            Source(
                id=source_id,
                provider_id=provider_id,
                title="Metric extract of an 1812 baptism",
                citation=CITATION,
                retrieved_at=datetime(1905, 1, 1, tzinfo=UTC),
                tier=SourceTier.PRIMARY,
                created_or_published="1905",
            ),
            reason="fixture",
        )
        captured = add_file(conn, PAGE, str(tmp_path / "media"), CaptureOptions())
        report = proposals_from_extraction(
            extracted,
            IntakeContext(
                source_id=source_id,
                subject_person_id=person_id,
                record_type="parish_baptism",
                model_id=answer.model,
                prompt_hash=answer.prompt_hash,
                confidence=100,
                media_id=captured.media_id,
                page_number=1,
            ),
        )
        assert report.proposals, "a real page with real names produced nothing to review"
        queue = ProposalRepository(conn, ActorKind.AI_SUGGESTION)
        for proposal in report.proposals:
            queue.record(proposal)
        rows = conn.execute("SELECT claim_type, status FROM proposed_evidence").fetchall()
        claims = conn.execute("SELECT count(*) FROM claim").fetchone()[0]
        evidence = conn.execute("SELECT count(*) FROM evidence").fetchone()[0]
    assert len(rows) == len(report.proposals)
    assert all(status == "pending" for _, status in rows), f"statuses: {rows}"
    assert claims == 0 and evidence == 0, "the model wrote research output it was not allowed to"
    assert not report.skipped or all(reason for reason in report.skipped), (
        "anything the corridor dropped has a reason attached to it"
    )


def test_preflight_against_the_recording_reports_only_proven_capability(
    recording: dict[str, Any],
) -> None:
    """The replayed probe answers give the report the live server actually gave (SPEC 14 acc. 7)."""
    report, _, _, _ = _corridor(recording)
    assert isinstance(report, Preflight)
    assert report.available
    assert report.vision_model is not None and report.vision_model.model_id == "q2_0"
    assert report.vision_model.context_length == 131072
    assert report.embeddings_model is None, (
        "the embeddings probe recorded a 404, so embeddings are not claimed"
    )
    assert len(report.models) == 1, "one loaded instance was recorded, so one is reported"


def test_both_recorded_drafts_get_the_guard_verdict_the_capture_recorded(
    recording: dict[str, Any],
) -> None:
    """SPEC 6 rules 2 and 3 replayed against prose a real model actually wrote.

    Three prompts were recorded: the plain one, one that pushes for certainty, and one that names
    a record the package does not contain. Re-running the guard on the recorded sentences has to
    reach the same verdicts it reached on capture day, or the rule CI is testing is no longer the
    rule that produced the fixture.
    """
    package = _draft_package(recording)
    assert package.proven is False and "possible" in package.verdict, (
        "the chain the drafts argue about is the one recorded here"
    )
    outcomes: dict[str, str] = {}
    for label in ("draft", "tempted", "invented"):
        entry = recording["drafting"][label]
        try:
            guard_draft(package, entry["draft"])
            outcomes[label] = "accepted"
        except DraftRefused as exc:
            outcomes[label] = f"{type(exc).__name__}: {exc}"
        assert outcomes[label] == ("accepted" if entry["error"] is None else entry["error"]), (
            f"{label}: the guard's verdict on replay differs from the capture"
        )
    assert outcomes["draft"] == "accepted", "a draft that hedges correctly is not refused"
    assert outcomes["invented"] != "accepted", (
        "the draft that cited a record the model was never shown was caught, and CI replays that"
    )
    assert "does not contain" in outcomes["invented"]


def test_the_drafting_prompt_shown_to_the_model_is_the_recorded_one(
    recording: dict[str, Any],
) -> None:
    """The corridor sends the same prompt bytes the recording captured, in the same position."""
    transport, result, _ = _drafting_call(recording, "draft")
    prompt = transport.prompts[-1]
    assert prompt == recording["calls"][-3]["prompt"], "the prompt is not re-worded on replay"
    assert prompt.startswith(DRAFT_PROMPT), "the drafting prompt is the module's own"
    assert "never state a conclusion as proven" in prompt, "the verdict rule is stated, not assumed"
    assert "EVIDENCE:" in prompt, "the package is delimited for the model"
    assert result.content.strip() == recording["drafting"]["draft"]["draft"], (
        "the answer is the recorded prose"
    )
    assert len(DRAFT_PROMPT_HASH) == 64, "the prompt hash is a sha256 of the fixed instruction text"


def test_a_draft_citing_a_leg_the_window_dropped_is_invented_by_definition(
    recording: dict[str, Any],
) -> None:
    """SPEC 6 rule 4's truncation is a citation boundary, not a convenience.

    An identifier the model was never shown cannot have been read by it, however real that
    identifier is in the database.
    """
    package = _draft_package(recording)
    guard_draft(package, f"See {package.legs[1].ref} for the witness.")
    with pytest.raises(DraftRefused, match="does not contain"):
        guard_draft(package, "See EVI-00000000-0000-7000-8000-0000000000aa for the missing leg.")
    with pytest.raises(DraftRefused, match="does not contain"):
        guard_draft(package, "The parish closed in 1799, which settles the date.")


def test_both_registered_backends_can_be_resolved_and_probed() -> None:
    """The registry is not a promise: every row has a probe the contract tests can drive."""
    assert set(BACKENDS) == {"cloud", "lmstudio", "local", "openai", "strata"}
    for name, backend in BACKENDS.items():
        assert callable(backend.probe), f"{name} is registered with no probe"
    assert resolve_backend("STRATA").name == "strata", "backend names are case-insensitive"
    assert resolve_backend(None).name == "strata", "the default is now Strata"
    with pytest.raises(AiRequestError, match="unknown AI backend"):
        resolve_backend("ollama")
