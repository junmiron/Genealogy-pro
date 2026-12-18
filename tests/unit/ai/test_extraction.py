"""Task 1.11: entity extraction + the citation-token validator (SPEC §6 rule 2).

The rule: generated text may only reference what its input package actually supplied. A
name, place or date token absent from the package is not a plausible slip — it is a
fabricated citation, and the validator rejects it in the API call that produced it. The
whole extraction is refused rather than filtered: quietly dropping invented fields would
present a truncated hallucination as sound data.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest

from genealogy_pro.ai.extraction import (
    _PROMPT,  # the prompt itself, not a copy of it
    EXTRACTION_PROMPT_HASH,
    AiProtocolError,
    CitationPackage,
    ExtractedRecord,
    ExtractionField,
    FabricatedCitationError,
    extract_record,
    validate_field,
)
from genealogy_pro.ai.lmstudio import ChatClient, budget_from_context

SOURCE = (
    "Bautice de Maria Ximenez, hija legitima de Jose Ximenez y de Ana Nunez, "
    "natural de Cambados, ano 1843"
)


class FakeTransport:
    def __init__(self, content: Any) -> None:
        self.content = content
        self.payloads: list[dict[str, Any]] = []

    def request(self, method: str, url: str, payload: Any = None, timeout: float = 30.0) -> Any:
        self.payloads.append(payload)
        return {
            "id": "e1",
            "model": "m",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": self.content}}],
        }


class ScriptedTransport:
    """Answers in order, repeating the last answer once the script runs out."""

    def __init__(self, contents: list[str]) -> None:
        self.contents = contents
        self.payloads: list[dict[str, Any]] = []

    def request(self, method: str, url: str, payload: Any = None, timeout: float = 30.0) -> Any:
        self.payloads.append(payload)
        content = self.contents.pop(0) if len(self.contents) > 1 else self.contents[0]
        return {
            "id": "e1",
            "model": "m",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
        }


def content_of(record: dict[str, Any]) -> str:
    return json.dumps({"fields": record})


def extract(content: Any, package: CitationPackage | None = None) -> ExtractedRecord:
    transport = FakeTransport(content if isinstance(content, str) else content_of(content))
    return extract_record(
        ChatClient(transport, "http://stub"),  # type: ignore[arg-type]
        model="m",
        transcript=SOURCE,
        package=package if package is not None else CitationPackage.from_text(SOURCE),
        budget=budget_from_context(8192),
    )


# ---------------------------------------------------------------- happy path


def test_a_faithful_extraction_survives_validation() -> None:
    record = extract(
        {
            "persons": [{"name": "Maria Ximenez", "quote": "Bautice de Maria Ximenez"}],
            "places": [{"name": "Cambados", "quote": "natural de Cambados"}],
            "dates": [{"value": "1843", "quote": "ano 1843"}],
            "relationships": [
                {
                    "type": "parent",
                    "from": "Jose Ximenez",
                    "to": "Maria Ximenez",
                    "quote": "hija legitima de Jose Ximenez",
                }
            ],
            "witnesses": [],
            "occupations": [],
        }
    )
    assert [p.name for p in record.persons] == ["Maria Ximenez"]
    assert record.places[0].name == "Cambados"
    assert record.dates[0].value == "1843"
    assert record.relationships[0].parent == "Jose Ximenez"


def test_extraction_runs_at_temperature_zero_with_the_model_told_the_rules() -> None:
    transport = FakeTransport(content_of({}))
    extract_record(
        ChatClient(transport, "http://stub"),  # type: ignore[arg-type]
        model="m",
        transcript=SOURCE,
        package=CitationPackage.from_text(SOURCE),
        budget=budget_from_context(8192),
    )
    assert transport.payloads[0]["temperature"] == 0
    prompt = transport.payloads[0]["messages"][-1]["content"]
    assert "never invent" in prompt.lower()


# ---------------------------------------------------------------- the validator bites


def test_an_invented_name_is_rejected_naming_the_token_and_its_field() -> None:
    with pytest.raises(FabricatedCitationError) as exc:
        extract({"persons": [{"name": "Manuel Froilán", "quote": "no dice"}]})
    message = str(exc.value)
    assert "persons" in message and "Manuel Froilán" in message


def test_a_fabricated_citation_is_retried_once_with_the_refusal_as_feedback() -> None:
    """The model gets one chance to quote the page exactly; the same guard judges the retry."""
    transport = ScriptedTransport(
        [
            content_of({"persons": [{"name": "Manuel Froilan", "quote": "no dice"}]}),
            content_of({"persons": [{"name": "Maria Ximenez", "quote": "Bautice de Maria"}]}),
        ]
    )
    record = extract_record(
        ChatClient(transport, "http://stub"),  # type: ignore[arg-type]
        model="m",
        transcript=SOURCE,
        package=CitationPackage.from_text(SOURCE),
        budget=budget_from_context(8192),
    )

    assert [p.name for p in record.persons] == ["Maria Ximenez"]
    assert len(transport.payloads) == 2
    retry = transport.payloads[1]["messages"][-1]["content"]
    assert "refused" in retry and "Manuel Froilan" in retry
    assert "one contiguous span" in retry


def test_a_second_refusal_is_still_a_refusal_with_nothing_accepted() -> None:
    bad = content_of({"persons": [{"name": "Manuel Froilan", "quote": "no dice"}]})
    transport = ScriptedTransport([bad, bad])
    with pytest.raises(FabricatedCitationError) as exc:
        extract_record(
            ChatClient(transport, "http://stub"),  # type: ignore[arg-type]
            model="m",
            transcript=SOURCE,
            package=CitationPackage.from_text(SOURCE),
            budget=budget_from_context(8192),
        )

    assert "refused again after one retry" in str(exc.value)
    assert len(transport.payloads) == 2


def test_case_and_whitespace_differences_are_not_fabrication() -> None:
    record = extract(
        {"persons": [{"name": "MARIA   XIMENEZ", "quote": "Bautice de Maria Ximenez"}]}
    )
    assert record.persons[0].name.upper() == "MARIA   XIMENEZ"


def test_accent_insensitive_because_records_vary_but_absence_still_fails() -> None:
    record = extract({"persons": [{"name": "Ana Nunez", "quote": "de Ana Núñez"}]})
    assert record.persons
    with pytest.raises(FabricatedCitationError):
        extract(
            {"places": [{"name": "Ourense", "quote": "no aparece"}]}
        )  # a real town, absent from THIS source


def test_a_date_token_absent_from_the_package_is_rejected_even_as_part_of_a_realistic_phrase() -> (
    None
):
    with pytest.raises(FabricatedCitationError, match="1844"):
        extract({"dates": [{"value": "1844", "quote": "ano 1843"}]})


def test_relationship_ends_both_have_to_be_in_the_package() -> None:
    with pytest.raises(FabricatedCitationError, match="Pedro"):
        extract(
            {
                "relationships": [
                    {
                        "type": "parent",
                        "from": "Pedro Ximenez",
                        "to": "Maria Ximenez",
                        "quote": "hija legitima",
                    }
                ]
            }
        )


def test_the_validator_is_public_and_reusable_by_the_review_queue() -> None:
    package = CitationPackage.from_text(SOURCE)
    ok = ExtractionField(field="persons", value="Jose Ximenez", quote="de Jose Ximenez")
    bad = ExtractionField(field="persons", value="Napoleon", quote="Bonaparte")
    assert validate_field(ok, package=package, source_text=SOURCE) == ok
    with pytest.raises(FabricatedCitationError):
        validate_field(bad, package=package, source_text=SOURCE)


# ---------------------------------------------------------------- shape discipline


@pytest.mark.parametrize(
    "junk",
    [
        "no json",
        '{"fields": 5}',
        '{"fields": {"persons": "Maria"}}',
        '{"fields": {"persons": [{"name": 12, "quote": "x"}]}}',
        "{}",
    ],
)
def test_an_answer_that_is_not_the_promised_shape_is_a_protocol_error(junk: Any) -> None:
    with pytest.raises(AiProtocolError):
        extract(junk)


def test_empty_extraction_is_valid_an_answer_with_nothing_found_is_an_answer() -> None:
    record = extract({})
    assert record.persons == () and record.places == () and record.relationships == ()


def test_quotes_are_validated_against_the_transcript_not_just_the_package() -> None:
    # a quote with a fabricated stretch fails even when the value token itself is real
    with pytest.raises(FabricatedCitationError, match="quote"):
        extract(
            {
                "persons": [
                    {"name": "Maria Ximenez", "quote": "Bautice de Maria Ximenez de Buenos Aires"}
                ]
            }
        )


@pytest.mark.parametrize("token", ["", " ", "...", "-", "de", "y", "1"])
def test_trivial_tokens_cannot_pass_as_evidence_of_a_value(token: str) -> None:
    # "1" IS in the source as a character, but a value of one character is not a citation
    with pytest.raises((FabricatedCitationError, AiProtocolError)):
        extract({"persons": [{"name": token, "quote": "Bautice"}]})


def test_validate_field_rejects_a_whitespace_only_value_before_touching_the_package() -> None:
    with pytest.raises(AiProtocolError):
        validate_field(
            ExtractionField(field="persons", value="   ", quote="x"),
            package=CitationPackage.from_text("x"),
            source_text="x",
        )


def test_the_prompt_hash_is_derived_from_the_prompt_that_actually_ran() -> None:
    """SPEC §12's reproducibility trail is only real if the hash tracks the prompt.

    A literal in `review/intake.py` would keep claiming the old prompt after the prompt changed,
    which is the failure mode the field exists to prevent.
    """
    assert hashlib.sha256(_PROMPT.encode("utf-8")).hexdigest() == EXTRACTION_PROMPT_HASH
    assert len(EXTRACTION_PROMPT_HASH) == 64


# ---------------------------------------------------------------- the shape is part of the contract
#
# A model that returns the right idea in the wrong structure is not a partial answer; it is an
# answer we cannot audit. Every case below is refused with the field group named, so the review
# queue can say which part of the page the model mangled.


def test_an_unknown_field_group_is_refused_rather_than_ignored() -> None:
    """A group we do not know would be silently dropped, and the researcher would never learn that
    the model tried to say something."""
    with pytest.raises(AiProtocolError, match="unknown field group"):
        extract({"persons": [], "sentences": ["the model invented a new group"]})


def test_a_field_group_that_is_not_a_list_is_refused() -> None:
    with pytest.raises(AiProtocolError, match="persons: expected a list"):
        extract({"persons": "Maria Ximenez"})


def test_a_person_entry_that_is_not_an_object_is_refused() -> None:
    with pytest.raises(AiProtocolError, match="entries must be objects"):
        extract({"persons": ["Maria Ximenez"]})


def test_an_entry_with_no_quote_is_refused() -> None:
    """A value with no quoted source text cannot be checked against the page (SPEC §6 rule 2)."""
    with pytest.raises(AiProtocolError, match="needs a string 'quote'"):
        extract({"persons": [{"name": "Maria Ximenez"}]})


def test_a_date_group_that_is_not_a_list_is_refused() -> None:
    with pytest.raises(AiProtocolError, match="dates: expected a list"):
        extract({"dates": {"value": "1843", "quote": "ano 1843"}})


def test_a_date_entry_that_is_not_an_object_is_refused() -> None:
    with pytest.raises(AiProtocolError, match="dates: entries must be objects"):
        extract({"dates": ["1843"]})


def test_a_relationship_group_that_is_not_a_list_is_refused() -> None:
    with pytest.raises(AiProtocolError, match="relationships: expected a list"):
        extract({"relationships": {"type": "parent"}})


def test_a_relationship_entry_that_is_not_an_object_is_refused() -> None:
    with pytest.raises(AiProtocolError, match="relationships: entries must be objects"):
        extract({"relationships": ["Jose Ximenez is the parent of Maria Ximenez"]})


def test_a_value_that_exists_only_in_the_citation_is_not_page_evidence() -> None:
    """The archive's own name is not a fact the document asserts.

    SPEC §6 rule 2 stops invention. This is the subtler failure: a real place named in the
    citation line — but never transcribed from the page — would enter the queue wearing the
    costume of something the record said.
    """
    citation = "Parish register of Ribeira, 1884, Diocesan Archive of Santiago"
    with pytest.raises(FabricatedCitationError, match="does not appear in the transcript"):
        extract(
            {"places": [{"name": "Santiago", "quote": "Archive of Santiago"}]},
            package=CitationPackage.from_text(f"{citation}\n{SOURCE}"),
        )


def test_the_prompt_labels_the_transcript_and_the_citation_separately() -> None:
    transport = FakeTransport(content_of({}))
    extract_record(
        ChatClient(transport, "http://stub"),  # type: ignore[arg-type]
        model="m",
        transcript=SOURCE,
        package=CitationPackage.from_text(SOURCE),
        budget=budget_from_context(8192),
    )
    sent = transport.payloads[0]["messages"][0]["content"]
    assert "TRANSCRIPT:" in sent and "CITATION:" in sent
    assert "must not be" in sent  # the rule is stated to the model, not assumed


def test_an_extraction_cut_at_the_token_ceiling_is_refused_not_half_queued() -> None:
    """A half a JSON object is not a partial record (SPEC 6 rule 2, SPEC 12).

    `finish_reason: length` is the server telling us the answer was truncated. The fields that
    happened to parse before the cut would reach the queue as the whole page, so the corridor
    refuses the call instead of salvaging it.
    """

    class CutTransport:
        def __init__(self) -> None:
            self.calls = 0

        def request(self, method: str, url: str, payload: Any = None, timeout: float = 30.0) -> Any:
            self.calls += 1
            return {
                "id": "e1",
                "model": "m",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "length",
                        "message": {
                            "role": "assistant",
                            "content": '{"fields": {"persons": [{"name": "Jose',
                        },
                    }
                ],
            }

    transport = CutTransport()
    with pytest.raises(AiProtocolError, match="ran out of room at the 1024-token ceiling"):
        extract_record(
            ChatClient(transport, "http://stub"),  # type: ignore[arg-type]
            model="m",
            transcript=SOURCE,
            package=CitationPackage.from_text(SOURCE),
            budget=budget_from_context(8192),
        )
    assert transport.calls == 1  # a cut-off answer is not retried
