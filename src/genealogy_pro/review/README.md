# review

## Overview
`genealogy_pro.review` manages the human-review queue for proposed evidence. It converts extracted records into review proposals, lists pending entries, and records accept/reject decisions with provenance.

## Interface
- Errors: `ReviewError`, `ProposalNotFoundError`, `AlreadyDecidedError`, `MissingReasonError`, `NotAcceptableError`. [`queue.py:ReviewError`]
- Queue models: `Decision`, `QueueEntry`, `Correction`. [`queue.py:Decision`, `queue.py:QueueEntry`, `queue.py:Correction`]
- `entry(conn, proposal_id) -> QueueEntry`: loads one proposal/queue entry. [`queue.py:entry`]
- `queue(conn, *, person_id=None) -> tuple[QueueEntry, ...]`: lists queue entries, optionally filtered by person. [`queue.py:queue`]
- `accept(...)`: accepts a pending proposal (with optional correction) and records decision/provenance. [`queue.py:accept`]
- `reject(...)`: rejects a pending proposal with reason and records decision/provenance. [`queue.py:reject`]
- Intake models: `IntakeContext`, `IntakeReport`. [`intake.py:IntakeContext`, `intake.py:IntakeReport`]
- `proposals_from_extraction(record: ExtractedRecord, context: IntakeContext) -> IntakeReport`: maps extracted record data into proposed evidence entries. [`intake.py:proposals_from_extraction`]

## Invariants
- Only pending proposals can be decided; missing/already-decided/not-acceptable cases raise explicit errors. [`queue.py:_require_pending`, `queue.py:AlreadyDecidedError`, `queue.py:NotAcceptableError`]
- Reject/decision flows require a reason where enforced (`MissingReasonError`). [`queue.py:MissingReasonError`, `queue.py:reject`]
- Queue decisions are recorded through repository/provenance-aware operations (not silent status mutation). [`queue.py:accept`, `queue.py:reject`]

## Side Effects
- Reads/writes review proposal and decision state in SQLite via repositories. [`queue.py:queue`, `queue.py:accept`, `queue.py:reject`]
- Accept may create/update evidence/claim-related records as part of the review workflow. [`queue.py:accept`]

## Verification
- Run: `pytest`
