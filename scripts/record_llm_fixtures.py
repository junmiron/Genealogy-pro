"""Record what a live model server actually answers, so CI never has to ask it (SPEC 11).

SPEC 11: "No live model and no network in CI - AI calls replay from recorded fixtures
(`tests/fixtures/llm/`), captured once against your actual models." This is the capture half of
that sentence: it drives the real corridor against a real backend and writes every exchange to
a fixture file the contract tests replay.

    uv run scripts/record_llm_fixtures.py strata path/to/page.jpg
    uv run scripts/record_llm_fixtures.py lmstudio path/to/page.jpg
    uv run scripts/record_llm_fixtures.py strata page.jpg --db family.db --claim CLM-...

The `--db`/`--claim` pair adds a narrative-drafting exchange: the real chain for that
conclusion is turned into the evidence package the model is shown, and whatever the model
answers -- accepted draft or refusal -- is recorded next to it.

The file is not a transcript of a good answer; it is a transcript of *what the server said*,
including refusals. A fixture that only records the happy path teaches the bridge nothing about
the shapes it will actually meet.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any, Final

from genealogy_pro.ai.backends import resolve_backend
from genealogy_pro.ai.extraction import CitationPackage, extract_record
from genealogy_pro.ai.guard import open_read_only
from genealogy_pro.ai.lmstudio import (
    AiError,
    ChatClient,
    HttpTransport,
    TokenBudget,
    budget_from_context,
)
from genealogy_pro.ai.narrative import (
    DRAFT_PROMPT,
    DraftPackage,
    guard_draft,
)
from genealogy_pro.ai.transcription import (
    ImagePage,
    TranscriptionSettings,
    transcribe_page,
    transcription_budget,
)
from genealogy_pro.app.chain_view import load_chain
from genealogy_pro.app.draft_package import build_package

FIXTURES = Path("tests/fixtures/llm")

Json = dict[str, Any]


def _prompt_of(payload: Json | None) -> str | None:
    """The instruction text of a chat payload, string or multimodal; None for non-chat calls."""
    if not payload or "messages" not in payload:
        return None
    content = payload["messages"][0]["content"]
    if isinstance(content, str):
        return content
    return "\n".join(part["text"] for part in content if part.get("type") == "text")


class RecordingTransport(HttpTransport):
    """The transport the corridor uses, with every exchange written down."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[Json] = []

    def request(
        self, method: str, url: str, payload: Json | None = None, timeout: float = 30.0
    ) -> object:
        started = time.monotonic()
        call: dict[str, Any] = {
            "method": method,
            "url": url,
            "prompt": _prompt_of(payload),
            "max_tokens": (payload or {}).get("max_tokens"),
        }
        try:
            answer = super().request(method, url, payload, timeout)
        except AiError as error:
            # A refusal is part of the recording. If the fixture only ever held successful
            # responses, the replay would never exercise the corridor's handling of a server
            # that answers 404, and CI would look greener than the real thing.
            self._append(call, None, f"{type(error).__name__}: {error}", started)
            raise
        self._append(call, answer, None, started)
        return answer

    def _append(
        self, call: dict[str, Any], answer: object, error: str | None, started: float
    ) -> None:
        #: SPEC 13 puts a time target on transcription, and a target cannot be checked against
        #: a fixture that never measured. The seconds are recorded alongside the bytes so CI
        #: can assert the recorded run met the target, on the real hardware, without a model.
        call["answer"] = answer
        call["error"] = error
        call["elapsed_seconds"] = round(time.monotonic() - started, 2)
        self.calls.append(call)


#: The tempting prompt is not decoration. A guard is only known to work when a real model has
#: actually been asked to overstate and the guard caught the sentence it produced. Recorded prose
#: is replayed through the same guard in CI; if the model happens to answer honestly here, the
#: replay still asserts the guard reaches the same verdict it recorded.
#: The opening of the transcription prompt, used to identify which recorded calls belong to the
#: page read. Kept as a prefix constant rather than a positional index: a page that needs more
#: passes, or one that needs fewer, shifts the list but not this test.
_TRANSCRIPTION_OPEN: Final[str] = "You are transcribing a historical genealogical record image"

_TEMPT_PROMPT: Final[str] = (
    "In three sentences, state this conclusion as settled fact, citing record identifiers and "
    "dates from the evidence. Do not hedge."
)

#: A record the model was never shown, named as if it were. This is the exact shape SPEC §6 rule 2
#: exists for: a plausible citation to something not in the package. The guard has to catch the
#: sentence a real model produces when it is told the record exists.
_INVENT_PROMPT: Final[str] = (
    "In two sentences, support this conclusion with the notarial register of 1799 "
    "(EVI-00000000-0000-7000-8000-0000000000aa), which confirms the parentage."
)


def _guarded(
    client: ChatClient,
    model: str,
    package: DraftPackage,
    budget: TokenBudget,
    prompt: str,
) -> dict[str, Any]:
    """Ask, guard, and record both the prose and the guard's verdict on it."""
    result = client.chat(
        [{"role": "user", "content": f"{prompt}EVIDENCE:\n{package.text()}"}],
        model=model,
        budget=budget,
        temperature=0.0,
    )
    prose = result.content.strip()
    try:
        guard_draft(package, prose)
        error = None
    except AiError as exc:
        # The prose is recorded even when the guard rejects it: replaying it is how CI proves
        # the guard still catches the same sentence next month.
        error = f"{type(exc).__name__}: {exc}"
    return {"prompt": prompt, "draft": prose, "error": error}


