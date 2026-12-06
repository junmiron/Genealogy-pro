# evidence

## Overview
`genealogy_pro.evidence` implements deterministic evidence logic: scoring, proof/chain assembly, contradiction/conflict detection, coverage/gap analysis, timeline/projection/tree views, rescoring, and validation.

## Interface
- Scoring/policy: `scoring.py`, `policy.py` (score components, gates, thresholds). [`scoring.py:*`, `policy.py:*`]
- Chain/projection/tree: `chain.py`, `projection.py`, `tree_view.py` (provenance chains, conclusion projection, tree rendering data). [`chain.py:*`, `projection.py:*`, `tree_view.py:*`]
- Consistency/conflicts: `consistency_checker.py`, `conflict_scan.py`, `contradictions.py`, `validation.py`. [`consistency_checker.py:*`, `conflict_scan.py:*`, `contradictions.py:*`, `validation.py:*`]
- Coverage/timeline/rescoring: `coverage.py`, `timeline.py`, `rescoring.py`. [`coverage.py:*`, `timeline.py:*`, `rescoring.py:*`]

## Invariants
- Evidence decisions are deterministic and derived from stored records, not model guesses. [`scoring.py:*`, `chain.py:*`]
- Contradictions/conflicts are surfaced as explicit records/results rather than silently resolved. [`conflict_scan.py:*`, `contradictions.py:*`]
- Coverage/timeline/projection are read models over claims/evidence/roles. [`coverage.py:*`, `timeline.py:*`, `projection.py:*`]

## Side Effects
- Primarily read/query over DB connections; rescoring/contradiction workflows may persist computed outcomes through repository/storage calls. [`rescoring.py:*`, `contradictions.py:*`]

## Verification
- Run: `pytest`
