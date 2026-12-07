# Tasks

## 1. Move the living context

- [x] 1.1 Add the project context block to `openspec/config.yaml`: objective, non-goals,
      architecture decisions, module map, layering rules, spec source of truth.
- [x] 1.2 Confirm every SPEC section in the proposal's checklist has a named home.

## 2. Retire the documents

- [x] 2.1 Delete `SPEC.md`.
- [x] 2.2 Delete `CAPABILITY-MAP.md`.
- [x] 2.3 Remove the `SPEC.md`/`CAPABILITY-MAP.md` temporary exception from `AGENTS.md` section 5.
- [x] 2.4 Remove `spec.md` and `capability-map.md` from `scripts/check_workspace.py`'s root allowlist.
- [x] 2.5 Repoint `README.md`'s document table at `openspec/specs/` and remove the two dead links.

## 3. Verification

- [x] 3.1 `openspec validate --all --strict` passes (21 passed after `skip_specs: true`).
- [x] 3.2 `uv run python scripts/check_workspace.py --strict` reports 0 error(s), 0 warning(s).
- [x] 3.3 `rg` finds no runtime read of either file (docstring references remain in src/tests; historical).
- [x] 3.4 `uv run pytest tests/unit/test_layering.py tests/unit/test_cli.py` passes (16 passed).
- [x] 3.5 Archive the change and confirm `openspec list` shows it inactive.
