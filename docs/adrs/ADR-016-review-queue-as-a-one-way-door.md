# ADR-016 — The review queue is a one-way door

Status: accepted (Task 1.12, SPEC §6 rule 1). Schema change approved under SPEC §12 by the
project owner before the migration was written.

## The problem

A transcription model has already read the page. It knows the birth date, the mother's name and
the marriage year. If the next step writes that straight into the family tree, then a machine's
guess is a conclusion in the database, and there is no way for a researcher to tell which
conclusions a human actually made. SPEC §6 rule 1 says the answer is a holding pen: `proposed_evidence`,
never the conclusion table directly.

The tempting shortcut is to reuse the claim table with `status = HYPOTHESIS`, since `Hypothesis`
already exists and every read path already filters on status. It saves a table and it looks
equivalent. It is not: a claim row carries a source and evidence from the moment it is born, so
the scoring engine would see it the instant it is written, and "pending review" would become a
flag we have to remember to check everywhere rather than a structural fact.

## Decision

Add `proposed_evidence` as its own table, with a status lifecycle (`pending` → `accepted` /
`rejected`) enforced in SQL and in code:

- Every proposal names the **source the model was shown**, and the FK is `RESTRICT`. A proposal
  with no source could never become evidence, so it cannot be inserted at all.
- The `CHECK` clauses make an impossible state unrepresentable: a decision without a timestamp,
  or an acceptance without the claim id it produced.
- `ProposalRepository.decide` refuses any actor that is not a `USER`. A model approving its own
  output would be recorded in the append-only provenance log as an `ACCEPTED` event — the log
  would show the exact lie, and the code refuses it first.
- Accepting writes an **evidence row** citing the existing source plus the model's own extracted
  text, then creates the claim from that evidence, and the proposal records the claim id. Rejection
  writes nothing anywhere except the decision itself and its reason.

Lineage claims (parent/child) are refused, not queued, exactly as manual capture refuses them:
an AI that infers a father from a parish page has made a genealogical argument, not a transcription.

## Why not the alternatives

- **HYPOTHESIS claims** — see above; the queue becomes an after-the-fact filter.
- **Reusing `transcript_segment`** — the table holds only text, so proposals with no transcript
  (a manual note, a field extracted from an index card) would have nowhere to live. It also mixes
  "words on a page" with "conclusions about a person" in one row, which makes provenance harder to
  read for exactly the person who needs it.
- **Writing the claim and marking it unproven** — that is the shortcut the SPEC names as forbidden,
  and it makes every downstream read a correctness question about status filters.

## Consequences

- A reviewer's decision is a first-class audit event with before/after snapshots.
- The queue is append-only and never deleted, matching the rest of the DB.
- Accepting a proposal costs one more row than the shortcut would, and buys a check that a
  reviewer can audit without trusting any code.
