# Architecture Decision Records

Decisions that constrain future work, written down so the reasoning outlives the conversation that
produced it. SPEC.md remains authoritative for *what* the system does; an ADR records *why a contested
choice was made and what it costs*.

## Index

| # | Decision | Status | One line |
|---|---|---|---|
| [ADR-001](ADR-001-sqlite-as-system-of-record.md) | SQLite/WAL as system of record; stdlib-only deterministic core | Accepted | Zero-install storage with `synchronous=FULL` and RESTRICT everywhere; Neo4j stays an adapter behind a port, not a fork. |
| [ADR-002](ADR-002-derived-conclusions-with-role-edges.md) | Conclusions are derived: reified claims with role edges | Accepted | No child-of edge exists, so competing parentage coexists and the tree is a projection. |
| [ADR-003](ADR-003-append-only-provenance-in-the-same-transaction.md) | Every mutation logged, append-only, same transaction | Accepted | Row and audit entry commit together or not at all; triggers refuse to edit history; unknown words fail closed. |
| [ADR-004](ADR-004-proven-gate-at-95-with-independent-originals.md) | `PROVEN` requires 95 and two independent root originals | Accepted | v3's 85 contradicted its own GPS criteria; witnesses are counted as originals, not custodians. **Cited by SPEC §5.** |
| [ADR-005](ADR-005-search-as-derived-data-with-one-health-operation.md) | Search is derived data with one health operation | Accepted | External-content FTS5, user text treated as data never syntax, and no check that cannot fail. |
| [ADR-006](ADR-006-deterministic-jsonl-backups-empty-target-only.md) | Byte-deterministic JSONL archives; empty-target restore only | Accepted | Two backups of unchanged data are byte-identical; integrity is demanded at restore, never withheld from backup. |
| [ADR-007](ADR-007-record-date-on-the-source.md) | Store when a document was created or published (`source.created_or_published`) | Accepted | Without it `event_proximity` is always "unknown", capping every score at 94 — so `PROVEN` (95) was unreachable in every database. Never derived from retrieval time, never backfilled. |
| [ADR-008](ADR-008-score-carries-its-explanation.md) | A score carries its explanation and cannot be built inconsistent with it | Accepted | `domain/scoring.py` validates on construction: five components once each, parts summing to the total (half-up), band derived. Storage persists without re-checking. |
| [ADR-009](ADR-009-severity-derived-from-comparison.md) | Conflict severity is derived from the comparison, never typed | Accepted | `CONFLICTING` → major blocks proof; an undecidable pair (`INDETERMINATE`) records **no** conflict — a gap to look for, not a disagreement to adjudicate. Both alternatives become rows so 0.7 "resolved in favour" has a referent. |
| [ADR-010](ADR-010-findings-additive-and-advice-is-not-adjudication.md) | Validation findings are additive to the gate; advice is not adjudication | Accepted | `proof_check()` stays the only writer of "proven"; a Finding names a rule *broken by what is there* while a gap names what is missing. Recommendations rank with scoring's own `record_strength` and answer `None` rather than inventing a tiebreak. |
| [ADR-011](ADR-011-competing-parents-detected-by-recorded-position.md) | Competing parents are detected by recorded position, never settled by projection | Accepted (interpretation flagged for ratification) | A conflict is two candidates in one `ParentSlot`, or more than two parents for a child -- not "a mother and a father". Parents order by id, unscored links cannot draw an edge, weak links are reported rather than omitted. |
| [ADR-012](ADR-012-stated-positions-outrank-inferred-ones.md) | Stated positions outrank inferred ones (`mother`/`father` role edges) | Accepted (ratified by user delegation) | HUSB/WIFE arrive as stated role edges; slot resolution is stated first, recorded sex second; a candidate named in both positions is flagged and left unplaced. Closes ADR-011's under-reporting gap for what real exports carry. |
| [ADR-013](ADR-013-tree-rule-enforced-at-write-time.md) | The tree rule gets write-time enforcement (`min_authority_backed_sources`) | Accepted (ratified by user delegation) | T4/T5 sources corroborate but can never satisfy `PROVEN` on their own — enforced in the gate, not only by score arithmetic a pack re-weight could break. Invisible under default weights; pinned by field and failure text. |
| [ADR-014](ADR-014-remote-media-and-married-name-index.md) | Remote media has no hash yet; married names get their own index | Accepted (both options chosen by the user) | `media_object.sha256` becomes nullable (NULL = not fetched yet, never a placeholder), and `name_variant_fts` makes a married surname find the person whose own row carries the paternal one. |
| [ADR-015](ADR-015-media-association-is-an-edge-to-one-owner.md) | Media association is a `media_link` edge to exactly one owner (person or claim) | Accepted (schema approved by the user) | The file's own saying — whose photograph this is — gets a guarded home: typed foreign-key owners, one live link per (media, owner, role), tombstones not deletes, person retirement blocked while links are live. |
| [ADR-016](ADR-016-review-queue-as-a-one-way-door.md) | AI output enters through `proposed_evidence`, a table nothing else reads | Accepted (schema approved by the user, 2026-10-31) | A pending model guess cannot reach scoring or any read path; leaving the queue requires a human decision, recorded as a provenance event. |
| [ADR-017](ADR-017-band-floor-lives-in-the-policy.md) | The tree band floor is a policy field, not a display constant | Accepted | One `tree_band_floor` on `ConfidencePolicy` decides which lines draw; CLI, API, browser and report cannot each write their own, and it is a display floor, so it does not bump `policy_version`. |
| [ADR-018](ADR-018-the-chain-is-a-read-not-a-stored-view.md) | The provenance chain is assembled at read time, not stored as a view | Accepted | One traversal for the spine plus narrow keyed reads for the legs; a widened CTE multiplies rows and a SQL view cannot express a verdict or a gap. |
| [ADR-019](ADR-019-the-verdict-is-recomputed-not-inherited-from-status.md) | The chain's verdict is recomputed from live evidence, not inherited from `claim.status` | Accepted | A `PROVEN` claim whose best witness was retired reads "not proven" the moment it stops meeting the gate; the gate has exactly one evaluator. |
| [ADR-020](ADR-020-a-chain-gap-is-named-not-folded-into-the-verdict.md) | A missing chain leg is named beside the verdict, never folded into it | Accepted | "No repository named" is a gap the researcher can act on; collapsing gaps into "not proven" would make an absence look like a judgement. |
| [ADR-021](ADR-021-conflicts-are-filed-by-a-typed-verb.md) | A swept conflict is filed by `gpro conflicts scan`, not by a claim write | Accepted | Detecting at write time files a disagreement against a record still being typed and puts the comparison engine on the hot path; detecting only at the gate leaves a `HYPOTHESIS` unexamined. |
| [ADR-022](ADR-022-model-export-registers-its-own-identity-keys.md) | An export is built from rows, and registers its own `_UID` keys in the same transaction as the file write | Accepted | Re-emitting the last parsed file exports whoever's tree arrived last; an export without `_UID` mints duplicate people on re-import, which SPEC §6 rule 6 forbids. |
| [ADR-023](ADR-023-score-written-by-the-change-that-caused-it.md) | One seam turns rows into a stored score, and an unchanged re-score writes nothing | Accepted | `evidence/rescoring.py` is the only place a score is computed from rows; scoring at read time spends the §13 budget and loses the audit trail, and writing on every recompute fills the log with non-events. |
| [ADR-024](ADR-024-a-region-pack-is-bound-to-the-database-not-inferred.md) | A pack is chosen for a database and stored in `meta`; nothing infers it | Accepted | Inferring a region from a surname or provider makes the same tree read differently in two places; a pack changes what can be read, never the confidence policy. |
| [ADR-025](ADR-025-one-connection-per-request-across-worker-threads.md) | The API opens a connection per request, with SQLite's thread guard lifted for that connection only | Accepted | FastAPI resolves the dependency on one worker and runs the body on another; a shared connection or a pool trades the per-request ownership the integrity rules depend on. |
| [ADR-026](ADR-026-a-second-backend-behind-one-registry.md) | A second model backend (Strata) behind one registry; capability is proved, not parsed | Accepted (user request, 2026-11-10) | No module outside `ai/backends.py` names a provider; vision is answered by showing the model a 1×1 red pixel, because Strata's catalog has no field that says it can see. |
| [ADR-027](ADR-027-ai-tests-replay-recorded-bytes.md) | AI behaviour is tested by replaying recorded bytes, not by a hand-written fake | Accepted (2026-11-10) | A fake returns what the test author expected the server to say; `scripts/record_llm_fixtures.py` captures what it actually said, refusals included, and the replay suite asserts on those bytes without a GPU. |
| [ADR-028](ADR-028-a-drafted-proof-argument-is-checked-against-the-chain.md) | A drafted proof argument is refused whole if it cites outside the package or asserts a verdict the gate denied | Accepted (2026-11-10) | A fluent paragraph calling a `possible` conclusion `proven` is the least visible failure this project has; the package the chain produced is the only citation world a draft may reference. |
| [ADR-029](ADR-029-the-layer-boundary-is-an-ast-test.md) | The `evidence/` boundary is enforced by an AST test; the chain-to-package step lives in the shell, not in `ai/` | Accepted (2026-11-10) | A proof argument naturally wants to import the scoring core. Letting `ai/` eat `evidence/` makes a verdict depend on a layer that can talk to a model, which is the one thing SPEC 5 cannot afford. |
| [ADR-030](ADR-030-the-model-servers-absence-is-a-report-not-an-exception.md) | The model server's state is a cached read the screen can show, never an exception | Accepted (2026-11-10) | SPEC 14 acceptance 7 asks for AI affordances visibly disabled rather than erroring; a browser cannot read a CLI exit code, so the status endpoint has to answer 200 with what is off and why. |
## When an ADR is required

SPEC §12 and §"Maintenance" make two cases mandatory:

- **Any schema change** (migration) or policy/threshold change — SPEC §5 already cites [ADR-004](ADR-004-proven-gate-at-95-with-independent-originals.md)
  by number, so **the numbering is load-bearing**: never renumber an accepted ADR to tidy up.
- Any decision where a reasonable reader would ask "why not the obvious other way?" — that question is
  what an ADR answers, and it is cheapest to answer once.

## Format

`ADR-NNN-kebab-title.md`, with a status/date/task/spec/code header, then **Context** (the force, not the
solution), **Decision** (what is now true, in imperative terms, naming the files), **Alternatives
considered** (real options and why they lost — an ADR without rejected options has recorded a preference,
not a decision), and **Consequences** (including what got harder, and anything measured rather than
assumed).

Statuses: `Proposed` → `Accepted` → `Superseded by ADR-NNN`. An accepted ADR is never edited after the
fact except to correct facts; a changed mind gets a new number.
