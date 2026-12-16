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
