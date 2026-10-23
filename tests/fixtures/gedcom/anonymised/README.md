# Anonymised GEDCOM fixtures (tracked)

Faked-content samples that **are** committed, so the test suite runs on a fresh clone with nothing to
download and no real family data involved.

Rules:

- Names, dates and places must be invented. Structure may be realistic — that is the point.
- One concern per file, named for it: `minimal.ged`, `unknown_vendor_tags.ged`, `broken_pointers.ged`,
  `dates_variants.ged`, `myheritage_shape.ged` (a faked-content file reproducing the *shape* of a real
  MyHeritage export once Task 1.5 has characterised one).
- Real exports never go here — they belong in `../myheritage_sample/`, which is gitignored.
