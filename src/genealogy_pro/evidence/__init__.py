"""Deterministic evidence engine (SPEC.md §5).

Imported by path — `evidence.policy`, then `evidence.scoring` from Task 1.2 — so a caller depends on
the piece it needs. This package may import `domain-model`, `normalization` and `storage-sqlite`. It
must never import an AI or connector module: that direction is what keeps a score reproducible with
LM Studio switched off (CAPABILITY-MAP, SPEC.md §3 AD-5).
"""
