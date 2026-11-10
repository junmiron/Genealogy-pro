# ADR-029 — The layer boundary is an AST test, and the chain-to-package step sits in the shell

Status: accepted (Task 1.21, SPEC §12, CAPABILITY-MAP "Cycles: none"). Ratified 2026-11-10.

Code: `tests/unit/test_layering.py`, `src/genealogy_pro/ai/narrative.py`,
`src/genealogy_pro/app/draft_package.py`.

## Context

SPEC §12 says `evidence/` must be free of imports from `ai/`, `providers/` and `app/`, and the
CAPABILITY-MAP calls that boundary "enforced". Until Task 1.21 the enforcement was a comment plus a
review habit. A second model backend and a proof-argument drafter both arrived at the same moment,
and drafting is exactly the feature that would naturally reach for the scoring core: to write a
proof argument you want the chain, and the chain lives in `evidence/chain.py`.

`ai/narrative.py` briefly did import `genealogy_pro.evidence.chain`. That import is not harmful in
isolation — `build_chain` is a pure read — but it makes a score depend on a layer that can talk to a
model. The moment `ai/` can eat the reasoning core, the same rows no longer guarantee the same
verdict, which is the property SPEC §5 exists to protect.

## Decision

Two rules, both enforced by code:

1. **The boundary is an AST test.** `tests/unit/test_layering.py` parses every module under
   `src/genealogy_pro/` with the standard library and asserts the forbidden edges. A comment is not
   enforcement; a test that fails in the same commit as the offending import is.
2. **Reading a chain is a shell job; drafting and guarding are AI-layer jobs.** `app/draft_package.py`
   walks the chain, orders the legs and truncates them to the model's window. `ai/narrative.py`
   receives a `DraftPackage` of plain data and owns the prompt, the citation guard, the verdict guard
   and the deterministic header.

## Consequences

- Positive: the layering rule survives a future contributor who does not read the SPEC. The
  `ai/` package cannot write, cannot reach storage, and cannot reach the scoring core, and each of
  those is a separate assertion in the test file.
- Positive: `DraftPackage` is a data contract. The fixture replay in SPEC §11 reconstructs it from
  recorded bytes without touching the database, which is only possible because the package is plain
  legs rather than a chain object.
- Negative: the priority ordering lives in the shell rather than next to the drafting code, so a
  reader looking for "what the model was shown" starts in `app/`, not `ai/`. The docstring in
  `app/draft_package.py` names the SPEC clauses that decide the order, so the rule is at least findable.
- Harder: the AST test reads imports, not dynamic access. `importlib` or a string passed to
  `__import__` would slip through. That is accepted — the test catches the ordinary case, which is a
  normal `from x import y` line appearing in a diff.
