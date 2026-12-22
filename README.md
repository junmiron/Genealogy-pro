# Genealogy Pro v4

Local-first, evidence-driven genealogy research app. Every conclusion is derived from cited
sources and traceable through its full provenance chain — claim → evidence → source → provider →
citation → confidence calculation → contradictions → reasoning path.

**AI backends:** [LM Studio](https://lmstudio.ai) (default) and Strata, both through their
OpenAI-compatible local APIs. Optional at runtime — the app is fully functional without either.

## Status

**M1 complete** — Tasks 0.1–0.10 and 1.1–1.20 delivered
(CLI, domain model, dates, names, places, storage engine + migrations, provenance log + guarded
repositories, graph traversal port, FTS5 search, lossless backup/restore, GEDCOM 5.5.1 inspect and
import with a repair report and coverage-gap preview, evidence policy + scoring + validation +
contradictions + tree projection, manual capture, region packs bound to a database, the LM Studio
bridge, and the review queue end to end — CLI, FastAPI and the React screen — and the tree view,
person page and chronology, likewise over all three surfaces, and the provenance chain: click a
conclusion and the whole reasoning path appears, verdict, witnesses, files, arithmetic and gaps
included), the contradictions view: `gpro conflicts` lists what still blocks a conclusion, with both
sides and the documents behind each, and `gpro conflicts scan` finds the ones the corpus already
contains, the export: `gpro gedcom export` writes the database back out as a 5.5.1 file,
deterministically, naming every field the format cannot carry, and the coverage report: `gpro
coverage` answers who has a source the proof gate can treat as proof and what the cheapest next step
is for everyone else — in the CLI, at `/api/coverage` and on the dashboard. The M1 acceptance run
against the shipped binary passes 26 of 27 items; the 27th is the VLM transcription, which
reports itself as blocked rather than faked.
Progress ledger:
[tasks/todo.md](tasks/todo.md).

| Document | Purpose |
|---|---|
| [openspec/specs/](openspec/specs/) | Authoritative specification: one capability spec per module (behavior, invariants, scenarios) |
| [docs/ARCHITECTURE_AND_ROADMAP.md](docs/ARCHITECTURE_AND_ROADMAP.md) | Complete MyHeritage-level architecture review, phase design, implementation roadmap, and audit findings |
| [CHANGELOG.md](CHANGELOG.md) | What shipped at each milestone, with the gate numbers that proved it |
| [docs/deep-research-and-country-packs.md](docs/deep-research-and-country-packs.md) | Phase 2 Deep Research Agent, declarative country packs (AR, ES, IT, PL, US), custom sources, and local file intake |
| [docs/timeline-and-world-map.md](docs/timeline-and-world-map.md) | Biographical Life-Story Timeline and pure offline World Migration Map |
| [docs/local-ai-lmstudio-strata.md](docs/local-ai-lmstudio-strata.md) | First-class local AI integration for LM Studio and Strata (LLM & VLM) |
| [docs/adrs/](docs/adrs/) | Architecture decision records (ADR-001 through ADR-038) — why choices were made and what they cost |
| [docs/packs.md](docs/packs.md) | Region-pack contract: what a pack may declare, which declarations the engine actually reads, how to add one |
| [docs/ui.md](docs/ui.md) | The `gpro serve` workspace: routes, connection handling, and the rule that the browser never decides |
| [docs/privacy.md](docs/privacy.md) | Living-person redaction: what is withheld on every surface, how erasure works, and what is deliberately not redacted |
| [docs/DESIGN-REVIEW.md](docs/DESIGN-REVIEW.md) | Review of the v3 design and the reason each change was made |

## Design in three lines

- **Evidence-first, never lineage-first.** `Source → Evidence → Claim → Person`. Parent-child links are
  reified claims with role edges, so competing parentage hypotheses coexist instead of overwriting each other.
- **Deterministic adjudication.** Confidence scoring, claim validation and contradiction detection are
  pure functions — identical inputs always produce identical scores. The LLM transcribes, extracts and
  drafts; it can never set a conclusion's status or invent a citation.
- **Nothing is hidden.** Conflicting evidence persists side by side, merges are only ever *proposed* for
  human review, and a conclusion that cannot show its full chain is reported as not proven.

## Quick start

```bash
uv sync                                  # deps (Python pinned to 3.12 via uv)
uv run pytest -q                         # unit + integration tests
uv run gpro db init                      # create + migrate data/genealogy.db        — implemented
uv run gpro db backup --out backups/     # verified JSONL archive, one .tar.gz       — implemented
uv run gpro db restore --in BACKUP --db NEW.db   # empty target only                — implemented
uv run gpro gedcom inspect tree.ged      # repair report + gap preview, no database — implemented
uv run gpro gedcom import tree.ged       # write the tree (--dry-run to preview)     — implemented
uv run gpro gedcom export out.ged        # write the tree back out (--dry-run to see) — implemented
uv run gpro review queue                 # what a machine suggested, waiting for you  — implemented
uv run gpro review accept <id> --note "..." [--value ...] [--date ...]               — implemented
uv run gpro review reject <id> --note "..."                                          — implemented
uv run gpro archive providers              # free provider + ToS metadata               — implemented
uv run gpro archive search "Aurora Núñez"   # public archive discovery                   — implemented
uv run gpro archive fetch <provider> <ref>  # normalized record + citation               — implemented
uv run gpro merge suggest <a> <b> --provider openarchieven --reference <ref> \
  --signals '{"parents":1,"name":1,"birth_year":1,"birth_place":1,"spouse":1}' --note "..."  # score-backed queue suggestion — implemented
uv run gpro merge queue                    # human identity review queue                — implemented
uv run gpro tree <person>                # lineage around one person, band + witnesses — implemented
uv run gpro person <person>              # identity, tree, chronology in one read      — implemented
uv run gpro chain <claim>                  # one conclusion's full provenance chain        — implemented
uv run gpro conflicts                      # disagreements still blocking proof            — implemented
uv run gpro conflicts scan                 # compare every live conclusion and file what conflicts — implemented
uv run gpro coverage                       # who is sourced, who is not, and the next step    — implemented
uv run gpro pack list                      # packs on disk and the one this database uses      — implemented
uv run gpro pack set es-ES.galicia         # bind a region pack to this database               — implemented
uv run gpro privacy living                 # who is flagged living, and who decided that        — implemented
uv run gpro privacy decide <person> --yes  # record a human verdict, with --note as the reason   — implemented
uv run gpro privacy derive --year 2026     # write the inference where no decision exists       — implemented
uv run gpro privacy export <person>        # GDPR Art. 15 dossier: JSON or CSV, retired rows too — implemented
uv run gpro privacy erase <person>         # retire a person and everything about them (dry-run
uv run gpro privacy erase <person> --help  # first, always)                                    — implemented
uv run gpro report person <person>         # printable research report (HTML, print CSS)        — implemented
uv run gpro report argument <claim>        # the proof argument for one conclusion              — implemented
uv run gpro ai preflight                   # probe the model server; degrades visibly if off  — implemented
uv run gpro ai transcribe page.jpg         # transcribe a page and queue what it yields       — implemented
uv run gpro ai draft <claim>                  # proof argument for one conclusion, guarded        — implemented
uv run gpro serve                        # API on 127.0.0.1:8765 + built SPA          — implemented
```

`--db` defaults to `data/genealogy.db`. A backup is a `.tar.gz` holding `manifest.json` plus one JSONL
file per table, each with its own sha256; two backups of unchanged data are byte-identical. Restore
verifies the whole archive before it opens a database, then loads in one transaction behind a foreign-key
and audit-chain check — so the only outcomes are "restored" and "untouched".

GEDCOM import writes one transaction: provider, tree source, persons, event and family claims, evidence,
media objects and the place queue. Re-importing the same export is a no-op for every record carrying a
`_UID`; a record without one is duplicated with a `RECORD_WITHOUT_UID` warning rather than guessed at.
`--dry-run` runs the real import and rolls it back, so its counts are what would be written. Exit `0`
means no error findings; exit `4` means the file or database was unusable, or the import aborted or
skipped a record.

Not built yet, and reported as such: the GEDCOM 7.0 writer and additional archive adapters. The
M3 Open Archives adapter has a documented ToS check and recorded contract fixtures; unbuilt commands
exit `3` and name the task that will build them, so a stub can never look like working software. The AI
surfaces are built but opt-in: `gpro ai preflight` probes the model server — `--backend
lmstudio|strata`, or `GPRO_AI_BACKEND` — and says plainly what is unavailable, and capture, tree,
provenance, contradictions and GEDCOM all work with no model at all. `gpro ai transcribe page.jpg`
reads a photograph or scan, records per-segment transcription against the media object, and puts
what it extracted into the review queue as pending proposals; a capability the server did not
demonstrate is reported as absent, never assumed.
`gpro ai draft <claim-id>` writes the proof argument for one conclusion from the chain the
`chain` command already shows: the package is budgeted, the legs that fell out of the window are
named, and a draft that cites something the chain never supplied — or calls a conclusion proven
when the gate said otherwise — is refused before it is printed. `scripts/record_llm_fixtures.py strata page.jpg --db family.db --claim CLM-...`
captures that corridor's exchanges — transcription, extraction, and the drafting prompts and their
refusals — against a running server into `tests/fixtures/llm/`, and CI replays those bytes with no
model and no network (SPEC §11, ADR-027).
`GET /api/ai/status` is the same report for the browser: the dashboard panel names the backend it
asked, what the probe demonstrated and which affordances are off. A model server that is not
running is a state the screen shows, not an error (SPEC §14 acceptance 7, ADR-030).

**Writing a tree back out.** `gpro gedcom export out.ged` builds a 5.5.1 file from the database, not
from a file that was read in: live people, families, sources, media, and every non-rejected
conclusion, with each extract's QUAY and quoted text. It is deterministic — the same database gives
the same bytes, twice, on any day — because nothing in the writer reads a clock. Every record gets a
`_UID` and that key is registered as an identity key, so re-importing your own export updates the
records instead of minting new ones (SPEC §6 rule 6). A dry run (`--dry-run`) reports the counts and
writes nothing, and if the file cannot be written the identity keys are not registered either. What
GEDCOM cannot hold is named in the report rather than dropped in silence: the audit trail, scores and
bands, filed contradictions, hypotheses, place resolution, media ownership, name variants that are
not a married surname, lineage claims with more than two parents, and living-person flags (SPEC §12).

**Who is living, and what that costs an export.** `gpro privacy living` reports the verdict with its
author: a person's stored decision, or the heuristic's inference, never a bare boolean. `gpro privacy
derive --year 2026` writes an inference into the rows where no decision exists (dry run by default).
`gpro gedcom export` then redacts on what the rows say (ADR-031): dates, events, places and quoted
text for flagged living people are withheld, the `HEAD` says so, and the report counts the files
instead of dumping a line per person. `--include-living` writes the full record and names the rule it
bent. `gpro privacy export <person>` is the GDPR Art. 15 answer — every row about the subject, live
and retired, across eleven tables, as JSON or CSV with the audit trail attached. `gpro privacy erase
<person>` is Art. 17: it retires the person and every live conclusion, name variant, contradiction,
media link and queued proposal about them in one transaction, so a dependent row is never live while
its subject is not (SPEC §6 rule 4, ADR-032). A tombstone leaves the rows in place and the
relationships intact; there is no un-erase, and `--dry-run` is not a courtesy — it is how you check
the scope before committing it.

**Reports you can hand to someone.** `gpro report person <person>` and `gpro report argument <claim>`
write HTML with print CSS: no background images, no dark text on a dark background, a page footer
that carries the corpus, the reference year and the rule that confidence is never a percentage. The
PDF is the browser's job (ADR-033), which is why no PDF library enters the build. Living people are
redacted in the chronology exactly as they are in a GEDCOM. The proof argument is assembled from the
chain `gpro chain` already computed — it does not re-score anything (ADR-019) — and refuses to write
a file for a retired claim. The same pages are served at `GET /api/persons/{id}/report` and
`GET /api/claims/{id}/argument`, and the chain panel and the person page link to them. The rules
in full, surface by surface, are in [docs/privacy.md](docs/privacy.md).

The review queue is the one place a machine may write. `gpro review queue` lists what is pending;
`gpro review accept` and `gpro review reject` record a human decision and nothing else — an accepted
suggestion becomes evidence plus a `HYPOTHESIS` claim, which the proof gate still has to pass.
`gpro serve` runs the same doors over HTTP — review, tree, person, chain and conflicts — and serves
the built SPA from `web/dist` (build it with `cd web && npm run build`). The browser renders what the
server decided: no line is drawn, filtered or band-labelled in the client. `gpro tree`, `gpro person`,
`gpro chain` and `gpro conflicts` read the same `load_tree`/`load_person_page`/`load_chain`/
`load_conflicts` the API calls, so the CLI works with no UI at all (SPEC §1). A chain never prints a
percentage: the arithmetic is shown as points against a component's own budget, and a leg that is
missing — no repository named, no scan attached, no calculation stored — is named as a gap beside the
verdict rather than folded into it. A conflict never prints a severity number either: `major` means
"this blocks proof", `minor` means "worth a look", and the cost is the gate's, spelled in words.

## Windows desktop release

**Install.** Download `GenealogyPro-Setup-<version>-x64.exe` (CI job `windows-installer` uploads the installer and its `.sha256`), or build it locally (below). Run the installer as administrator: it installs per-machine into `C:\Program Files\Genealogy Pro`, creates Start Menu shortcuts (`Genealogy Pro` and `Genealogy Pro (Command Line)`), offers an optional Desktop shortcut and registers an uninstall entry. The installer checks for the WebView2 Evergreen runtime and runs the bundled bootstrapper if it is missing. The app never writes user data under `Program Files`. For a non-elevated smoke install, pass `/CURRENTUSER /DIR="<writable path>"` to the installer; normal installs remain per-machine under `Program Files`.

**First-run wizard.** The window opens on `Set up AI` / `Configurar la IA` with the data-location notice and library path visible before any choice:

- **Local AI** / **IA local**: shows detected hardware, the recommended Qwen/Gemma vision model with its download size, context and licence. The `Download and use` button stays disabled until you tick the licence confirmation. Progress is shown while downloading, the active download can be cancelled, and a failed start reports its reason and guidance while the workspace stays usable.
- **Cloud AI** / **IA en la nube**: base URL (HTTPS required except loopback), model and a masked API key. `Save and test` reports reachability without echoing the key; the key is stored DPAPI-protected in `%LOCALAPPDATA%\GenealogyPro\secrets.bin` and is never redisplayed.
- **Skip for now** / **Omitir por ahora**: persists the choice and opens the workspace. The wizard can be reopened from the header `AI settings` / `Ajustes de IA` button.

The desktop app stores settings, logs, models and the managed llama.cpp runtime under `%LOCALAPPDATA%\GenealogyPro\` and the library under `%USERPROFILE%\Documents\Genealogy Pro\` (details in [src/genealogy_pro/app/README.md](src/genealogy_pro/app/README.md) and [src/genealogy_pro/ai/README.md](src/genealogy_pro/ai/README.md)). Development and CLI defaults are unchanged: `uv run gpro serve` still serves on `127.0.0.1:8765`, and `gpro desktop [--web-dir PATH]` opens the same app in a native WebView2 window on an OS-assigned loopback port.

**Upgrade and uninstall.** Running a newer installer over an existing installation replaces the program files and preserves `%LOCALAPPDATA%\GenealogyPro\` and the library. Uninstalling removes the installed program files and shortcuts and leaves user data (settings, library, models, runtime, logs) in place.

**Build locally.** Prerequisites: `uv`, Node 20/npm and Inno Setup 6 (`ISCC.exe` on `PATH`, in the standard install location, or via `ISCC_PATH`). Run:

```powershell
pwsh -File scripts/installer/build.ps1
```

The script runs `npm ci` + `npm run build` in `web/`, PyInstaller (`scripts/installer/genealogy-pro.spec`: `gpro.exe` console CLI + `GenealogyPro.exe` windowed shell with bundled `web/dist`) and Inno Setup (`scripts/installer/genealogy-pro.iss`), then writes `GenealogyPro-Setup-<version>-x64.exe` and its `.sha256` to `.scratch/tmp/installer/` by default. Optional parameters: `-Version`, `-OutputDir`, `-WebView2Bootstrapper`, `-SkipFrontend`. Set `WINDOWS_CERT_PFX` (and `WINDOWS_CERT_PASSWORD` when the PFX needs one) to sign the bundled executables and installer through `signtool`; without a certificate Windows may show a SmartScreen or allow prompt. The `windows-installer` CI job runs this after the backend and frontend gates and uploads the installer + checksum as artifacts.

## Linux AppImage release

**Install and run.** Download `GenealogyPro-<version>-x86_64.AppImage` and its `.sha256` from the GitHub Release (the `release` CI job attaches them), make it executable and run it: `chmod +x GenealogyPro-<version>-x86_64.AppImage && ./GenealogyPro-<version>-x86_64.AppImage`. The AppImage is self-contained (no Python, Node or uv on the target machine), starts the workspace on a loopback port and opens it in your default browser; `./GenealogyPro-<version>-x86_64.AppImage gpro --help` runs the bundled CLI (`gpro ...` is forwarded to the CLI, everything else opens the app). A second launch reopens the existing workspace instead of starting another server. Stop it with `Ctrl-C` or `SIGTERM` (or by closing the launching terminal); the server and any managed `llama-server` child then stop.

**Linux data locations.** App-owned data lives under `~/.local/share/GenealogyPro/` (`settings.json`, `secrets.bin`, `logs/`, `models/`, `runtime/`, `cache/`; `GPRO_DESKTOP_HOME` overrides it) and the library defaults to `~/Documents/Genealogy Pro/` (`GPRO_LIBRARY_DIR` overrides it). Nothing is written under the AppImage mount. On Linux the cloud API key is stored in `secrets.bin` with mode `0600` (readable only by your user, not encrypted — filesystem permissions only); on Windows it remains DPAPI-encrypted.

**Build locally (Linux).** Prerequisites: Python 3.12, `uv`, Node 20/npm, bash and curl. Run:

```bash
bash scripts/installer/build-appimage.sh
```

The script builds the SPA, runs PyInstaller (`scripts/installer/genealogy-pro-linux.spec`: `gpro` CLI + `GenealogyPro` entry point with bundled `web/dist`), assembles the AppDir (`scripts/installer/genealogy-pro.desktop`, `scripts/installer/genealogy-pro.png`) and runs pinned appimagetool 1.9.1 (SHA-256 checked, cached under `.scratch/cache/appimage/`), then writes `GenealogyPro-<version>-x86_64.AppImage` and its `.sha256` to `.scratch/tmp/installer/` by default. Optional positional arguments are `[version] [output-dir]`. The `linux-appimage` CI job runs this after the backend and frontend gates, smoke-runs the bundled `gpro` CLI, and uploads the AppImage + checksum.

**Publishing a release.** Push a tag `v<version>` that matches `pyproject.toml` (`v0.1.0` for the current version). The `gates` workflow first runs the backend, frontend, acceptance and browser gates plus the `windows-installer` and `linux-appimage` builds; the tag-gated `release` job then verifies the tag/version match and publishes a GitHub Release with `GenealogyPro-Setup-<version>-x64.exe`, `GenealogyPro-<version>-x86_64.AppImage` and their `.sha256` files plus a combined `SHA256SUMS`. A mismatched tag fails the release job and publishes nothing.

## Modern Web Workspace (MyHeritage Local-First Experience)

Run the local web server to launch the full graphical studio:

```bash
# Start FastAPI backend (port 8765) with static build SPA
uv run gpro serve

# Or for frontend development with Vite HMR:
npm --prefix web run dev
```

The graphical workspace includes:
1. **Multi-Tree Workspace Manager:** Seamlessly create, manage, and toggle between isolated family trees (`data/trees/*.db`) directly from the top bar with country pack bindings (`AR`, `ES`, `IT`, `PL`, `US`).
2. **Interactive Visual Canvas (`🌳 Árbol Genealógico`):** Fluid canvas with drag/pan/zoom, generational level markers, individual node inspection drawer, and inline person creation with automated baseline evidence synthesis.
3. **Biographical Life-Story Timeline (`📅 Línea de Tiempo`):** Complete chronological narrative of each ancestor with age progression, milestone cards, proof badges, and deep GPS provenance inspection drawers.
4. **World Migration Map (`🗺️ Mapa Mundial`):** Pure-offline historical vector map with transatlantic animated flow arcs, timeline era scrubbing, ancestor lineage tracing, and local gazetteer inspection.
5. **Deep Research Agent (`🧭 Agente Deep Research`):** Automated gap analysis, cross-referencing multi-country open register packs and custom web sources, generating archival research leads and LLM strategies.
6. **Local Document Intake & VLM (`📥 Ingesta Documental VLM`):** Ingest historical certificates, handwritten letters, notes, and photos with local VLM transcription feeding the Review Queue.
7. **Custom Web Sources (`🌐 Fuentes & Archivos Web`):** Add, manage, and query custom archival databases and registries.
8. **Consistency & Coherence Engine (`🛡️ Coherencia & Alertas`):** Instant validation of biological age paradoxes, date inversions, and competing parentage claims.
9. **Local AI Engine Control Center (`🤖 Servidor IA`):** Live model inspection and hot-switching between LM Studio (`localhost:1234`) and Strata (`127.0.0.1:47831`) with 100% offline fallback.

---

## The gates

```bash
uv run python scripts/gate.py --slice ai          # one corridor, seconds
uv run python scripts/gate.py --full --frontend   # everything CI runs
uv run python scripts/gate.py --full --frontend --browser --acceptance   # the closing gate
uv run python scripts/m1_acceptance.py            # SPEC §14, against a real DB
```

`scripts/gate.py` runs lint, types, tests and the SPEC §11 branch tiers in one command and prints
GREEN or RED with the failing gate named. `--full` collects branch coverage into
`.scratch/coverage.json` and skips `tests/e2e`, which needs a Chromium binary; `--browser` builds
the SPA and runs those paths. A slice collects no coverage, because iterating against 2478 tests
is not a feedback loop. The acceptance runner distinguishes three verdicts: `PASS`/`FAIL` are real
results, `SKIP` means an item needs a model server that is not running, and `BLOCKED` means
something stopped an item that should have run. Skips do not fail the run; blocks and failures exit
non-zero.

## Focus

First research target: **Galicia → Argentina**. Geography is declarative — extending to the rest of
Spain, Poland, Italy or France means adding a region pack under `packs/`, not changing code.
