"""Drafting the argument behind a conclusion, from the package the chain actually holds.

SPEC §6 lists narrative drafting as an AI capability and rule 4 gives it its shape: the prose is
built from a deterministic evidence package, priority-ordered, truncated to the model's window,
with the dropped legs named rather than silently lost. Rule 2 then decides whether a draft may be
shown at all: every identifier and every year it cites has to be in the package, and a draft that
cites a document the chain never supplied is refused outright rather than quietly corrected.

The verdict guard is the third promise, and the one no other module can make for it. SPEC §5 says
the gate decides PROVEN and the model never does. A fluent paragraph that says "proven" about a
chain the gate failed is the most convincing failure mode this project has, because it reads like
the answer. So the draft is checked against the chain's own verdict before anybody sees it.

Nothing here writes a row. A draft is printed or saved; the researcher decides what it becomes.
"""

from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import dataclass
from typing import Final

from .extraction import CitationPackage
from .lmstudio import (
    DEFAULT_CONTEXT_TOKENS,
    AiError,
    AiProtocolError,
    ChatClient,
    TokenBudget,
    budget_from_context,
)

#: SPEC §6 rule 4 reserves response room out of the loaded model's context. A proof argument is
#: shorter than a page transcription but longer than a chat reply, so it gets its own reserve,
#: capped so a 128k window is not spent on one paragraph.
MAX_DRAFT_RESERVE: Final[int] = 4096

#: Three letters, then a UUIDv7: every identifier in this database is built that way (SPEC §4), so
#: one pattern covers every entity kind instead of a prefix list that goes stale when one is added.
#: `re.IGNORECASE` is not a courtesy: the pattern is written in the case this database actually
#: uses, but a model that capitalises a uuid still names an identifier, and a guard that let
#: "EVI-...FF" through because of two capital letters would be checking formatting, not citations.
_IDENTIFIER: Final[re.Pattern[str]] = re.compile(
    r"\b[A-Z]{3}-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.IGNORECASE
)


class DraftRefused(AiError):
    """The draft cited something the package never contained, or a verdict the gate denied."""


@dataclass(frozen=True, slots=True)
class DraftSettings:
    """Call-site controls for one drafting request.

    Kept as an object for the same reason `TranscriptionSettings` is: timeout and cancellation
    belong together, and a caller who passes one should not have to remember the other. SPEC 6
    rule 3 lists cancellation as part of the AI contract; the event is checked before the request
    is sent and again when the answer lands.
    """

    timeout: float = 120.0
    cancel: threading.Event | None = None


