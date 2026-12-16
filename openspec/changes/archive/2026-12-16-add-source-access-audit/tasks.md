# Tasks

## 1. Access profile and derived method

- [x] 1.1 Validate `open_registers[].access` in `packs/loader.py`; verify with tests for a valid profile, an unknown field, an unknown value, a declared method and no profile.
- [x] 1.2 Add `providers/access.py` deriving method, unattended flag and reason; verify with a parametrised test holding one case per scenario in the `archive-connectors` delta, using an injected date.
- [x] 1.3 Carry method and reason through `CountryPacksCatalog` and the research routes; verify with API tests that custom and unprofiled sources report `manual`.
- [x] 1.4 Show the method and reason on each lead in the deep research panel; verify with a vitest render test.

## 2. Audit tool and agent instructions

- [x] 2.1 Write `scripts/audit_sources.py`; verify against local fixture pages (plain form, captcha, login, 403, robots disallow, forbidding source) with no live request in any test.
- [x] 2.2 Create `.agents/skills/audit-source-links/SKILL.md` from the design; verify `python scripts/check_workspace.py` passes.

## 3. Audit Argentina

- [x] 3.1 Ask the user to approve the live run for `ar`; verify the approval is in the conversation before any request.
- [x] 3.2 Follow the skill for all four sources, write their profiles and fix their links, starting with the CEMLA search address; verify the pack loads and each fixed link was seen to work by the script or the user.
- [x] 3.3 Propose the Archivo General de la Nación immigrant search as its own source and add it once the user approves; verify it has a profile.

## 4. Audit Spain

- [x] 4.1 With the user's approval, follow the skill for `es`; verify every source has a profile, using `unreachable` or `unknown` where nothing could be seen.
- [x] 4.2 Propose sources for `es-ES.galicia` and add only those the user approves; verify each added source has a profile.
- [x] 4.3 List `ar`, `es` and `es-ES.galicia` as audited; verify the completeness test fails when a profile is removed.

## 5. Verification

- [x] 5.1 Run `uv run python scripts/gate.py --full` and `openspec validate add-source-access-audit --strict`; report commands, exit codes and counts.

## Workflow follow-up

- Run the skill for `it`, `pl` and `us`, one pack at a time, then for new countries the user chooses.
- Archive the change once the gate passes.
