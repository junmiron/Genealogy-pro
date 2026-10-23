# MyHeritage sample GEDCOM — drop your export here

This folder exists so Task 1.5 (the GEDCOM tokenizer) can be built against **your real export** instead
of guesses about how MyHeritage writes files.

## What to do

Export your family tree from MyHeritage as a GEDCOM file and put it in this folder, e.g.:

```
tests/fixtures/gedcom/myheritage_sample/tree_from_myheritage.ged
```

In MyHeritage the export lives under the family-tree management area (the exact label moves between
versions — look for **Export GEDCOM / Download family tree file**). Encoding: whatever it produces is
fine; detecting and preserving that is part of what Task 1.5 has to get right.

## Privacy — read this first

- Everything in this folder except this README is **gitignored**: `.ged`, `.zip`, media, nothing gets
  committed. Verified with `git status --ignored`.
- Your export almost certainly contains **living relatives**. It stays on this machine; the app never
  uploads anything, and neither will I — analysis happens locally and only structural findings end up in
  code and tests.
- If you would rather not have the file readable at all, two alternatives:
  1. Anonymise first (replace names/dates with fakes but keep the record structure and vendor tags) —
     structure is what I need, content is not.
  2. Paste a structural summary instead of the file. This prints tag counts only, never values:

     ```bash
     cd /d/Code/Genealogy-pro
     uv run python -c "import collections,pathlib,sys,re; p=pathlib.Path(r'C:\path\to\tree.ged'); c=collections.Counter(re.match(r'\s*(\d+|@#D?\w*@?)\s', l).group(1) for l in p.read_text(encoding='utf-8', errors='replace') if l.strip()); print('\n'.join(f'{k}: {v}' for k,v in sorted(c.items())))"
     ```

## What I will learn from it (and why it matters)

| Question | Why it decides the design |
|---|---|
| Which underscore-prefixed vendor tags appear (`_UID`, `_PRIM`, `_MYPID`, …)? | Unknown tags must be preserved **verbatim** so a round-trip back to MyHeritage does not silently damage your tree. |
| Are media files referenced, embedded, or absent? | Decides whether the media library needs import from day one, and whether `OBJE` links can be trusted. |
| How are sources written — inline `SOUR <text>` vs `SOUR @S1234@` records with `PAGE`/`QUAY`/`DATA`? | Drives how citations map onto our `Source → Evidence` chain, and whether QUAY can be read rather than inferred. |
| Date formats present (`ABT`, `BET x AND y`, `INT`, text-only like "about 1884", Spanish phrasing) | Feeds Task 0.3's grammar; a real corpus beats an invented one. |
| `CHAN` records, duplicate ids, broken `@REFN@` pointers, encoding/line endings | The repair engine's job list — and the count of each is your damage report before any import. |
| Rough counts: persons / families / sources / notes / media | Sizes the importer's performance target (SPEC §13: 10 MB in under 60 s). |

Nothing is imported until `gpro gedcom inspect` exists and you have seen its repair report; Task 1.5
ships with a `--dry-run` path precisely so an unexpected file cannot corrupt the database.