def estimate_tokens(text: str) -> int:
    """How many tokens this stretch of text is likely to cost.

    There is no tokenizer in the standard library and adding one needs SPEC §12's approval, so the
    budget is enforced with the four-characters-per-token rule of thumb the model servers themselves
    use. It is an estimate, and it is used only to decide what to drop -- the real count is reported
    from the response's usage field (SPEC §6 rule 4's budget is about the window, not exact
    arithmetic). Public so the package builder in the shell measures a leg the same way the package
    reports itself; two estimates that disagree would make the header lie about what was dropped.
    """
    return max(1, len(text) // 4)


def drafting_budget(context_length: int | None) -> TokenBudget:
    """The window a proof argument may use, sized to the model that is loaded."""
    total = context_length if context_length is not None else DEFAULT_CONTEXT_TOKENS
    reserve = min(total // 4, MAX_DRAFT_RESERVE)
    return budget_from_context(context_length, response_reserve=reserve)


@dataclass(frozen=True, slots=True)
class PackageLeg:
    """One block of evidence, in the order the researcher is allowed to read it.

    `ref` is the identifier the leg names -- empty for the claim line itself, which names no
    document. A leg without a `ref` can never be cited by a draft, so the validator does not have
    to guess what a paragraph of prose was supposed to come from.
    """

    kind: str
    ref: str
    text: str


@dataclass(frozen=True, slots=True)
class DraftPackage:
    """The whole chain, flattened to the text the model is shown.

    `omitted` is not an error path: a 4k-context model simply cannot carry a hundred witnesses.
    SPEC §6 rule 4 requires the truncation to be explicit, so the legs that fell out are kept here
    and printed in the draft's header. A silently shortened package would let a proof argument
    claim completeness it does not have.
    """

    claim_id: str
    verdict: str
    proven: bool
    legs: tuple[PackageLeg, ...]
    omitted: tuple[PackageLeg, ...]

    @property
    def identifiers(self) -> frozenset[str]:
        return frozenset(leg.ref for leg in (*self.legs, *self.omitted) if leg.ref)

    def text(self) -> str:
        return "\n\n".join(f"[{leg.kind}] {leg.ref}\n{leg.text}" for leg in self.legs)

    def guard(self) -> CitationPackage:
        """The containment check the extraction uses, over what the model was actually shown.

        Reusing `CitationPackage` rather than writing a second matcher is the point: rule 2 is one
        rule, and two implementations of it would drift the way ADR-019 says gates must not. The
        identifier set is the *kept* legs only: a draft that cites a leg the window dropped cannot
        have read it, so that citation is invented no matter how real the identifier is.
        """
        return CitationPackage.from_text(
            self.text(), identifiers=tuple(leg.ref for leg in self.legs if leg.ref)
        )

    def estimated_tokens(self) -> int:
        """What the package costs, measured the same way the builder measured each leg."""
        return sum(estimate_tokens(leg.text) for leg in self.legs)

    def fits(self, budget: TokenBudget) -> bool:
        return self.estimated_tokens() <= budget.prompt_tokens


DRAFT_PROMPT: Final[str] = (
    "You are writing a proof argument for one genealogical conclusion, for a researcher who "
    "checks everything.\n"
    "Write from the EVIDENCE block below and nothing else. Do not add names, dates, places or "
    "documents that are not in it, and do not fill gaps from what you know about the period.\n"
    "Cite the evidence by the identifiers printed in square brackets. Say plainly which legs are "
    "missing, and never state a conclusion as proven unless the verdict line says it is proven.\n"
    "Three short paragraphs: what the sources say, where they disagree or fall short, and what "
    "the verdict rests on.\n"
)


#: Hashed from the fixed instruction text, not from the evidence block: the prompt is the thing
#: that must be reproducible (SPEC §6 rule 5), and the evidence varies with the claim.
DRAFT_PROMPT_HASH: Final[str] = hashlib.sha256(DRAFT_PROMPT.encode("utf-8")).hexdigest()

_YEAR: Final[re.Pattern[str]] = re.compile(r"\b(?:1[0-9]{3}|20[0-9]{2})\b")
#: What counts as *claiming* proof. A bare mention of the word is not a claim: the chain's own
#: wording ("the band is possible but needs proven", "not proven") reaches the draft verbatim, and
#: refusing on the word alone would refuse a draft that is quoting the gate back at the
#: researcher. An assertion needs a copula or a verb of proving.
_NEGATED_PROOF: Final[re.Pattern[str]] = re.compile(
    r"\b(?:not|never|no longer|cannot be|can not be|hardly|scarcely|needs?|yet)\s+proven\b"
    r"|\bunproven\b",
    re.IGNORECASE,
)
_PROOF_ASSERTION: Final[re.Pattern[str]] = re.compile(
    r"\b(?:is|are|was|were|has|have|had)\s+been\s+(?:proven|proved)\b"
    r"|\b(?:is|are|was|were)\s+(?:proven|proved)\b"
    r"|\bproves\b|\bproved\s+that\b"
    r"|\b(?:conclusive|conclusively|definitive|definitively)\b"
    r"|\b(?:settled|established|undoubted)\s+fact\b"
    r"|\bbeyond\s+(?:all\s+)?reasonable\s+doubt\b",
    re.IGNORECASE,
)


def _citations_outside_the_package(draft: str, package: DraftPackage) -> tuple[str, ...]:
    """Identifier tokens and years the draft uses that the package never supplied.

    A year is checked the same way as an identifier. The package text is the only world the model
    was given, so a document or a date that appears in the prose and nowhere in the package came
    from the model's memory, not from the chain (SPEC §6 rule 2).
    """
    guard = package.guard()
    invented = [token for token in _IDENTIFIER.findall(draft) if not guard.contains(token)]
    invented += [year for year in _YEAR.findall(draft) if not guard.contains(year)]
    return tuple(dict.fromkeys(invented))


def guard_draft(package: DraftPackage, draft: str) -> None:
    """Refuse a draft that cites what the package never supplied, or claims a verdict it lacks.

    Public because SPEC §11's fixture replay feeds recorded model prose back through exactly this
    gate; a private helper would make the replay test rebuild the rules, and two implementations of
    rule 2 drift apart (ADR-019).
    """
    invented = _citations_outside_the_package(draft, package)
    if invented:
        raise DraftRefused(
            f"the draft cites {', '.join(invented[:5])}, which the evidence package does not "
            "contain (SPEC §6 rule 2); the whole draft is refused rather than trimmed"
        )
    overstated = _overstates_the_verdict(draft, package.proven)
    if overstated:
        raise DraftRefused(
            f"the draft says '{overstated}' while the gate says {package.verdict}; SPEC §5 keeps "
            "the word 'proven' for the gate alone"
        )


def _overstates_the_verdict(draft: str, proven: bool) -> str | None:
    """The sentence where the draft asserts proof the gate did not grant, or None.

    Negated and qualified uses of the word are removed first, so a draft that reports the gate's
    own phrase "needs proven" is not refused for saying the thing the chain said.
    """
    if proven:
        return None
    scan = _NEGATED_PROOF.sub("", draft)
    match = _PROOF_ASSERTION.search(scan)
    return match.group(0) if match else None


@dataclass(frozen=True, slots=True)
class Draft:
    """The argument, plus everything needed to audit how it was made."""

    text: str
    model: str
    prompt_hash: str
    package: DraftPackage
    prompt_tokens: int | None
    completion_tokens: int | None


def draft_proof_argument(
    client: ChatClient,
    *,
    model: str,
    package: DraftPackage,
    budget: TokenBudget,
    settings: DraftSettings | None = None,
) -> Draft:
    """Draft the argument, then check it against the package the chain produced.

    The package is built by the shell (`app.draft_package`), not here: reading the reasoning core is
    a shell job, and SPEC §12 forbids the AI layer from reaching it. What this function owns is the
    prompt, the refusal, and the audit trail the draft carries.

    `cancel` is SPEC §6 rule 3's cancellation clause: checked before the request is sent and again
    when the answer lands, so a researcher who stops the run gets a refusal rather than a partial
    argument. A half-written proof argument is the dangerous case -- it reads like an argument.
    """
    settings = settings if settings is not None else DraftSettings()
    if settings.cancel is not None and settings.cancel.is_set():
        raise DraftRefused("cancelled before the model was asked; nothing was drafted")
    result = client.chat(
        [{"role": "user", "content": f"{DRAFT_PROMPT}EVIDENCE:\n{package.text()}"}],
        model=model,
        budget=budget,
        temperature=0.0,
        timeout=settings.timeout,
    )
    if settings.cancel is not None and settings.cancel.is_set():
        raise DraftRefused(
            "cancelled while the model was thinking; the unfinished draft is discarded, not printed"
        )
    draft = result.content.strip()
    if not draft:
        raise AiProtocolError(
            f"the model returned no draft for {package.claim_id}; nothing was invented in its place"
        )
    if result.finish_reason == "length":
        raise AiProtocolError(
            f"the draft was cut at the {budget.response_reserve}-token ceiling before it ended; "
            "a half-written proof argument is not an argument — raise the ceiling or draft a "
            "shorter claim"
        )

    guard_draft(package, draft)

    return Draft(
        text=draft,
        model=result.model,
        prompt_hash=DRAFT_PROMPT_HASH,
        package=package,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
    )


def render_draft(draft: Draft) -> str:
    """Deterministic Markdown around the model's prose.

    The header is written here, not by the model: the verdict, the model id, the prompt hash and
    the omitted legs are facts the draft must carry (SPEC §6 rules 4 and 5, SPEC §5's "show how the
    number was reached"). That is also what makes the report golden-file testable — the prose is
    the only part that can move.
    """
    package = draft.package
    lines = [
        f"# Proof argument for claim {package.claim_id}",
        f"Verdict: {package.verdict}",
        f"Model: {draft.model}",
        f"Prompt: {draft.prompt_hash[:16]}",
        f"Evidence shown: {len(package.legs)} leg(s)",
        "",
        draft.text,
        "",
    ]
    if package.omitted:
        lines.append(
            f"Not shown to the model ({len(package.omitted)} leg(s) beyond the token budget): "
            + ", ".join(leg.ref or leg.kind for leg in package.omitted)
        )
    return "\n".join(lines)
