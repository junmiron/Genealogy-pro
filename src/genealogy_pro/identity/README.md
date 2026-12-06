# identity

## Overview
`genealogy_pro.identity` scores and queues potential person-identity matches for human review. It computes signal-based scores/bands, enqueues merge candidates, and records confirm/reject decisions.

## Interface
- `classify(score: int | float) -> str`: maps score to band label. [`score.py:classify`]
- `score_from_signals(signals: dict[str, float]) -> int`: computes numeric score from signal map. [`score.py:score_from_signals`]
- Candidate models/errors: `MergeCandidateStatus`, `IdentitySuggestion`, `MergeCandidate`, `MergeCandidateError`, `CandidateNotFoundError`, `CandidateNotPendingError`, `CandidateBelowThresholdError`. [`candidate.py:MergeCandidateStatus`, `candidate.py:IdentitySuggestion`, `candidate.py:MergeCandidate`]
- `MergeCandidateRepository(_Writer)`: repository for merge candidate queue operations (enqueue/list/get/decide paths). [`queue.py:MergeCandidateRepository`]
- Internal guards/helpers: `_score_candidate`, `_require_pending`, `_require_updated`. [`queue.py:_score_candidate`, `queue.py:_require_pending`, `queue.py:_require_updated`]

## Invariants
- Candidate score is derived from signals and classified into the configured bands. [`score.py:score_from_signals`, `score.py:classify`, `queue.py:_score_candidate`]
- Candidates must be pending for decision operations; missing/not-pending/below-threshold cases raise explicit errors. [`queue.py:_require_pending`, `candidate.py:CandidateNotFoundError`, `candidate.py:CandidateBelowThresholdError`]
- Identity resolution is queue/decision oriented; no automatic person-row merge is performed by this module. [`candidate.py:IdentitySuggestion`, `queue.py:MergeCandidateRepository`]

## Side Effects
- Reads/writes merge candidate records in SQLite via repository methods. [`queue.py:MergeCandidateRepository`]

## Verification
- Run: `pytest`
