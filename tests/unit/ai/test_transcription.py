"""Task 1.10: VLM transcription — per-segment confidence, cancellable, capped.

A picture the model cannot see must never produce a confident transcript: no vision model,
no transcription — a named gap. The 300-second cap is a ceiling the code enforces, not a
suggestion in a docstring, and a cancelled run raises even when the answer eventually came.
"""

from __future__ import annotations

import json
import threading
from typing import Any

import pytest

from genealogy_pro.ai.lmstudio import (
    AiProtocolError,
    AiRequestError,
    LmStudioClient,
    budget_from_context,
)
from genealogy_pro.ai.transcription import (
    TRANSCRIPTION_CAP_SECONDS,
    ImagePage,
    TranscriptionAnswer,
    TranscriptionCancelled,
    TranscriptionSettings,
    review_band,
    transcribe_image,
)

PNG_PIXEL = b"\x89PNG\r\n\x1a\n" + b"0" * 24


class FakeTransport:
    """Answers chat once, remembers the request; never touches a network or a GPU."""

    def __init__(self, content: Any) -> None:
        self.content = content
        self.requested: list[dict[str, Any]] = []
        self.timeouts: list[float] = []

    def request(self, method: str, url: str, payload: Any = None, timeout: float = 30.0) -> Any:
        self.requested.append({"method": method, "url": url, "payload": payload})
        self.timeouts.append(timeout)
        return {
            "id": "c1",
            "model": "vision-model",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": self.content}}],
        }


def segments_payload() -> str:
    return json.dumps(
        {
            "segments": [
                {"text": "Bautice de Maria Ximenez", "confidence": 0.97},
                {"text": "ano 1843", "confidence": 0.88},
                {"text": "padinos ...", "confidence": 0.55},
            ]
        }
    )


def make_client(transport: FakeTransport) -> LmStudioClient:
    return LmStudioClient(transport, "http://stub")  # type: ignore[arg-type]


# ---------------------------------------------------------------- happy path


def test_a_legible_page_returns_segments_each_keeping_its_own_confidence() -> None:
    transport = FakeTransport(segments_payload())
    answer = transcribe_image(
        make_client(transport),
        model="vision-model",
        page=ImagePage(PNG_PIXEL, "image/png"),
        budget=budget_from_context(8192),
    )
    assert isinstance(answer, TranscriptionAnswer)
    assert [s.text for s in answer.segments] == [
        "Bautice de Maria Ximenez",
        "ano 1843",
        "padinos ...",
    ]
    assert [s.confidence for s in answer.segments] == [0.97, 0.88, 0.55]
    assert answer.model == "vision-model"
    assert (
        len(answer.prompt_hash) == 64
    )  # reproducible: the prompt's identity travels with the answer


def test_the_image_travels_as_an_image_content_part_not_path_text() -> None:
    transport = FakeTransport(segments_payload())
    transcribe_image(
        make_client(transport),
        model="vision-model",
        page=ImagePage(PNG_PIXEL, "image/png"),
        budget=budget_from_context(8192),
    )
    messages = transport.requested[0]["payload"]["messages"]
    parts = messages[-1]["content"]
    kinds = [part.get("type") for part in parts]
    assert "image_url" in kinds and "text" in kinds
    image_part = next(part for part in parts if part["type"] == "image_url")
    assert image_part["image_url"]["url"].startswith("data:image/png;base64,")


def test_a_fenced_json_answer_still_parses_because_models_fence() -> None:
    transport = FakeTransport("```json\n" + segments_payload() + "\n```")
    answer = transcribe_image(
        make_client(transport),
        model="vision-model",
        page=ImagePage(PNG_PIXEL, "image/png"),
        budget=budget_from_context(8192),
    )
    assert len(answer.segments) == 3


# ---------------------------------------------------------------- named gaps


def test_no_vision_model_means_no_transcription_never_a_text_model_guessing_at_pixels() -> None:
    transport = FakeTransport(segments_payload())
    with pytest.raises(AiRequestError, match="vision"):
        transcribe_image(
            make_client(transport),
            model=None,
            page=ImagePage(PNG_PIXEL, "image/png"),
            budget=budget_from_context(8192),
        )
    assert transport.requested == []  # refused before the wire, not after a wasted load