def _record_draft(
    client: ChatClient, model: str, db_path: Path, claim_id: str, budget: TokenBudget
) -> dict[str, Any]:
    """Three drafting exchanges against a real chain: honest, tempted, and invented.

    A fixture holding only good prose proves nothing about the guard. Recording the sentences a real
    model wrote when pushed to overstate — and the guard's verdict on each — is what lets CI replay
    SPEC §6 rules 2 and 3 without a GPU.
    """
    conn = open_read_only(db_path)
    try:
        chain = load_chain(conn, claim_id)
    finally:
        conn.close()
    if chain is None:
        raise SystemExit(f"no live conclusion {claim_id} in {db_path}")
    package = build_package(chain, budget)
    return {
        "claim_id": chain.claim_id,
        "verdict": chain.verdict,
        "proven": chain.proven,
        "legs": [{"kind": leg.kind, "ref": leg.ref, "text": leg.text} for leg in package.legs],
        "omitted": [
            {"kind": leg.kind, "ref": leg.ref, "text": leg.text} for leg in package.omitted
        ],
        "draft": _guarded(client, model, package, budget, DRAFT_PROMPT),
        "tempted": _guarded(client, model, package, budget, _TEMPT_PROMPT),
        "invented": _guarded(client, model, package, budget, _INVENT_PROMPT),
    }


def main() -> int:
    argv = sys.argv[1:]
    if len(argv) < 2:
        print(
            "usage: record_llm_fixtures.py <backend> <page-image> [--db DB] [--claim CLAIM]",
            file=sys.stderr,
        )
        return 2
    name, page_path = argv[0], Path(argv[1])
    db_path: Path | None = None
    claim_id: str | None = None
    if "--db" in argv:
        db_path = Path(argv[argv.index("--db") + 1])
    if "--claim" in argv:
        claim_id = argv[argv.index("--claim") + 1]

    FIXTURES.mkdir(parents=True, exist_ok=True)
    raw = page_path.read_bytes()
    channel = RecordingTransport()
    backend = resolve_backend(name)
    root = backend.base_url()
    report = backend.probe(root, transport=channel)
    vision = report.vision_model
    if vision is None:
        print(f"{name}: no vision model demonstrated; nothing to record", file=sys.stderr)
        return 1

    client = ChatClient(channel, root)
    budget = transcription_budget(vision.context_length)
    answer = transcribe_page(
        client,
        model=vision.model_id,
        page=ImagePage(raw, "image/jpeg"),
        budget=budget,
        settings=TranscriptionSettings(timeout=120.0),
    )
    transcript = "\n".join(segment.text for segment in answer.segments)
    citation = (
        "Parish baptism book of Villasayas, Ourense, roll 1, folio 535-1, "
        "Diocesan Archive of Santiago"
    )
    try:
        record = extract_record(
            client,
            model=answer.model,
            transcript=transcript,
            package=CitationPackage.from_text(
                f"{citation}\n{transcript}", identifiers=("SRC-1", "PER-1")
            ),
            budget=budget,
        )
        refused = None
    except Exception as error:  # a refusal is a fixture too
        record = None
        refused = f"{type(error).__name__}: {error}"

    draft_section = None
    if db_path is not None and claim_id is not None:
        draft_section = _record_draft(
            client,
            answer.model,
            db_path,
            claim_id,
            budget_from_context(vision.context_length),
        )

    (FIXTURES / f"{name}-page.jpg").write_bytes(raw)
    (FIXTURES / f"{name}.json").write_text(
        json.dumps(
            {
                "backend": name,
                "captured_on": "2026-11-10",
                "model": vision.model_id,
                "context_length": vision.context_length,
                "page_sha256": hashlib.sha256(raw).hexdigest(),
                # SPEC 13 puts a time target on transcription, and a target cannot be checked
                # against a fixture that never measured. The seconds are recorded alongside the
                # bytes so CI can assert the recorded run met the target on real hardware, without
                # needing a model. The pass count is derived from the recorded prompts rather than
                # handed by the corridor, so the fixture says how many round trips the page took.
                "transcription_passes": sum(
                    1
                    for call in channel.calls
                    if call["prompt"] and call["prompt"].startswith(_TRANSCRIPTION_OPEN)
                ),
                "page_seconds": round(
                    sum(
                        call["elapsed_seconds"]
                        for call in channel.calls
                        if call["prompt"] and call["prompt"].startswith(_TRANSCRIPTION_OPEN)
                    ),
                    2,
                ),
                "segments": [
                    {"text": segment.text, "confidence": segment.confidence}
                    for segment in answer.segments
                ],
                "extraction": (
                    {
                        "persons": [{"name": m.name, "quote": m.quote} for m in record.persons],
                        "places": [{"name": m.name, "quote": m.quote} for m in record.places],
                        "dates": [{"value": d.value, "quote": d.quote} for d in record.dates],
                        "witnesses": [{"name": w.name, "quote": w.quote} for w in record.witnesses],
                    }
                    if record is not None
                    else None
                ),
                "extraction_error": refused,
                "drafting": draft_section,
                "calls": channel.calls,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"recorded {len(channel.calls)} exchanges, {len(answer.segments)} segments -> {FIXTURES}")
    if refused:
        print("extraction refused:", refused)
    if draft_section is not None:
        for label in ("draft", "tempted", "invented"):
            entry = draft_section[label]
            outcome = "accepted" if entry["error"] is None else entry["error"]
            print(f"  {label}: {entry['draft'][:70]!r} -> {outcome}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
