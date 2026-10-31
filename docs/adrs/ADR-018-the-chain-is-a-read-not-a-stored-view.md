# ADR-018 — The provenance chain is assembled from the traversal plus narrow legs

Status: accepted (Task 1.14, SPEC §1 story 5, §13, §14 acceptance 4).

## The problem

SPEC §1 story 5 asks for one click and eight legs: claim → evidence → source → repository →
citation → confidence calculation → contradictions → reasoning path. `SqliteGraphStore.explain_claim`
already answers four of them in a single CTE (SPEC §13's "single-call explainability path"): support,
extract, source, provider, root originals. The remaining four — the stored calculation, the
disagreements, the media and its transcription, the audit trail — are not graph edges, and the
schema has no column that holds them together.

Three ways to get the rest:

1. **Widen the traversal.** Add `claim_score_component`, `contradiction`, `media_link`,
   `transcript_segment` and `provenance_log` to the same CTE. One round trip, one query, and a
   Cartesian product: three supports × two conflicts × four segments × ten audit entries is twenty-four
   rows for one conclusion, and a witness count computed from those rows would count a witness once
   per unrelated leg. Correctness here depends on the researcher's data volume, not on the rule.
2. **A SQL view** (`CREATE VIEW claim_chain AS ...`). Views are read-only, index-friendly, and would
   serve every surface. But a view can only project columns; it cannot say "not proven", cannot name
   a missing leg, and cannot order an explanation by SPEC §5's conditions. The verdict is a judgement
   over the rows, not a row.
3. **The traversal plus narrow keyed reads.** The spine stays one query; each extra leg is a
   keyed read on ids the traversal already returned.

## Decision

The chain is read, never stored: `app/chain_view.py` calls `explain_claim` once for the spine, then
`ClaimRepository.components`, `ContradictionRepository.for_conclusion`,
`TranscriptRepository.for_ids` and `provenance_log.entries_for` for the legs, and hands all of it to
the pure builder in `evidence/chain.py`. Option 1 was rejected because its row count is a
multiplication of independent cardinalities; option 2 because a view has no way to express a verdict
or a gap.

Five reads for one conclusion is not a performance risk: SPEC §13's deterministic-read target is p95
under 200 ms, and each narrow read here is an indexed lookup on ids the traversal already returned.

## Consequences

- No surface — CLI, API, browser, report — assembles a chain on its own. A fourth reader that
  stitched its own legs would have to be proven identical to the first, which is the same defect
  ADR-017 removed for the band floor.
- Chain retrieval is measurable as a traversal plus four lookups, so §13's budget can be tested per
  leg rather than guessed at.
- If a leg is empty, that emptiness is data the builder sees, not a row that a view would have
  silently dropped from the join (see ADR-020).
