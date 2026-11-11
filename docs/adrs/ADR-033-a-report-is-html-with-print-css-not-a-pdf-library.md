# ADR-033 — A report is HTML with print CSS; the PDF is the browser's job

Status: accepted (Task 2.3, SPEC §14 M2 "printable to HTML/PDF"). Ratified 2026-11-10.

Code: `src/genealogy_pro/reports/document.py`, `src/genealogy_pro/reports/argument.py`,
`src/genealogy_pro/app/report_view.py`, `src/genealogy_pro/app/report_commands.py`,
`src/genealogy_pro/app/routes/report.py`, `web/src/lib/report-links.ts`,
`tests/unit/reports/test_document.py`, `tests/integration/test_report_cli.py`,
`tests/integration/test_report_api.py`, `tests/e2e/test_browser_paths.py`.

## Context

SPEC §14's M2 line requires "a research report and a proof argument … printable to HTML/PDF". A PDF
needs a renderer. The candidates:

1. **WeasyPrint** — HTML to PDF in Python. Pulls in Cairo, Pango and fontconfig; on Windows it is the
   dependency that breaks first, and CI would need the same system libraries.
2. **ReportLab** — Python PDF, no HTML. A second description of every report, so the screen and the
   printed page drift, and the escaping/percent rules have to be written twice.
3. **Markdown → pandoc → PDF.** Ships a non-Python binary; the project's deterministic core is
   standard library only (ADR-001).
4. **HTML with a print stylesheet.** The browser already has a PDF writer; every OS the tool runs on
   has one; Ctrl+P is how people print things.

## Decision

**Option 4.** `reports/document.py` renders semantic HTML with an embedded `@media print` block:
page breaks between sections, no background that wastes toner, footers that survive a printed page.
The PDF is whatever the browser produces.

The renderer is pure — no database, no clock, no model. `report_view.py` is the only place that reads
rows, and it hands the renderer dataclasses. A report therefore has the same determinism property a
GEDCOM export has: the same rows give the same bytes.

`reports/` joins the layering allow-list because it imports `evidence.chain` for the verdict and the
legs (ADR-029). It computes no score of its own. A report that scored independently would be a
second reasoning core, and SPEC §5 has exactly one gate.

## Consequences

- No new dependency, so nothing to install and nothing to break in CI. The acceptance script checks
  `@media print` is in the emitted HTML, so "printable" is a tested property, not an aspiration.
- A PDF produced by a browser is not byte-reproducible. That is fine: SPEC §12's reproducibility
  requirement is about exports of the research record, not about a printout of it. The report's
  *content* is reproducible; the paper is not the artifact of record.
- The percentage rule lives in one renderer and is asserted three times: the pure document test, the
  CLI output, and the API page. A report that quietly printed `88%` would fail all three.
- Frontend links point at the server-rendered page (`/api/persons/{id}/report`), so the browser never
  renders a report from a client-side copy of the data. One computation, one rendering.
