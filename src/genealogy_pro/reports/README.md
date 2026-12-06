# reports

## Overview
`genealogy_pro.reports` builds report documents for genealogical outputs. It defines a small report document model/rendering helpers and builds proof-argument reports from provenance chains.

## Interface
- Report document model: `ReportRow`, `ReportSection`, `ReportDocument`, `esc`. [`document.py:ReportRow`, `document.py:ReportSection`, `document.py:ReportDocument`, `document.py:esc`]
- `build_proof_argument(chain: ProvenanceChain, *, redacted: bool = False) -> ReportDocument`: builds a proof-argument report from a provenance chain. [`argument.py:build_proof_argument`]
- Internal helpers for strength/caveat/source naming/reference year. [`argument.py:_strength`, `argument.py:_score_caveat`, `argument.py:_source_name`, `argument.py:_reference_year`]

## Invariants
- Reports are constructed as structured `ReportDocument`/section/row objects (not direct UI rendering). [`document.py:ReportDocument`, `argument.py:build_proof_argument`]
- Proof-argument output reflects the supplied `ProvenanceChain`; redaction is controlled by the `redacted` flag. [`argument.py:build_proof_argument`]
- Text escaping goes through `esc` for safe HTML/text rendering. [`document.py:esc`]

## Side Effects
- Pure in-memory report construction; no DB/network/file writes.

## Verification
- Run: `pytest`
