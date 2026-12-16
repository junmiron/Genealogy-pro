# Proposal

## Why

Research leads are built from URL templates that nothing has ever checked. A first look on 2026-12-14 found that the CEMLA template points to a page that only links to the real search, that the real search asks for a captcha, that the pack lacks the national archive's immigrant search, and that several other links fail when fetched by a tool. Nothing can be automated safely until each source's access facts are recorded.

## What Changes

- A source in a country pack can declare an `access` profile: what was observed about its link, barriers, pages and terms, and when.
- The app derives how a source may be searched (`api`, `http`, `browser`, `assisted`, `manual`) and whether that may happen unattended. A pack never declares the method.
- A source with no profile, an old profile or unread terms is `manual`.
- A project skill tells an agent how to audit a pack's sources, with a script that collects the observable facts.
- The Argentina pack is audited first, then Spain. Other countries follow one pack at a time, including packs that do not exist yet.

## Capabilities

### New Capabilities
- None.

### Modified Capabilities
- `region-packs`: a source may carry a validated access profile, and an audited pack must be complete.
- `archive-connectors`: the access method is derived from the profile, unattended access needs permission, and the audit itself is bounded.

## Impact

- Code: `packs/loader.py` (validate `open_registers[].access`), new `providers/access.py`, `providers/country_packs.py`, `app/routes/research_agent.py`, `web/src/components/deep-research-panel.tsx`.
- Data: `packs/ar/pack.yaml`, `packs/es/pack.yaml`.
- New: `scripts/audit_sources.py`, `.agents/skills/audit-source-links/SKILL.md`.
- Dependencies: none added. The script uses the Playwright already in the dev group.
- Live calls: the audit reaches real sites, so the agent asks the user before each pack's run.
