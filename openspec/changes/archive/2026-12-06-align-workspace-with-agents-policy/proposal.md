# Proposal

## Why

The repository structure predates `AGENTS.md`. Planning documents sit outside OpenSpec, non-standard folders exist under `openspec/`, tool output lands where the policy forbids it, and the root holds scratch-like files. The workspace no longer matches the policy the project agreed to follow.

## What Changes

- Create one OpenSpec change that records the alignment work; it carries no spec delta because no system behavior changes.
- Audit every top-level entry, everything inside `openspec/`, documents outside OpenSpec, tool output and harness files, and classify each as KEEP, MIGRATE, DELETE-CANDIDATE or UNKNOWN.
- After human approval at gate G1: migrate or remove the approved items, untrack files that should be ignored, redirect Python tool output under `.scratch/`, and add the `check_workspace.py` hygiene check wired into Tier 2.
- Directory contracts (EGM bootstrap) and drift reports (EGM drift) are follow-up phases run by the human; they are listed but not executed in this change.

## Capabilities

### New Capabilities

None. This change alters folder structure, `.gitignore`, tool output configuration and adds a hygiene script. No requirement of the running system changes, so the change sets `skip_specs: true` in `.openspec.yaml` instead of inventing a spec delta.

### Modified Capabilities

None.

## Impact

- No production code behavior change.
- Affects repository structure, `.gitignore`, Python tool output configuration (`pyproject.toml` or equivalent), and adds `scripts/check_workspace.py`.
- No API, dependency or data change.
