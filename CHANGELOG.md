# Changelog

Numbers here are gate outputs, not adjectives. Every line names what a command proved.

## Linux AppImage release (2026-12-23)

**Added.** A Linux x86_64 AppImage release (OpenSpec change `add-linux-appimage-release`). `scripts/installer/build-appimage.sh` builds the SPA, freezes the app with `scripts/installer/genealogy-pro-linux.spec` (`gpro` CLI + `GenealogyPro` entry point, bundled `web/dist`, migrations), assembles an AppDir (`AppRun` with `gpro` passthrough, `scripts/installer/genealogy-pro.desktop`, 256×256 `scripts/installer/genealogy-pro.png`) and packages it with pinned appimagetool 1.9.1 verified by SHA-256. Launching the AppImage starts the loopback workspace and opens the default browser; `./GenealogyPro-<version>-x86_64.AppImage gpro ...` runs the bundled CLI. On Linux the desktop entry point uses `BrowserWindow` (opens the default browser, waits for SIGINT/SIGTERM, reopens the URL on a second launch while the POSIX instance guard keeps one server) instead of Windows WebView2.

**Linux AI support.** Cloud API keys can now be saved on Linux: `secrets.bin` is written atomically with mode `0600` under `~/.local/share/GenealogyPro/` (filesystem permissions, not encryption; Windows keeps DPAPI). The managed llama.cpp runtime manifest gains pinned Linux archives for the same `b13465` release — CPU (`llama-b13465-bin-ubuntu-x64.tar.gz`), Vulkan (`llama-b13465-bin-ubuntu-vulkan-x64.tar.gz`) and CUDA 13.5 (`llama-b13465-bin-ubuntu-cuda-13.5-x64.tar.gz` + `cudart-llama-b13465-bin-ubuntu-cuda-13.5-x64.tar.gz`) — verified by SHA-256; extraction supports tar.gz, keeps `llama-server`, `llama-cli` and `lib*.so*`, marks the executables, and installed-executable lookup uses `llama-server` off Windows. Linux hardware detection reads `nvidia-smi` on PATH first, then `/sys/class/drm` vendor and `mem_info_vram_total` for AMD/Intel cards, skipping cards with unknown VRAM.

**Release automation.** `.github/workflows/gates.yml` gains a `linux-appimage` job (builds, smoke-runs the bundled CLI, uploads the AppImage and `.sha256`) and a tag-gated `release` job after all gates and both build jobs: it verifies the tag matches the `pyproject.toml` version, writes `SHA256SUMS`, and publishes a GitHub Release with the Windows installer, the Linux AppImage and their SHA-256 files. README, `src/genealogy_pro/app/README.md` and `src/genealogy_pro/ai/README.md` document Linux install, data locations, the key-storage caveat and the release process.

## Windows desktop release (2026-12-18)

**Added.** A Windows 11 desktop app and installer (OpenSpec change `add-windows-desktop-release`). `GenealogyPro.exe` opens the existing FastAPI API and built React SPA in a WebView2 window from a `127.0.0.1` loopback server on an OS-assigned port; `gpro.exe` is the console CLI. Both come from one PyInstaller onedir payload (`scripts/installer/genealogy-pro.spec`) bundled with `web/dist`, packaged per-machine by Inno Setup (`scripts/installer/genealogy-pro.iss`) into Program Files with Start Menu/Desktop shortcuts, an uninstall entry and a WebView2 Evergreen bootstrap check. `scripts/installer/build.ps1` builds the frontend, payload and installer (with an optional `signtool` step when `WINDOWS_CERT_PFX` is set) and writes `GenealogyPro-Setup-<version>-x64.exe` plus `.sha256` to `.scratch/tmp/installer/`; the `windows-installer` CI job runs it after the backend and frontend gates and uploads both artifacts.

**User data.** Per-user state lives under `%LOCALAPPDATA%\\GenealogyPro\\` (`settings.json`, DPAPI-protected `secrets.bin`, `logs\\`, `models\\`, `runtime\\`, `cache\\`); the library defaults to `%USERPROFILE%\\Documents\\Genealogy Pro\\`. Nothing is written under Program Files and the existing CLI/development defaults (`data/genealogy.db`, `gpro serve` on `127.0.0.1:8765`) are unchanged.

**First-run wizard.** The `Set up AI` / `Configurar la IA` dialog shows the data-location notice and library path before any choice: **Local AI** (detected hardware, recommended Qwen/Gemma vision model, size, context and licence; download stays disabled until the licence is confirmed; progress and cancel; failures report reason and guidance while the workspace stays usable), **Cloud AI** (HTTPS base URL except loopback, model, masked write-only key, test result without echoing the key) and **Skip for now**. The same dialog reopens from the header `AI settings` / `Ajustes de IA` button, with English and Spanish strings.

