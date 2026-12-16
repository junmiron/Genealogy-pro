# Design

## Context

See `proposal.md`. `open_registers` entries are today unvalidated dictionaries: `packs/loader.py` passes them through and `providers/country_packs.py` reads the YAML again and skips anything malformed. `providers/base.py` already has `TermsOfServiceCheck` for coded providers. The pack sources have no equivalent. `packs/es-ES/galicia` declares no sources.

## Goals / Non-Goals

**Goals:** one recorded, dated set of facts per source; one function that turns facts into a method; a repeatable procedure an agent can follow for any country.

**Non-Goals:** running searches (see `add-research-runs` and `add-assisted-search`), passing captchas, and adding sources nobody approved.

## Decisions

### Packs hold facts, code holds the rule

```yaml
open_registers:
  - id: example
    # existing fields unchanged
    access:
      checked_on: "2026-12-20"
      link: ok                  # ok | broken | unreachable | unchecked
      prefill: ignored          # works | ignored | broken | untested
      barrier: image_captcha    # none | image_captcha | widget_captcha | login | blocked | unknown
      interface: form           # api | dataset | form | unknown
      renders: script           # server | script | unknown
      robots: allows            # allows | disallows | unreadable
      terms: silent             # allows | silent | forbids | unread
      terms_url: "https://example.org/terms"
      notes: "What the terms and the page showed, in our own words."
      permission:               # optional: the site's written permission
        granted_on: "2027-01-10"
        note: "Email from the site's contact address."
      owner_decision:           # optional: the user's own call when terms are silent
        decided_on: "2027-01-10"
        note: "One search per click is acceptable to me."
```

Alternative considered: a `mode:` field written by the agent. Rejected because a single edited word would turn a forbidden site into an automated one.

### Derivation, first match wins

1. No profile, check older than 180 days, `link` not `ok`, `barrier` in `login | blocked | unknown`, `interface: unknown`, a `form` or `dataset` with `renders: unknown`, or `terms: unread` → `manual`.
2. `terms: forbids` without `permission` → `manual`.
3. `robots` is `disallows` or `unreadable` without `permission` → `manual`.
4. `terms: silent` without `permission` or `owner_decision` → `manual`.
5. `barrier` is a captcha → `assisted`.
6. `interface: api` → `api`.
7. `interface: form` or `dataset` with `renders: server` → `http`; otherwise → `browser`.

`unattended` is true only for `api`, `http` and `browser` reached with `terms: allows` or `permission`.

A content licence (for example CC BY) covers reuse of what a page shows. It is recorded in `notes` and does not by itself make `terms: allows`.

### The script observes, the agent judges

`scripts/audit_sources.py <pack-id>` reads the pack, fetches `robots.txt`, opens each link with Playwright, and writes what it saw (status, redirects, forms, captcha or login markers) under `.scratch/reports/source-audit/`. It skips the links of a source already marked `terms: forbids`, which is why the agent reads terms first. It never writes a pack and never decides what terms mean. The agent reads the terms, asks the user where needed, and edits the pack. Playwright's browser binaries go in the tools directory (AGENTS.md section 4).

Alternative considered: letting a model browse freely and fill the profile. Rejected: page text could steer it, and results would differ between runs.

### First observations, 2026-12-14

Made with a cloud fetch tool, not a browser. They are leads to verify, not profile values. "Failed" means the tool retrieved nothing, which can be a broken link or a site refusing the tool.

| Source | Observed | To verify |
|---|---|---|
| ar `cemla` | The template points to `cemla.com/buscador/`, which only links to `https://search.cemla.com/`. That search shows an image captcha; fields are Apellido (required), Nombre, Desde, Hasta. It returns at most 100 rows (site FAQ). The terms page is placeholder text. | Barrier and results page in a browser; robots |
| ar `agn_argentina` | Base page loads. The template `/interior/archivo-general/busqueda?q=` failed. The immigrant search is at `https://www.argentina.gob.ar/interior/archivo-general-de-la-nacion/consulta-de-antecedentes-migratorios` (arrivals 1882-1937; all four fields optional; no captcha mentioned). Portal terms license content CC BY 4.0 unless stated otherwise and do not mention automation. | Captcha, embedded frame's host and its terms, robots |
| ar `hemeroteca_bnmm` | Base page failed. Catalogue template: robots.txt unreadable. | Both |
| ar `familysearch_argentina` | Terms forbid scraping and bulk download software without written permission. | `forbids`; the user tries the link |
| es `pares`, `pares_migraciones` | Home pages and templates all failed from the tool; `pares.mcu.es` redirects to `pares.cultura.gob.es`. | Everything, from the user's machine |
| es `bne_hemeroteca` | Home page and template both failed from the tool. | Everything |
| es `familysearch_spain` | Same terms as Argentina. | `forbids`; the user tries the link |

### Audit order

`ar`, `es`, `es-ES.galicia` (which needs sources proposed first), then `it`, `pl`, `us`, then new countries the user chooses. A pack joins the audited list once every source in it has a profile.

### The skill

Task 2.2 creates `.agents/skills/audit-source-links/SKILL.md` with this content:

```markdown
---
name: audit-source-links
description: Check every source link in a country pack and record how each may be searched. Use when auditing a pack, adding a source or adding a country.
---

# Audit a country pack's sources

1. Ask the user before any live request. One approval covers one pack.
2. For each source, find and read its terms or legal notice and its robots.txt.
   Record the address and summarize in your own words.
3. If the terms forbid automated access, stop there. Set `terms: forbids` and ask
   the user to open the link and say whether it pre-fills.
4. Look for a documented API, OAI-PMH endpoint or downloadable dataset first.
5. Run `python scripts/audit_sources.py <pack-id>`. One page at a time, a few
   seconds apart, at most ten requests per site.
6. Stop at the first captcha, login, 403, 429 or challenge page. Record it.
   Never try to pass it, never change the user agent to look human.
7. Test pre-filling with the script's fixed test name only.
8. Fix broken addresses from the site's own navigation. Do not invent URL
   parameters: a template is valid only if you saw the site accept it.
9. Write the `access` block. When unsure, write `unknown`, `unread` or
   `unchecked`. These are correct answers and lead to `manual`.
10. Never write `permission` or `owner_decision` yourself. Only the user gives them.
11. Report a table (source, method, reason, link fixed, open question), then ask
    before adding new sources or drafting a permission request.

## Adding a country
Create `packs/<id>/pack.yaml`. Prefer official archives. Propose the source list
and wait for the user's approval, then run steps 1 to 11. Add the pack to the
audited list only when every source has a profile.
```

## Risks / Trade-offs

- [Terms are read by an agent and may be misread] → the profile cites the address, the user reviews the diff, and doubt resolves to `manual`.
- [The strict rule leaves most sources manual at first] → that is visible with its reason, and permission or an owner decision changes it per source.
- [Sites change] → profiles expire after 180 days.

## Open Questions

- Whether to ask CEMLA and the Archivo General de la Nación for written permission. It changes their profiles, not this design.
