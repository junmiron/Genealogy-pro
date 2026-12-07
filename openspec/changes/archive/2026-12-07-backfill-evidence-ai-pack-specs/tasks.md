# Tasks

## 1. Backfill specs

- [x] 1.1 Write `specs/evidence-engine/spec.md` from SPEC §5 and the shipped policy, scoring and proof-gate code.
- [x] 1.2 Write `specs/model-bridge/spec.md` from SPEC §6 and the shipped `ai/` package.
- [x] 1.3 Write `specs/region-packs/spec.md` from SPEC §7, `docs/packs.md` and the shipped loader.

## 2. Verification

- [x] 2.1 `openspec validate backfill-evidence-ai-pack-specs --strict` passes ("Change is valid"; repository-wide `--all --strict` reports 8 passed).
- [x] 2.2 Targeted suites pass: `uv run pytest tests/unit/evidence tests/unit/ai tests/unit/packs tests/unit/normalization tests/unit/test_layering.py tests/integration/test_ai_off_surfaces.py tests/integration/test_ai_status_api.py tests/integration/test_pack_wiring.py tests/integration/test_provenance_invariants.py` -> 1028 passed, exit 0.
- [x] 2.3 `uv run python scripts/check_workspace.py --strict` reports 0 error(s), 0 warning(s).
- [x] 2.4 Sync delta specs into `openspec/specs/` and archive the change; `openspec list` shows it inactive. Merged with the agent-driven sync, validated with `openspec validate --all --strict`, then archived with `openspec archive ... --skip-specs`.

## Scenario coverage map

Every scenario restates behavior a shipped test already asserts. The table names the file that proves each group.

| Capability | Scenario group | Test file |
|---|---|---|
| evidence-engine | policy version persisted, band derived from score | `tests/unit/evidence/test_policy.py`, `tests/integration/test_provenance_invariants.py` |
| evidence-engine | weights must sum, replay determinism, best document governs, unknown proximity | `tests/unit/evidence/test_policy.py`, `tests/unit/evidence/test_scoring.py` |
| evidence-engine | explanation does not add up | `tests/unit/domain/test_scoring.py` |
| evidence-engine | unresolved major conflict, empty evidence set | `tests/unit/evidence/test_scoring.py` |
| evidence-engine | citation quality outranks tier, tree cannot self-promote | `tests/unit/evidence/test_scoring.py` |
| evidence-engine | proof gate conditions, all failures reported | `tests/integration/test_provenance_invariants.py` |
| evidence-engine | derivative sources collapse, all-tree claim | `tests/integration/test_provenance_invariants.py` |
| model-bridge | registry, typo names choices, own address only | `tests/unit/ai/test_backends.py` |
| model-bridge | preflight states, no database writes | `tests/integration/test_ai_off_surfaces.py`, `tests/unit/ai/test_lmstudio.py`, `tests/unit/ai/test_strata.py` |
| model-bridge | read-only guard refuses writes | `tests/unit/ai/test_lmstudio.py` |
| model-bridge | fabricated citation, unproven called proven | `tests/unit/ai/test_narrative.py`, `tests/unit/ai/test_extraction.py` |
| model-bridge | cancellation before and during a request | `tests/unit/ai/test_narrative.py` |
| model-bridge | truncation names what it dropped | `tests/unit/ai/test_narrative.py` |
| model-bridge | zero temperature, AI-off surfaces | `tests/unit/ai/test_narrative.py`, `tests/integration/test_ai_off_surfaces.py` |
| region-packs | shipped packs load, no invented QID | `tests/unit/packs/test_shipped_packs.py` |
| region-packs | binding validated, nothing inferred | `tests/integration/test_pack_wiring.py` |
| region-packs | loader refusals, weight override refused | `tests/unit/packs/test_pack_loader.py` |
| region-packs | folding layering, rule order stability | `tests/unit/normalization/test_names.py` |

## 3. Follow-up (not this change)

- Batch 3: `gedcom`, `capture-manual`, `transcription-extraction` (SPEC §4 import identity, §8 commands, §5 transcription bands, §13 transcription budget).
- Batch 4: `privacy-export`, `reports`, `app-shell-ui`.
- Batch 5: `archive-connectors`, `identity-resolution`, `graphrag-retrieval`, `research-planner`.
- Batch 6: `fan-analysis`, `migration-analysis`, `mcp-server`.
- Final batch: retire `SPEC.md` and `CAPABILITY-MAP.md` once every SPEC section has a capability home.