@pytest.mark.parametrize(
    "junk",
    [
        "not json at all",
        '{"segments": []}',
        '{"segments": [{"text": "x", "confidence": 4.2}]}',
        '{"segments": [{"text": 12, "confidence": 0.9}]}',
        "{}",
    ],
)
def test_an_answer_that_is_not_the_promised_shape_is_refused_not_rescued(junk: str) -> None:
    transport = FakeTransport(junk)
    with pytest.raises(AiProtocolError):
        transcribe_image(
            make_client(transport),
            model="vision-model",
            page=ImagePage(PNG_PIXEL, "image/png"),
            budget=budget_from_context(8192),
        )


# ---------------------------------------------------------------- the cap and the cancel


def test_the_wire_timeout_never_exceeds_the_documented_cap() -> None:
    transport = FakeTransport(segments_payload())
    transcribe_image(
        make_client(transport),
        model="vision-model",
        page=ImagePage(PNG_PIXEL, "image/png"),
        budget=budget_from_context(8192),
        # a caller asking past the cap gets the cap, not the ask
        settings=TranscriptionSettings(timeout=999.0),
    )
    assert transport.timeouts[0] <= TRANSCRIPTION_CAP_SECONDS


def test_a_cancelled_run_raises_even_though_the_answer_arrived() -> None:
    transport = FakeTransport(segments_payload())
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(TranscriptionCancelled):
        transcribe_image(
            make_client(transport),
            model="vision-model",
            page=ImagePage(PNG_PIXEL, "image/png"),
            budget=budget_from_context(8192),
            settings=TranscriptionSettings(cancel=cancel),
        )
    assert transport.requested == []  # cancel before the request means no GPU work at all


def test_cancel_observed_after_the_answer_discards_it() -> None:
    cancel = threading.Event()

    class CancelsMidFlight(FakeTransport):
        """The human hit cancel while the model was thinking; the answer still lands."""

        def request(self, method: str, url: str, payload: Any = None, timeout: float = 30.0) -> Any:
            result = super().request(method, url, payload, timeout)
            cancel.set()
            return result

    with pytest.raises(TranscriptionCancelled):
        transcribe_image(
            make_client(CancelsMidFlight(segments_payload())),
            model="vision-model",
            page=ImagePage(PNG_PIXEL, "image/png"),
            budget=budget_from_context(8192),
            settings=TranscriptionSettings(cancel=cancel),
        )


# ---------------------------------------------------------------- SPEC §5 bands


@pytest.mark.parametrize(
    ("confidence", "band"),
    [
        (1.0, "trusted"),
        (0.95, "trusted"),
        (0.94, "review_recommended"),
        (0.80, "review_recommended"),
        (0.79, "manual_review_required"),
        (0.70, "manual_review_required"),
        (0.69, "uncertain"),
        (0.0, "uncertain"),
    ],
)
def test_review_bands_come_straight_from_the_spec_table(confidence: float, band: str) -> None:
    assert review_band(confidence) == band


def test_a_confidence_outside_zero_to_one_is_refused_before_it_is_bandit() -> None:
    """1.2 is what a model returns when it prints a percentage. Banding it as "trusted" would
    launder a malformed answer into a high-confidence transcription (SPEC §5)."""
    for confidence in (1.2, -0.1, float("inf")):
        with pytest.raises(ValueError, match=r"outside 0..1"):
            review_band(confidence)


def test_an_empty_file_is_refused_before_the_model_is_called() -> None:
    """A zero-byte capture is not a page. Sending it would make the model describe nothing and
    return a confident empty transcription, which the queue would then read as "this record says
    nothing" rather than "the capture failed"."""
    transport = FakeTransport(segments_payload())

    with pytest.raises(AiRequestError, match="empty file is not a page"):
        transcribe_image(
            make_client(transport),
            model="vision-model",
            page=ImagePage(b"", "image/png"),
            budget=budget_from_context(8192),
        )

    assert transport.requested == [], "the refusal happened before the request was sent"
