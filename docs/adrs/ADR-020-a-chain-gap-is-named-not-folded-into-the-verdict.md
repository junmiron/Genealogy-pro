# ADR-020 — A missing leg is named beside the verdict, never folded into it

Status: accepted (Task 1.14, SPEC §1 story 5, §4, §5, §14 acceptance 4).

## The problem

SPEC §1 story 5 ends with: "If any link is missing, the UI must say *not proven*." Read literally,
that makes a chain's completeness the definition of proof — and §5's gate does not mention media,
transcription, or the audit trail at all. A source may be perfectly citable with no scan attached:
SPEC §4 requires a citation, not an image. A record captured as a born-digital text citation has
nothing to photograph.

Three readings:

1. **Every absent leg flips the verdict to "not proven".** Rejected: it would make the gate say one
   thing and the chain another. A conclusion that passes §5's five conditions and has no scan would
   be labelled unproven by the same screen that just showed it passing — and the researcher would
   reasonably stop trusting either number.
2. **Omit absent legs.** Rejected outright by SPEC §4: "absence is a value, never a lie by
   omission". A chain that simply does not mention the media section is a chain that looks complete.
3. **Verdict from the gate; gaps reported separately, in the chain.** Chosen.

## Decision

`ProvenanceChain` carries two independent lists:

- `failed_conditions` — SPEC §5's gate conditions, in §5's order, only when the gate fails.
- `gaps` — legs the chain does not have: no extract quoted, no repository named for a source, no
  scan or photo attached, no transcription recorded, no calculation stored, no audit entries.

"No disagreement recorded" is deliberately *not* a gap: a conclusion with no conflict is not missing
something, and calling it one would teach researchers to distrust an empty list.

The reasoning path itself is the audit trail. If `provenance_log.verify_chain` reports a break, the
chain says so in `integrity` rather than presenting a partial trail as the whole story: the trail is
the one leg whose completeness cannot be checked leg by leg.

## Consequences

- "Not proven" always has a reason attached, and the reason is the gate's, never a formatting choice.
- A researcher can tell the difference between "this is unproven" and "this is proven but
  undocumented", which is the distinction v3 collapsed.
- Reports and exports that render the chain must render both lists; a renderer that drops `gaps` is
  the same lie by omission option 2 rejected.