**Managed local AI and cloud provider.** Registered `cloud` and `local` backends, a DPAPI-protected cloud key, a Qwen/Gemma vision-only GGUF catalog with pinned repo, revision, sizes, SHA-256 and licence, the fit rule and VRAM tiers, resumable checksum-verified cancellable downloads, a pinned llama.cpp `b13465` manifest selecting CUDA/Vulkan/CPU, and one supervised `llama-server` on `127.0.0.1` with a per-launch `--api-key`, Job Object child teardown and visible failure states. Setup API endpoints: `GET /api/setup/status`, `PUT /api/setup/choice`, `PUT /api/setup/cloud`, `GET /api/setup/models`, `POST/DELETE /api/setup/download`.

**Verification.** `pytest --ignore=tests/e2e --cov=src/genealogy_pro --cov-branch --cov-report=json:...`: 2985 passed, 2 skipped, exit 0; every SPEC section 11 branch tier passes (overall 3898/4372 branches, 89.16%). `ruff check`, `ruff format --check`, `mypy src scripts`, `scripts/check_workspace.py` and `openspec validate add-windows-desktop-release --strict` exit 0. Frontend `npm run lint`, `npm run test -- --run` (276 passed) and `npm run build` exit 0. The frozen PyInstaller payload (81.7 MB) passed a smoke run: `db init` migrated through `0013_research_run`, `gedcom import`/`export` round-tripped, `serve` answered `/api/health` and served the bundled SPA, and `GenealogyPro.exe` opened a window titled `Genealogy Pro`. `scripts/installer/build.ps1` built `GenealogyPro-Setup-0.1.0-x64.exe` (335,510,109 bytes, SHA-256 `46ce94e8e92dbfaf0d786d94254f8ae45c93b598c30874d389b6ee4660047c5b`) with Inno Setup 6.7.4 from `D:\Code\Tools\InnoSetup6\`. The installer was exercised end to end in two passes. With the production script and a `/CURRENTUSER /DIR=...` override it passed fresh install, first-run status gate, Skip, Cloud against a loopback stub with a write-only key, Local downloading Gemma 3 4B on the RTX 5090 Vulkan runtime with `vision=True` at context 8192, second-launch activation, window close stopping the server, v0.1.1 upgrade preserving the library/settings/secrets, and uninstall removing program files, shortcuts and registry entry while keeping user data. The elevated per-machine path was also run with UAC accepted: default install into `C:\Program Files\Genealogy Pro` with common Start Menu shortcuts and an HKLM uninstall entry, installed-app launch/Skip/second-launch/close, v0.1.1 upgrade preserving settings and library, and silent uninstall removing program files, shortcuts and registry entry while keeping user settings and library. After measuring the 4004 s full-suite baseline, `scripts/gate.py` now allows 7200 s per subprocess; on clean tree `6dabd42`, `uv run python scripts/gate.py --full` passed in 5734.1 s, GREEN, 2985 passed and 2 skipped (record `.scratch/gate-records/20261219T175814Z.json`, dirty false).

## Tooling — a gate claim must name the run that made it (2026-11-19)

**Added.** `scripts/check_gate_claims.py` and a run record under `.scratch/gate-records/`. The M3 close bullet in this repo's own ledger claimed a full gate "completed successfully (exit code 0, GREEN, 464.6s)" and was believed for a week; no file in `.scratch/` has ever contained `464.6s (unverified: the retracted figure, quoted precisely as the claim being corrected)`, and the three M3 runs that survive are all RED — `m3_gate_result.txt` 375.4s, `gate_output.log` 645.3s, `gate_m3_final.log` 505.0s. Nothing in the toolchain could tell that sentence from a true one, so now it can: every verdict-plus-wall-time in `tasks/todo.md` and `CHANGELOG.md` must cite an artifact that exists, and that artifact must record the same timing and the same verdict; an acceptance tally must appear in the artifact it is attributed to; and a cited run record must name a revision HEAD descends from — which is what catches a GREEN sentence about a tree this checkout is not built on.

**The stage has teeth.** `scripts/gate.py` runs the checker as its **last stage** in every mode, so the gate that was supposed to be the proof reddens on an invented citation. Measured: a planted line claiming `999.9s (unverified: a planted claim, the point is that it is rejected) — GREEN` and `99 of 99 items verified` against a real artifact gave **2 unsupported claims, exit 1**, while the true `41 of 41` in that same sentence passed. `unverified:` written after a figure waives that figure alone — a correction bullet legitimately quotes the retracted number next to the real ones — and the summary counts the waivers. `--skip-claims` exists for one case: a run whose purpose is to be the proof of a doc fix that has not landed yet. `tests/unit/test_gate_claim_checker.py` holds 19 tests, one asserting that this repo's real ledgers satisfy the checker today, one pinning the citation grammar (a regex matching nothing is a gate checking zero claims).

**The record.** Every run — GREEN or RED — writes `.scratch/gate-records/<utc>Z.json`: revision, branch, `dirty`, `argv`, every stage verdict captured where stages are actually reported, the failure list, and counts read back from the run's own output — each runner's tally as `{verified, total, skipped, failed}`, the pytest pass count keyed per stage (`backend_tests_passed` for the full suite, `tests_passed_<slice>` for a slice, so a slice record can never be quoted as the suite's size), and branch totals from `coverage.json` **only when that file is newer than the run started**, so a `--slice` run cannot adopt a previous full run's tier numbers. Counts are captured whatever the stage's verdict, because a RED run's tally is the number a reader needs most: the RED record at `.scratch/gate-records/20261119T142228Z.json` (716.7s, `failures=["backend suite", "acceptance scripts/m1_acceptance.py"]`) still reports `40 of 41 acceptance items verified, 0 skipped (no model server), 0 blocked, 1 failed` (`.scratch/g209.txt`). Finding the pytest pass count needed a fix of its own: `pyproject.toml`'s `addopts` already carries `-q` and `gate.py` passed a second one, which puts pytest at quiet level 2 — a level that never prints the `N passed` line at all. That is why the ledger's test counts were prose from memory rather than numbers from a log.

**Measured on this tree.** Full closing gate `.scratch/g208.txt`: 747.5s — GREEN, 13 stages, 41 of 41 acceptance items verified; 22 of 22 M2 acceptance items verified; 17 of 17 M4 acceptance items verified. The next full run `.scratch/g209.txt` came back 716.9s — RED on two things this diff does not touch: the SPEC §13 graph-traversal budget at the margin (`.scratch/perf_p95_probe.txt`: 6 isolated re-runs, 5 passed, 1 failed at 406.67 ms against a 400 ms p95 bar), and m1's AI item failing rather than skipping because Strata is up serving `iq3_s`, which has no vision (`40 of 41 acceptance items verified, 0 skipped (no model server), 0 blocked, 1 failed`). Both are recorded as open reproducibility items rather than relaxed. The checker's own verdict on this tree: **0 unsupported claim(s), 10 unconfirmed detail(s) across 920 lines (1 line(s) explicitly unverified)**.


## M4 — hybrid retrieval and the research planner (2026-11-19)

**Added.** `gpro retrieval query "<question>"`, `gpro retrieval index`, `gpro research plan "<question>"`, `POST /api/graphrag/query`, `POST /api/research/plan` (ADR-034). A question goes through two halves at once: FTS5 bm25 over source titles, citations and extract text, and a cosine pass over the rows carrying a 384-dim CPU vector (`paraphrase-multilingual-MiniLM-L12-v2`, the optional `retrieval` extra). They merge by row, at `0.4` lexical + `0.6` vector. The meaning half is not decorative: measured on the acceptance corpus, the English word `birth` — which appears nowhere in a Galician/Spanish archive — returns **0 items lexically and 2 reached only by meaning**.

**Honesty is payload.** Every package carries `token_count`, `token_budget` and `omitted_evidence {count, reason}`. A budget of 589 against a 590-token answer keeps 10 items and states the one it left out. Below the evidence floor the system refuses: exit 0, `refusal_reason` in the JSON, and the near-miss items still listed, so the researcher sees what fell short instead of an empty screen. An empty result says `"no matches"` or `"below the score floor"`, never a bare zero that reads as "the archive holds nothing else".

**Planner.** Deterministic rules, no model: numbered tasks, priorities, a session file beside the database so a plan resumes, and a gap report that compares the evidence kinds the plan asked for against the kinds a retrieval pass actually returned. `claim` and `proof_argument` stay missing until a human writes them down.

**Fixed.** Two things were wrong before they shipped, each now driven by a test. `gpro db backup` refused **every M4 database**: `source.embedding BLOB` tripped the JSONL bytes guard (35 backup/restore tests errored), which would have left a researcher's records with no copy at all in exchange for vectors the app can regenerate — vectors are now left out of the archive as derived, nullable data, and `gpro db restore` prints what it left out and names `gpro retrieval index` as the verb that puts them back. A generated plan kept offering "form a hypothesis about 'was'", because the keyword split treated every whitespace token as significant; it splits on word characters now, with auxiliary verbs as stop words. A third thing was **misdiagnosed at the time, and the correction belongs in the record**: this session's virtualenv held no `.venv/Scripts/gpro.exe`, so `scripts/m1_acceptance.py` and `scripts/m2_acceptance.py` printed “no gpro binary … run uv sync first” and exited **2** — a loud precondition failure, not a silent pass. The `gpro = "genealogy_pro.app.cli:main"` entry under `[project.scripts]` has been in `pyproject.toml` since the bootstrap commit `a5dc0ad`; `uv sync --extra retrieval` re-created the binary as a side effect, and my write-up blamed the manifest for a stale environment. What is genuinely fragile, and still open: all three acceptance runners hardcode the Windows-only path `ROOT/".venv/Scripts/gpro.exe"` (`m1:34`, `m2:27`, `m4:33`), which no Linux runner can satisfy — so the acceptance tier has never run in CI. Phase 2 of `tasks/plan-gate-trust-2026-11-19.md` fixes that.

**Gates.** `scripts/m4_acceptance.py` joins `scripts/gate.py --acceptance`: **17 of 17 items verified, 0 skipped** (`.scratch/m4accept.txt`), driven through the shipped binary and the real ASGI app over a corpus imported by `gpro gedcom import` and filed by `gpro capture evidence`. The Playwright tier gains a research path, which is what caught the submitter bug: `new FormData(form)` excludes submit buttons, so both buttons ran the planner and `Search the archive` was unreachable. Acceptance for M1 (41/41) and M2 (22/22) runs again on this machine now that the binary installs.

## M3 — free archive discovery and identity review (2026-11-18)

**Added.** Open Archives is registered as the first free public provider. `gpro archive providers|search|fetch` and `GET /api/archive/providers`, `POST /api/archive/{provider}/search`, `GET /api/archive/{provider}/record` expose its normalized records and reviewed access terms. The provider contract fixtures and ToS review are in `tests/fixtures/providers/openarchives/` and `docs/open-archives-provider.md`.

`gpro merge suggest|queue|accept|reject` and `/api/identity/merge-candidates` provide a deterministic source-backed candidate workflow. The server computes SPEC §5's normalized signal score, rejects scores below 70, persists candidates in migration `0009_identity_merge_candidate.sql`, and appends every create/decision to the provenance chain. The React identity-review view records a reason for confirmation or rejection. Confirmation records the human decision; it does not merge or delete Person rows. API and repository tests assert that two distinct people remain two rows.

**Targeted verification.** `tests/unit/identity`, `tests/unit/providers`, `tests/integration/test_identity_merge_api.py`, `test_discovery_api.py`, and `test_m3_cli.py` pass; `ruff check src tests scripts`, `ruff format --check src tests scripts`, `mypy src scripts`, and frontend lint/tests/build pass. The M3 full gate is recorded in `tasks/todo.md` after it completes.

## M2 — privacy-export and reports (2026-11-11)

**New.** `gpro privacy living|decide|derive|export|erase`, `gpro report person|argument`,
`GET /api/persons/{id}/report`, `GET /api/claims/{id}/argument`, `GET /api/export/gedcom`,
`GET /api/persons/{id}/dossier` (ADR-031, ADR-032, ADR-033). A report is HTML with print CSS: the
browser makes the PDF, so there is no renderer dependency to fight on Windows.

**Privacy.** Living-person redaction is a module, not a flag. Names, relationships and the `_UID`
identity key survive; events, dates, places, quoted text and married-name variants are dropped for
anyone flagged living, and the `HEAD` of the file says the rule was applied. A human verdict
(`privacy decide`) is final — the heuristic writes only where no verdict exists (SPEC §6 rule
1). Erasure is a tombstone with an audit trail, never a `DELETE`, and dependents retire before the
person so nothing live points at a retired row (SPEC §6 rule 4). `gpro ai draft` counts as an exit
too: a living subject's quotations are withheld from the package POSTed to the model server and from
the `--out` file it saves, while the source title and citation stay so the argument can still be
checked.

**Fixed.** Four things that were wrong before they were shipped, each now driven by a test:
`_database_name` read column 1 of `PRAGMA database_list` — the connection name, always `main` —
instead of column 2, the file path, so every exported `HEAD` named the wrong source. The redaction
report counted withheld fields a record never had, which made a report claim a removal that never
happened. A proof argument with no audit trail invented a reference year; it now says there is no
year to claim. `scripts/gate.py` could not run `npm` on Windows at all: `subprocess.run` with a list
does not apply `PATHEXT`, so the frontend gate raised `FileNotFoundError` rather than failing a
check.

**Gates.** `scripts/gate.py` grows `--browser` and `--acceptance`; `privacy/` and `reports/` join
the 95% branch tier. CI gains a Chromium job that walks capture → review → tree → report
against a real uvicorn and a real SQLite file, and the full backend run now passes
`--ignore=tests/e2e` so a machine without a browser binary fails on the code, not on the
missing Chromium. Closing gate (`.scratch/g203.txt`, 472.7s, GREEN): 2480 (unverified: pre-record log did not print this count) backend tests,
2694/2694 branches (100.00%) and 100.00% lines; frontend 18 files / 166 tests; 4 Playwright
paths; acceptance 41/41 (M1) and 22/22 (M2).

## M1 — first usable app (closed 2026-11-10)

**Added**

- **Provenance chain view.** `gpro chain <claim>` and `GET /api/claims/{id}/chain` return the verdict,
  the witnesses, the media, the filed contradictions, the component arithmetic, the audit trail and
  the missing legs. Not proven comes with the gate condition that failed, in words. No percentage.
- **Contradictions view.** `gpro conflicts` lists what still blocks a conclusion with both sides and
  their documents; `gpro conflicts scan` compares every live conclusion and files what conflicts.
  Severity is `major` (blocks proof) or `minor` (worth a look), never a number.
- **GEDCOM export.** `gpro gedcom export out.ged` builds a 5.5.1 file from the database — deterministic
  down to the bytes, since the writer reads no clock — and names every field the format cannot carry.
  Each record gets an `_UID` registered as an identity key, so re-importing your own export updates
  instead of minting duplicates.
- **Source coverage report.** `gpro coverage`, `GET /api/coverage` and the dashboard all answer the
  same question in the same sentence: who has a source the proof gate can treat as proof, who does
  not, and the cheapest next step for each gap. Counts, never a percentage.
- **Region packs bound to a database.** `gpro pack list|show|set|clear`; the chosen pack id is stored
  in `meta.active_pack` and read by the importer, the person page and scoring. Invalid packs are
  refused whole, with the offending field named. See [docs/packs.md](docs/packs.md).
- **Review queue on all three surfaces.** CLI, FastAPI and the React screen share `review/queue.py`.
  The browser renders what the server decided; it decides nothing.
- **AI bridge preflight.** `gpro ai preflight` probes the model server and reports plainly what is
  missing. Capture, tree, provenance, contradictions and GEDCOM all work with no model running.
- **The frontend proves its own first paint.** `dashboard.test.tsx` and `review-queue.test.tsx` assert
  that before the server answers, the screen shows no tree, no gap list, no percentage and no
  Accept/Reject button.
- **Decision records for what M1 decided.** ADR-023 (one seam turns rows into a stored score),
  ADR-024 (a pack is bound to a database, never inferred), ADR-025 (one connection per request,
  SQLite's thread guard lifted for that connection only).

**Fixed**

- **Import was quadratic in a source's extracts.** A 30,000-person corpus exported to 4.5 MB in 2.8 s
  and took 136.9 s to read back — over SPEC §13's 60 s. The dedup key now reads a source's live
  extracts once per import (`_ExtractIndex`); the same file re-imports in 15.9 s with the same
  tie-break and the same scoping, and no migration was needed.
- **A test that could not fail.** `test_packs_import_nothing_below_them` globbed a directory that did
  not exist, so it reported a pass while asserting nothing. The AI boundary test had the same bug.
  Both now name real modules and both pass.
- **`gpro serve` answered 500 on every concurrent request.** FastAPI resolves a sync route's
  dependency on one worker thread and runs the body on another; the request connection was bound to
  the first. `connect(..., same_thread=False)` for request connections, reproduced by
  `tests/integration/test_api_concurrency.py` against real uvicorn.
- **`gpro pack set` on a database that does not exist created one.** A typo in `--db` silently made an
  empty file and bound a pack to it. The command now refuses with the path in the message and leaves
  no file behind; `pack clear` refuses the same way.
- **A pack that failed validation was invisible.** `pack list` reported only valid packs, so an edited
  pack vanished from the registry with no explanation. It is now listed with its error, and
  `pack show` prints every declaration it could read.
- **The layer boundary had no enforcement.** SPEC §12 says `evidence/` may not import `ai/`,
  `providers/`, `app/`, `capture/` or `review/`, and nothing checked it. import-linter would be a new
  dependency (SPEC §12: ask first), so `tests/unit/test_layering.py` enforces it with the standard
  library's `ast` — the forbidden imports, and an acyclic internal import graph.

- **A directory inside a backup archive could read as an empty table.** `tar.extractfile` returns
  `None` for a member that is a directory, and the restore path hashed that nothing and reported zero
  rows. The guard existed twice, and the second copy could never fire because verification runs first;
  it is now one `_member_handle` both passes use, and the refusal is tested.

- **`configure` reached a raw SQLite error before its own check.** `PRAGMA foreign_keys` is ignored
  inside an open transaction, so configuring a connection mid-write died on `PRAGMA synchronous` with
  `Safety level may not be changed inside a transaction` instead of the typed `EngineError`. Foreign
  keys are now set and verified first.

- **A block comment in a migration was executed as a statement.** `sqlite3.complete_statement` calls
  `/* note */;` a finished statement; `_is_comment_only` only stripped `--`, so comment-only
  fragments reached `execute()`. Both comment styles are now stripped.

- **A place written with no enclosing part was checked against nothing.** `_accept_single` guarded the
  enclosing comparison with `len(parsed.labels) > 1`, which left the guard's empty case untested — and
  a bare parish name in a baptismal record is the common case.

- **Capture's transaction guards had no test.** Both `add_evidence` and `add_file` open their own
  `BEGIN IMMEDIATE` and refuse to run inside someone else's — behaviour the ledger had previously
  described as unreachable. Two tests drive the guard directly and prove nothing was written: no
  `provider` row, no `source` row, no conclusion, no media row.

**Measured**

| SPEC §13 target | Measured |
|---|---|
| Scoring recompute < 10 ms | p95 0.0103 ms over 100,000 claims |
| Deterministic read (tree/person ≤ 500 nodes) < 200 ms | p95 38.86 ms |
| FTS5 over 100k rows < 10 ms | inside budget |
| Graph to depth 8 < 400 ms | p95 288.48 ms on the first batch of twenty walks (34,338 edges). Contamination is visible, not averaged: the probe runs up to twelve batches and reports the noisiest, which reached 520 ms while other processes were running |
| Chain retrieval < 200 ms | p95 0.187 ms over 200 chains (max 0.268 ms) |
| 30,000-record import < 60 s | 30,002 records, with repair report |

**Gate at close (`.scratch/g146.txt` / `.scratch/cov146.json`, `.scratch/fe125.txt`):** 2106 backend
tests pass, zero failed; branch coverage meets every SPEC §11 tier measured with coverage.py's
`percent_branches_covered` (domain 99.59, normalization 97.68, evidence/policy 100.00,
evidence/scoring 100.00, gedcom 99.75, storage 95.75, capture 100.00, packs 99.39, app/routes 100.00,
ai 82.46; `providers/*` has no shipped code yet, so it reports `n/a`); overall branch coverage 97.39;
ruff check and format clean; mypy clean across 93 modules; frontend 143 tests in 15 files,
`tsc --noEmit` clean, build clean. SPEC §14 acceptance runs against the shipped binary: 26 items
pass, 1 (VLM transcription) reports itself blocked.

**Gate after the hardening round (`.scratch/g157.txt` / `.scratch/cov157.json`, `.scratch/fe154.txt`,
`.scratch/m1accept23.txt`):** 2176 (unverified: pre-record log did not print this count) backend tests pass, zero failed; **every SPEC §11 tier is at
100.00 branch coverage** (domain 492/492, normalization 604/604, evidence/policy 52/52,
evidence/scoring 40/40, gedcom 804/804, storage 796/796, capture 60/60, packs 328/328, app/routes 4/4,
ai 228/228; `providers/*` still `n/a` — no shipped code, no arcs to cover); overall 4748/4748 branch,
99% line; ruff and mypy clean; frontend unchanged at 143 tests in 15 files; acceptance still
26 pass / 1 blocked / 0 failed.

**Deliberately not done:** pack record-type tiers, name-variant rules and place vocabularies are validated
and reachable but not applied to a score — that is a policy change, and SPEC §12 requires your
sign-off first.

## Task 1.19 — a second model backend, and the page → queue corridor (2026-11-10)

**Added**

- **Strata as a backend.** `gpro ai preflight --backend strata` and `gpro ai transcribe page.jpg
  --backend strata`; `GPRO_AI_BACKEND` sets the default. One registry (`ai/backends.py`) holds both
  providers and returns the same `Preflight` shape, so nothing outside it branches on a vendor name
  ([ADR-026](docs/adrs/ADR-026-a-second-backend-behind-one-registry.md)).
- **Capability by demonstration.** Strata publishes no model catalog, so vision is settled by
  sending the model a 1×1 red PNG built from `struct` and `zlib` and reading what it says back.
  `/api/engine` supplies the configured context length; a 404 on `/v1/embeddings` is reported as
  "no embeddings", not as a failure. 12 Strata probe tests plus 9 registry dispatch tests.
- **`gpro ai transcribe`.** A page image is captured, transcribed segment by segment with its own
  confidence, extracted into fields, and queued as pending proposals — the whole SPEC §14
  acceptance-2 corridor, with segments and proposals committed in one transaction and no research
  row written before the model has answered twice. Confidence prints as a number and a band word,
  never a percentage.
- **Dense pages are read in passes.** A response cut at the token ceiling continues at the next
  segment number instead of re-reading the page from the top; a page that needs more than eight
  passes is refused with the reason, never stored half-transcribed.
- **Extraction distinguishes the page from the archive.** A value that appears only in the citation
  line — an access date, an archive's name — is refused: the quote must come from the transcript.

**Verified against a live model.** A 3.9 MB scan of a real baptism page and a 373 KB metric
extract, run end to end against the loaded Strata vision model: 29 transcription segments with
confidences from 30 to 95, 10 proposals queued, and 4 bare names refused at the door with the
reason printed.

## Task 1.20 — the AI tests replay recorded bytes, not invented ones (2026-11-10)

**Added**

- **`scripts/record_llm_fixtures.py <backend> <page-image>`.** Runs the real corridor against a real
  server and writes every exchange — method, URL, payload, response, and the refusals too — to
  `tests/fixtures/llm/<backend>.json`, beside the page it read. A fixture holding only successes would
  never exercise the corridor's handling of a failure
  ([ADR-027](docs/adrs/ADR-027-ai-tests-replay-recorded-bytes.md)).
- **`tests/fixtures/llm/strata.json`.** Captured 2026-11-10 from the loaded Strata `q2_0` reading a
  real 1905 metric extract of an 1812 baptism record: 32 segments, confidences 0.2 to 0.95, six calls,
  one of them a recorded 404. `tests/integration/test_ai_recorded_fixtures.py` (7 tests) replays those
  bytes through `preflight_for` → `transcribe_page` → `extract_record` → `proposals_from_extraction` →
  the real queue and asserts the observed values: the segments and confidences come back identical, a
  line the model repeated is stored once, every extracted quote is on the page, proposals arrive
  `pending` with zero claims and zero evidence rows behind them, and embeddings stay unclaimed because
  the recorded probe got a 404.
- **SPEC §14 acceptance 2 runs against the loaded model on the real page**, not a synthetic colour
  swatch, and reports the number of segments it read.

**Gate at close (2026-11-10, `.scratch/g169.txt` / `.scratch/cov169.json` + `.scratch/fe169.txt` +
`.scratch/m1accept33.txt`):** 2261 (unverified: pre-record log did not print this count) backend tests, zero failed; **every SPEC §11 tier at 100.00 branch
coverage** (domain 246/246, normalization 302/302, evidence/policy 26/26, evidence/scoring 20/20,
gedcom 402/402, storage 410/410, capture 30/30, packs 164/164, app/routes 2/2, ai 170/170;
`providers/*` still `n/a` — no shipped code, no arcs to cover); overall 2474/2474 branch, 99% line;
ruff and mypy clean across `src`, `tests` and `scripts`; frontend 143 tests in 15 files; acceptance
**34 of 34 items verified, 0 blocked on a model, 0 failed** — the two items that were blocked at the
M1 close are now green, one of them proven against a real vision model on a real page.

## Task 1.21 — a proof argument is drafted, then checked against the chain (2026-11-10)

**Added**

- **`gpro ai draft <claim-id>`.** SPEC §1 story 6's proof argument, built from the same
  deterministic chain `gpro chain` shows, printed to stdout or written to a file with `--out`.
  The header carries the gate's own verdict sentence, the model id, the prompt hash and the
  legs the token budget could not carry. No percentage appears ([ADR-028](docs/adrs/ADR-028-a-drafted-proof-argument-is-checked-against-the-chain.md)).
- **`ai/narrative.py` and `app/draft_package.py`.** Drafting and guarding live in `ai/`; turning
  a chain into a package lives in the shell. The layering test caught `narrative.py` importing
  `evidence/chain` and the boundary was moved rather than loosened
  ([ADR-029](docs/adrs/ADR-029-the-layer-boundary-is-an-ast-test.md)).
- **Two refusals, both whole-draft.** `guard_draft` rejects a draft citing an identifier or a
  year the package never supplied, and a draft asserting certainty ("proven", "conclusive",
  "settled fact", "beyond reasonable doubt") when the gate said `possible`. A chain with no
  extract is refused before a model is asked.
- **Ctrl-C during drafting.** `DraftSettings(cancel=...)` is checked before the request and
  again when the answer lands; the interrupted run prints nothing and creates no file. The
  same handler pattern now covers `gpro ai transcribe`.
- **The recorded fixture carries timing.** `scripts/record_llm_fixtures.py` stores the elapsed
  seconds of every call, so SPEC §13's "one 300 dpi page, p95 < 60 s" is a number CI can assert
  against captured bytes instead of a sentence in a table.

**Verified against a live model.** Against the loaded Strata `q2_0`, on the recorded 1905 metric
extract: two transcription passes, 26 segments, 57.4 s of model time for the page, and three
drafting exchanges — the honest draft accepted, the prompt pushing for certainty answered by a
model that hedged on its own, and the prompt naming a record the package never contained refused
word for word: `DraftRefused: the draft cites EVI-00000000-0000-7000-8000-0000000000aa, 1799,
which the evidence package does not contain (SPEC §6 rule 2)`.

**Gate at close (2026-11-10, `.scratch/g180.txt` / `.scratch/cov180.json`, `.scratch/fe175.txt`, `.scratch/m1accept45.txt`):** 2330 (unverified: pre-record log did not print this count) backend tests pass, 0 failed. SPEC §11 branch tiers all 100.00 (unverified: pre-record log did not print tier figures): `domain/* + normalization/*` 548/548, `gedcom/` 402/402, `storage/ + capture/ + packs/` 604/604, `evidence/policy.py + evidence/scoring.py` 46/46, `app/routes` 6/6, `ai/ + providers/` 186/186 — 2542/2542 branches overall (99.45% lines). Frontend: 16 files / 158 tests, lint, `tsc --noEmit` and build clean. Acceptance: 41 of 41 items verified, 0 blocked on a model, 0 failed. `ruff check src tests scripts` and `mypy src scripts` both clean.

## Task 1.23 — housekeeping: one gate command, every guard driven, the package declares itself typed (2026-11-10)

**Added**

- **`scripts/gate.py`.** `uv run python scripts/gate.py --slice ai` runs lint, types and one corridor
  in seconds; `--full --frontend` is what CI runs. Branch coverage is read from coverage.py's
  `percent_branches_covered`, never the blended `percent_covered`, because SPEC §11's floors are
  branch floors; a tier with no branches reports `n/a` rather than 100, since a module with no code
  has no arcs to cover.
- **SKIP and BLOCKED are different words.** The acceptance runner now reports `SKIP` for an item that
  needs a model server that is not running and does not fail on it, and `BLOCKED` for anything else
  that stopped an item that could have run. With Strata up: **41 of 41 verified, 0 skipped, 0
  blocked, 0 failed**. With `GPRO_STRATA_BASE_URL` pointed at a dead port: **40 verified, 1 skipped,
  0 blocked, 0 failed**, exit 0.
- **`src/genealogy_pro/py.typed`.** Mypy has been strict on `src` since Task 1.15, but the installed
  package never declared it, so an outside importer got no type checking.
- **`.github/workflows/gates.yml`.** Backend gate plus frontend lint/test/build on every push. The
  acceptance runner is deliberately not in CI: it drives a real browser and a real model.

**Fixed**

- **17 new tests drive the defensive branches coverage said no test reached** — `tests/integration/test_cli_failure_paths.py` for the "that file is not a database" family, the mid-transaction rollback that proves SPEC §12's atomicity, and the backup that refuses to overwrite an existing archive; `tests/unit/test_cli.py` drives `main`'s unrouted-command branch by removing a handler; `tests/integration/test_backup_restore.py` drives the BLOB-slips-past-the-column-check guard.
- **Four guards that could never fire were removed instead of left untested:** the unreachable UUID parse in `domain/ids.py`, `fits()` in `ai/narrative.py`, `lowest_confidence` in `ai/transcription.py`, and the `KeyError` catch in `storage/backup.py`'s `_member_handle`.
- **`ai/guard.py` now names the bad file at open time.** SQLite reads its header lazily, so connecting to a text file "succeeds" and the failure surfaced three calls later; the `SELECT 1` probe answers at the moment of opening.

**Gate at close (2026-11-10, `.scratch/g185.txt` / `.scratch/coverage.json`, `.scratch/fe176.txt`, `.scratch/m1accept47.txt` + `.scratch/m1accept48.txt`):** 2338 backend tests pass, 0 failed. SPEC §11 branch tiers all 100.00, and **uncovered lines went from 66 to 0** — 2542/2542 branches and 100.00% lines. Frontend unchanged: 16 files / 158 tests, lint, `tsc --noEmit` and build clean. Acceptance: 41 of 41 with a live model; 1 SKIP with none.

## Task 1.22 — the model server's state is visible in the browser, not just the terminal (2026-11-10)

**Added**

- **`GET /api/ai/status?backend=lmstudio|strata`.** SPEC §14 acceptance 7 asked for AI affordances
  *visibly disabled* rather than erroring; the CLI already did that and the screen had nothing to
  show. The route returns the same `Preflight` the CLI prints, as data: backend, address,
  availability, the reason, and the list of affordances that are off. A dead server is a 200 with a
  reason, never a 500; an unknown backend is a 422 that names the two real ones
  ([ADR-030](docs/adrs/ADR-030-the-model-servers-absence-is-a-report-not-an-exception.md)).
- **The probe is cached, and the test counts requests.** SPEC §6 §1 says the preflight is cached.
  A Strata probe is `/v1/models` + `/api/engine` + a vision probe per model; the second request to
  the route asks the stub server nothing, and `?refresh=true` re-asks. The assertion is on the
  request count, not on two responses that happen to look alike.
- **The dashboard shows it.** `components/ai-status.tsx` renders server line, model lines, the
  off list, the note and the guidance — all from `lib/ai-status.ts`, whose functions are tested
  without a browser. A model server that is down does not take the coverage report with it.

**Verified.** `tests/integration/test_ai_status_api.py` (8 tests) covers a dead server, a Strata
gateway whose context comes from `/api/engine` and whose vision comes only from the probe pixel, an
empty catalog, an unknown backend, the cache, the default backend, and the fact that the route
writes no rows into `claim`, `evidence`, `proposed_evidence`, `provenance_log` or
`transcript_segment`. The acceptance runner now drives the route too: **41 of 41 items verified, 0
blocked, 0 failed**. Frontend: 16 files / 158 tests, `tsc --noEmit` clean, build clean.

## M0 — foundation (closed 2026-10-25)

- **Added:** domain model with reified parent-child claims and role edges; UUIDv7 ids; date grammar
  with round-trip property tests; Galician/Spanish name variant rules; place normalisation; SQLite
  engine with numbered migrations, FTS5 search and a capped graph traversal port; provenance log with
  guarded repositories that refuse a `PROVEN` claim that cannot pass the §5 gate; contradiction
  rows; tree projection; lossless backup/restore (repeat backups byte-identical, restore verifies the
  whole archive before opening a database, so the only outcomes are "restored" and "untouched").
- **Ratified:** the coverage metric is coverage.py's `percent_branches_covered`, never the blended
  `percent_covered`; `domain/*` joins the top tier. Four M0 decisions became ADRs.
- **Gate at close:** 849 tests, zero skipped; 98% branch coverage overall, every module ≥ 95%;
  human review held 2026-10-25.
