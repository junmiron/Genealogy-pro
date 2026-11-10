"""Task 1.21: narrative drafting — prose that may only say what the chain supplied.

SPEC §6 makes drafting a capability with three testable edges, and each is exercised here without a
model: the package is priority-ordered and explicitly truncated (rule 4), a draft that cites
something the package never contained is refused whole (rule 2), and a draft that claims proof the
gate denied is refused too (SPEC §5). The deterministic header is pinned as a golden render, so a
change to wording shows up as a diff rather than as a surprise (SPEC §11 golden-file tier).
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Any

import pytest

from genealogy_pro.ai.lmstudio import (
    DEFAULT_CONTEXT_TOKENS,
    AiProtocolError,
    ChatClient,
    TokenBudget,
    budget_from_context,
)
from genealogy_pro.ai.narrative import (
    DRAFT_PROMPT_HASH,
    MAX_DRAFT_RESERVE,
    DraftRefused,
    DraftSettings,
    draft_proof_argument,
    drafting_budget,
    estimate_tokens,
    render_draft,
)
from genealogy_pro.app.draft_package import build_package
from genealogy_pro.domain.entities import Contradiction, ContradictionSide
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    ConflictSeverity,
    EvidenceType,
    ProviderKind,
    SourceTier,
)
from genealogy_pro.domain.graph import SupportedBy
from genealogy_pro.evidence.chain import ChainClaim, ChainLegs, ProvenanceChain, build_chain

MOMENT = datetime(2026, 10, 30, 12, 0, tzinfo=UTC)
PRIMARY = "SRC-00000000-0000-7000-8000-000000000001"
ORAL = "SRC-00000000-0000-7000-8000-000000000002"
CLAIM = "CLM-00000000-0000-7000-8000-000000000003"
EXTRACT_A = "EVI-00000000-0000-7000-8000-000000000004"
EXTRACT_B = "EVI-00000000-0000-7000-8000-000000000005"
CONFLICT = "CON-00000000-0000-7000-8000-000000000006"
SEGMENT = "TRS-00000000-0000-7000-8000-000000000007"

#: The package this fixture builds, measured the way `build_package` measures it: the claim
#: line 11 tokens, the primary extract 56, the oral extract 38, four gap lines 47 -- 152 in
#: all. A 90-token window therefore keeps the thesis, the best document and two gap lines
#: (88), and drops the oral extract plus the two longest gaps (3 legs).
FULL_PACKAGE_TOKENS = 152
WITNESS_ONLY_WINDOW = 90
LEG_COUNT = 7
KEPT_LEG_COUNT = 4
OMITTED_LEG_COUNT = 3
KEPT_TOKENS = 88


class FakeTransport:
    """One canned answer, and a record of what was asked."""

    def __init__(self, content: str, finish_reason: str | None = None) -> None:
        self.content = content
        self.finish_reason = finish_reason
        self.prompts: list[str] = []
        self.temperatures: list[float] = []
        self.max_tokens: list[int] = []

    def request(self, method: str, url: str, payload: Any = None, timeout: float = 30.0) -> Any:
        self.prompts.append(str(payload["messages"][0]["content"]))
        self.temperatures.append(float(payload["temperature"]))
        self.max_tokens.append(int(payload["max_tokens"]))
        choice: dict[str, Any] = {
            "index": 0,
            "message": {"role": "assistant", "content": self.content},
        }
        if self.finish_reason:
            choice["finish_reason"] = self.finish_reason
        return {
            "id": "d1",
            "model": "q2_0",
            "choices": [choice],
            "usage": {"prompt_tokens": 900, "completion_tokens": 210},
        }


def _witness(
    evidence_id: str, source_id: str, tier: SourceTier, confidence: int, text: str
) -> SupportedBy:
    return SupportedBy(
        claim_id=CLAIM,
        evidence_id=evidence_id,
        evidence_type=EvidenceType.BIRTH_DATE,
        extracted_text=text,
        confidence=confidence,
        transcript_segment_ids=(SEGMENT,),
        source_id=source_id,
        source_title="Parish baptism register" if tier is SourceTier.PRIMARY else "Family notebook",
        citation="folio 12, entry 84",
        record_date="1812-01-19" if tier is SourceTier.PRIMARY else None,
        repository_reference="Archivo Diocesano de Santiago"
        if tier is SourceTier.PRIMARY
        else None,
        retrieved_at=MOMENT.isoformat(),
        tier=tier,
        provider_id="PRD-00000000-0000-7000-8000-000000000008",
        provider_name="Diocese",
        provider_kind=ProviderKind.RECORDS,
        root_original_ids=(source_id,),
        quality=None,
        analysis_note="",
    )


def _chain(
    *,
    proven: bool = True,
    witnesses: tuple[SupportedBy, ...] | None = None,
    conflicts: tuple[Contradiction, ...] = (),
    media_segments: tuple[str, ...] = ("baptised 19 January 1812",),
) -> ProvenanceChain:
    legs = ChainLegs(
        conflicts=conflicts,
        calculation=(),
        gate_failures=() if proven else ("no primary source",),
    )
    return build_chain(
        ChainClaim(
            claim_id=CLAIM,
            claim_type=ClaimType.BIRTH,
            subject_person_id="PER-00000000-0000-7000-8000-000000000009",
            status=ClaimStatus.PROVEN if proven else ClaimStatus.HYPOTHESIS,
            band=None,
            score=None,
            policy_version=1,
            subject_label="Stankievič, Adam",
        ),
        witnesses
        if witnesses is not None
        else (
            _witness(EXTRACT_A, PRIMARY, SourceTier.PRIMARY, 95, "baptised 19 January 1812"),
            _witness(EXTRACT_B, ORAL, SourceTier.ORAL_HISTORY, 40, "Adam was born in 1812"),
        ),
        legs,
    )


def _draft(transport: FakeTransport, chain: ProvenanceChain, budget: TokenBudget) -> Any:
    return draft_proof_argument(
        ChatClient(transport, "http://stub"),
        model="q2_0",
        package=build_package(chain, budget),
        budget=budget,
    )


def _tight_budget() -> TokenBudget:
    """A window that fits the thesis and the primary extract, and nothing more."""
    return TokenBudget(
        context_total=WITNESS_ONLY_WINDOW + 64,
        response_reserve=64,
        prompt_tokens=WITNESS_ONLY_WINDOW,
    )


def test_a_run_cancelled_before_the_request_never_reaches_the_model() -> None:
    """SPEC 6 rule 3: cancelling before the call sends nothing, and drafts nothing.

    The transport records every prompt it was given. Zero prompts is the only proof that the
    cancellation was honoured before a token was spent, rather than after the answer arrived.
    """
    transport = FakeTransport("The register names Adam, born 1812.")
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(DraftRefused, match="cancelled before the model was asked"):
        draft_proof_argument(
            ChatClient(transport, "http://stub"),
            model="q2_0",
            package=build_package(_chain(), drafting_budget(DEFAULT_CONTEXT_TOKENS)),
            budget=drafting_budget(DEFAULT_CONTEXT_TOKENS),
            settings=DraftSettings(cancel=cancel),
        )
    assert transport.prompts == [], "the model was never asked"


def test_a_run_cancelled_while_the_model_thinks_discards_the_half_draft() -> None:
    """SPEC 6 rule 3 at the moment a researcher actually stops: mid-generation.

    The event is set by the transport, so it is set while the call is in flight. The answer that
    comes back is real prose, and it is thrown away: an unfinished argument is more dangerous than
    no argument, because it reads like one.
    """
    cancel = threading.Event()

    class InterruptingTransport(FakeTransport):
        def request(self, method: str, url: str, payload: Any = None, timeout: float = 30.0) -> Any:
            cancel.set()
            return super().request(method, url, payload, timeout)

    with pytest.raises(DraftRefused, match="discarded"):
        draft_proof_argument(
            ChatClient(InterruptingTransport("The register names Adam, born 1812."), "http://stub"),
            model="q2_0",
            package=build_package(_chain(), drafting_budget(DEFAULT_CONTEXT_TOKENS)),
            budget=drafting_budget(DEFAULT_CONTEXT_TOKENS),
            settings=DraftSettings(cancel=cancel),
        )
    assert cancel.is_set()


def test_a_witness_with_no_root_original_is_still_written_as_a_witness() -> None:
    """SPEC 4: absence is stated, not invented. A derived extract with no named original is
    described by what it is, not by a lineage the database never recorded."""
    orphan = SupportedBy(
        claim_id=CLAIM,
        evidence_id=EXTRACT_B,
        evidence_type=EvidenceType.BIRTH_DATE,
        extracted_text="a clerk's copy of the entry, no original named",
        confidence=50,
        transcript_segment_ids=(SEGMENT,),
        source_id="SRC-00000000-0000-7000-8000-000000000004",
        source_title="Clerk's copy",
        citation="index volume 3",
        record_date=None,
        repository_reference=None,
        retrieved_at=MOMENT.isoformat(),
        tier=SourceTier.SECONDARY,
        provider_id="PRD-00000000-0000-7000-8000-000000000008",
        provider_name="Diocese",
        provider_kind=ProviderKind.RECORDS,
        root_original_ids=(),
        quality=None,
        analysis_note="",
    )
    package = build_package(_chain(proven=False, witnesses=(orphan,)), drafting_budget(128000))
    leg = next(item for item in package.legs if item.kind == "witness")
    assert "descends from" not in leg.text, "the package invented a lineage the chain does not have"
    assert "clerk's copy" in leg.text


def test_a_conclusion_with_no_extract_is_refused_before_any_model_is_asked() -> None:
    """SPEC 4: an argument from nothing is an assertion, and fluent prose reads like evidence."""
    with pytest.raises(DraftRefused, match="no extract quoted"):
        build_package(_chain(proven=False, witnesses=()), drafting_budget(128000))


def test_the_package_puts_the_best_document_first() -> None:
    """SPEC 5: the best document governs, so it is also the first thing the model reads."""
    package = build_package(_chain(), budget_from_context(128000))
    assert package.legs[0].kind == "claim"
    refs = [leg.ref for leg in package.legs if leg.kind == "witness"]
    assert refs[0] == EXTRACT_A, "the primary extract precedes the oral tradition"
    assert "primary" in package.legs[1].text and "oral" in package.legs[2].text


def test_a_window_big_enough_for_the_chain_drops_nothing() -> None:
    """Truncation is a consequence of the budget, not the default behaviour."""
    package = build_package(_chain(), drafting_budget(128000))
    assert not package.omitted
    assert len(package.legs) == LEG_COUNT


def test_a_small_window_truncates_and_names_what_it_dropped() -> None:
    """SPEC 6 rule 4: the legs beyond the budget are reported, never silently lost."""
    package = build_package(_chain(), _tight_budget())
    assert len(package.legs) == KEPT_LEG_COUNT and len(package.omitted) == OMITTED_LEG_COUNT
    assert "baptised 19 January 1812" in package.text()
    assert "Adam was born in 1812" not in package.text()
    assert any(leg.ref == EXTRACT_B for leg in package.omitted)
    assert package.estimated_tokens() == KEPT_TOKENS <= _tight_budget().prompt_tokens
    dropped = sum(estimate_tokens(leg.text) for leg in package.omitted)
    assert KEPT_TOKENS + dropped == FULL_PACKAGE_TOKENS, "nothing vanished between the two counts"


def test_the_thesis_is_never_the_first_leg_dropped() -> None:
    """A package that dropped the claim line would have nothing to argue about."""
    starved = TokenBudget(context_total=128, response_reserve=64, prompt_tokens=1)
    package = build_package(_chain(), starved)
    assert package.legs[0].kind == "claim"
    assert package.legs[0].ref == CLAIM
    assert len(package.legs) == 1, "only the thesis survived a 1-token window"


def test_a_draft_must_write_at_zero_temperature() -> None:
    """SPEC 6 rule 5: temperature 0 and the prompt recorded."""
    transport = FakeTransport("The register names Adam, born 1812.")
    _draft(transport, _chain(), drafting_budget(DEFAULT_CONTEXT_TOKENS))
    assert transport.temperatures == [0.0]
    assert "EVIDENCE:" in transport.prompts[0]
    assert "never state a conclusion as proven" in transport.prompts[0]


def test_the_evidence_block_the_model_sees_is_the_one_the_guard_checks() -> None:
    """No gap between what the model is shown and what the validator compares against."""
    transport = FakeTransport("The register names Adam, born 1812.")
    draft = _draft(transport, _chain(), drafting_budget(DEFAULT_CONTEXT_TOKENS))
    shown = transport.prompts[0].split("EVIDENCE:\n", 1)[1]
    assert shown == draft.package.text()


def test_a_draft_citing_a_document_the_chain_never_gave_is_refused() -> None:
    """SPEC 6 rule 2, the failure mode drafting is most exposed to."""
    invented = "EVI-11111111-1111-1111-1111-111111111111"
    transport = FakeTransport(f"The register and {invented} both give the date 1812.")
    with pytest.raises(DraftRefused, match="does not contain"):
        _draft(transport, _chain(), drafting_budget(4096))


def test_a_year_the_package_never_supplied_is_refused() -> None:
    """A date is as citable as a document, and just as easy to invent."""
    transport = FakeTransport("Adam was baptised in 1814, two years after the register entry.")
    with pytest.raises(DraftRefused, match="1814"):
        _draft(transport, _chain(), drafting_budget(4096))


def test_an_identifier_the_model_capitalised_is_still_checked() -> None:
    """The guard checks citations, not formatting.

    A model that writes the uuid in capitals names the same kind of identifier. A pattern that
    only matched the exact case this database stores would let a fabricated citation through on a
    technicality (SPEC 6 rule 2).
    """
    transport = FakeTransport(
        "Both EVI-11111111-1111-1111-1111-111111111111 and its twin confirm it."
    )
    with pytest.raises(DraftRefused, match="does not contain"):
        _draft(transport, _chain(), drafting_budget(4096))


def test_a_year_taken_from_the_package_is_allowed_to_be_cited() -> None:
    """The guard refuses what was not supplied, not every date the prose mentions."""
    transport = FakeTransport("The register entry of 1812 is the only primary statement.")
    draft = _draft(transport, _chain(), drafting_budget(DEFAULT_CONTEXT_TOKENS))
    assert "1812" in draft.package.text(), "the year the draft cites is in the package it was shown"


def test_a_draft_citing_a_leg_the_window_dropped_is_refused() -> None:
    """A real identifier the model was never shown is still an invented citation.

    The dropped leg exists in the database, so a naive guard that checked the chain rather
    than the window would let the draft cite something it could not have read (SPEC 6 rule 2).
    """
    transport = FakeTransport(f"{EXTRACT_B} is weak, but the register is not.")
    with pytest.raises(DraftRefused, match="does not contain"):
        _draft(transport, _chain(), _tight_budget())


def test_a_draft_that_calls_an_unproven_conclusion_proven_is_refused() -> None:
    """SPEC 5: the gate decides PROVEN. A fluent paragraph cannot."""
    transport = FakeTransport("The family notebook alone is enough: the birth is proven.")
    with pytest.raises(DraftRefused, match="the word 'proven' for the gate alone"):
        _draft(transport, _chain(proven=False), drafting_budget(4096))


def test_a_draft_that_reports_the_verdict_honestly_is_not_refused() -> None:
    """The guard stops overstatement, not honest hedging."""
    transport = FakeTransport(
        "The notebook is not proven on its own, and the chain says so: no primary source names it."
    )
    draft = _draft(transport, _chain(proven=False), drafting_budget(4096))
    assert "not proven" in draft.package.verdict


def test_assertions_of_certainty_beyond_the_word_proven_are_caught() -> None:
    """SPEC 5 names the gate as the only source of `PROVEN`; synonyms are the same claim.

    Each of these reads as a verdict without using the forbidden word, which is why the pattern
    looks for a copula or a verb of proving rather than for the word "proven" alone.
    """
    for phrasing in (
        "The evidence is conclusive about the birth year.",
        "Two records have been proved independent of each other.",
        "The parish entry proves that the father was Adam.",
        "This is a settled fact of the family record.",
        "The register states it definitively.",
        "The claim holds beyond reasonable doubt.",
    ):
        with pytest.raises(DraftRefused, match="the gate says not proven"):
            _draft(FakeTransport(phrasing), _chain(proven=False), drafting_budget(4096))


def test_the_chains_own_words_about_the_verdict_are_not_a_proof_claim() -> None:
    """The package text contains "needs proven", and a draft quoting it is telling the truth.

    Refusing on the bare word would reject a draft that repeats the gate's own sentence, which
    makes the guard unusable on exactly the chains it is meant to explain.
    """
    chain = _chain(proven=False)
    quoted = chain.failed_conditions[0] if chain.failed_conditions else chain.verdict
    transport = FakeTransport(
        f"The chain says {quoted}; one source is not enough, and the conclusion is not proven."
    )
    draft = _draft(transport, chain, drafting_budget(4096))
    assert quoted in draft.package.text(), "the phrase the draft quotes is the gate's own wording"


def test_a_conclusion_with_no_witnesses_is_refused_before_the_model_is_asked() -> None:
    """An argument from nothing reads like evidence, so it never gets written at all."""
    transport = FakeTransport("Nothing here, but it sounds fine.")
    with pytest.raises(DraftRefused, match="nothing to argue from"):
        _draft(transport, _chain(witnesses=()), drafting_budget(4096))
    assert transport.prompts == [], "the refusal happened before any request left the process"


def test_a_draft_cut_off_at_the_ceiling_is_not_an_argument() -> None:
    """A half-written proof argument is the kind of thing a reader trusts anyway."""
    transport = FakeTransport(
        "The register names Adam, born 1812, and then the model ran out of room", "length"
    )
    with pytest.raises(AiProtocolError, match="cut at the"):
        _draft(transport, _chain(), drafting_budget(4096))


def test_an_empty_answer_produces_no_draft() -> None:
    """Silence from the model is reported as silence, not padded into prose."""
    transport = FakeTransport("   ")
    with pytest.raises(AiProtocolError, match="no draft"):
        _draft(transport, _chain(), drafting_budget(4096))


def test_the_draft_response_reserve_is_capped_and_honest() -> None:
    """SPEC 6 rule 4: a 128k window does not mean one paragraph gets all of it."""
    big = drafting_budget(128_000)
    assert big.response_reserve == MAX_DRAFT_RESERVE
    assert big.prompt_tokens == big.context_total - big.response_reserve
    assert drafting_budget(None).response_reserve == min(
        DEFAULT_CONTEXT_TOKENS // 4, MAX_DRAFT_RESERVE
    )


def test_conflicts_reach_the_package_with_both_sides() -> None:
    """SPEC 4: both alternatives persist, so the argument sees both."""
    conflict = Contradiction(
        id=CONFLICT,
        subject_kind="claim",
        subject_id=CLAIM,
        field_name="birth_date",
        explanation="the notebook gives a year the register does not",
        sides=(
            ContradictionSide(side=1, assertion="1812", evidence_id=EXTRACT_A),
            ContradictionSide(side=2, assertion="1810"),
        ),
        severity=ConflictSeverity.MINOR,
    )
    package = build_package(_chain(conflicts=(conflict,)), budget_from_context(128000))
    text = package.text()
    assert "side 1: 1812" in text and "side 2: 1810" in text
    assert CONFLICT in package.identifiers


def test_the_header_is_deterministic_and_carries_the_audit_trail() -> None:
    """SPEC 11 golden-file tier: the report's fixed parts are pinned, the prose is not."""
    transport = FakeTransport("The register names Adam, born 1812.")
    draft = _draft(transport, _chain(), drafting_budget(128000))
    rendered = render_draft(draft)
    assert rendered.splitlines() == [
        f"# Proof argument for claim {CLAIM}",
        "Verdict: proven",
        "Model: q2_0",
        f"Prompt: {DRAFT_PROMPT_HASH[:16]}",
        f"Evidence shown: {LEG_COUNT} leg(s)",
        "",
        "The register names Adam, born 1812.",
    ]
    assert draft.prompt_hash == DRAFT_PROMPT_HASH
    assert draft.prompt_tokens == 900 and draft.completion_tokens == 210


def test_the_header_lists_what_the_window_could_not_carry() -> None:
    """A proof argument that omits evidence says so, in the header, not in the prose."""
    rendered = render_draft(
        _draft(FakeTransport("The register names Adam, born 1812."), _chain(), _tight_budget())
    )
    assert (
        f"Not shown to the model ({OMITTED_LEG_COUNT} leg(s) beyond the token budget):" in rendered
    )
    assert EXTRACT_B in rendered and "gap" in rendered
