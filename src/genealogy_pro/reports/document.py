"""A printable research report (Task 2.2, SPEC §1 story 6, AD-14).

A report here is a document a researcher hands to a relative or prints at a family reunion, so the
rules are the rules a printed document has:

* **Every assertion carries its source.** A section is built from the chain the tool already
  computed; the report adds no judgement of its own. The verdict wording is the gate's wording,
  copied from `evidence.chain`, so a report and a chain view cannot disagree about the same
  conclusion (ADR-019).
* **No percentage.** SPEC §4 forbids presenting confidence as a probability, and a printed page is
  where a number like "84%" becomes a fact in a family's memory. Confidence is a named band and a
  point total against a policy the report names.
* **Living people are redacted the same way an export is.** AD-13 is one rule in one place; a report
  that carried a living person's birth date because it is "just a printout" would be the leak this
  milestone exists to close.
* **Deterministic.** The same database and the same reference year produce the same bytes. A report
  whose content drifts with the calendar is not evidence.

PDF is not produced here. The HTML carries print CSS (page size, margins, no page breaks inside a
section), and any browser's Print command makes the PDF. Adding a PDF library would add a
dependency, a font problem and a second renderer that can disagree with the first.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from genealogy_pro.domain.enums import ConfidenceBand

#: CSS for a sheet of A4. Units are physical (mm) rather than percentages, so the page measures the
#: same in Chrome, Firefox and whatever a print driver does with it.
PRINT_CSS: Final[str] = """
:root { color: #1c1b1a; }
body {
  font-family: Georgia, "Times New Roman", serif;
  font-size: 11pt;
  line-height: 1.45;
  margin: 0;
}
.report { max-width: 170mm; margin: 0 auto; padding: 12mm 14mm; }
h1 { font-size: 20pt; margin: 0 0 4mm; }
h2 {
  font-size: 14pt;
  margin: 8mm 0 3mm;
  border-bottom: 1px solid #b6b3ad;
  padding-bottom: 2mm;
}
.meta { font-size: 9pt; color: #5c5a55; margin-bottom: 6mm; }
section { margin-bottom: 8mm; }
table { border-collapse: collapse; width: 100%; font-size: 10pt; }
th, td {
  text-align: left;
  padding: 2mm 3mm;
  border-bottom: 1px solid #d8d5cf;
  vertical-align: top;
}
th { font-weight: 700; }
ul { margin: 0; padding-left: 5mm; }
li { margin-bottom: 1.5mm; }
.verdict { font-weight: 700; }
.withheld { font-style: italic; color: #6b6a66; }
footer {
  font-size: 8.5pt;
  color: #6b6a66;
  margin-top: 10mm;
  border-top: 1px solid #b6b3ad;
  padding-top: 3mm;
}
@media print {
  body { margin: 0; }
  .report { max-width: none; margin: 0; padding: 10mm 12mm; }
  section, tr { page-break-inside: avoid; }
  h2 { page-break-after: avoid; }
}
"""

#: Every band the domain can produce, spelled the way a printed page spells it. Bound from
#: `ConfidenceBand` so a policy change in `domain/enums.py` cannot leave a stale word here.
BAND_WORDS: Final[dict[str, str]] = {
    band.value: band.value.replace("_", " ").capitalize() for band in ConfidenceBand
}


@dataclass(frozen=True, slots=True)
class ReportRow:
    """One line of a table: the assertion, its strength, and where it came from."""

    subject: str
    statement: str
    strength: str
    source: str
    #: True when the statement was withheld because the person is living (AD-13). The row still
    # prints, with the fact that something is missing named — a blank cell is a silence.
    withheld: bool = False


@dataclass(frozen=True, slots=True)
class ReportSection:
    """A heading plus either a table or a list, never both."""

    heading: str
    rows: tuple[ReportRow, ...] = ()
    notes: tuple[str, ...] = ()
    #: A line saying what this section does not contain, printed above the table rather than
    # buried in it. SPEC §4: absence is a value, never a lie by omission.
    caveat: str = ""


@dataclass(frozen=True, slots=True)
class ReportDocument:
    """The whole report: a title, who it is about, when it was made, and its sections."""

    title: str
    subject: str
    generated_from: str
    #: The year the living rule measured against, printed so a reader knows the page's shelf life.
    # None means nobody asked the rule a year: the report then prints only what the record stores.
    reference_year: int | None
    sections: tuple[ReportSection, ...]
    footer: str = ""

    def to_html(self) -> str:
        """Render as a standalone HTML page carrying the print CSS.

        Escaping is total: a surname containing `<` is a real thing in a real tree, and a report
        that renders it as markup is a report that changes what the record says.
        """
        body = [f"<h1>{esc(self.title)}</h1>"]
        body.append(
            f'<p class="meta">About {esc(self.subject)} · read from {esc(self.generated_from)} · '
            + (
                f"living status measured against {self.reference_year}"
                if self.reference_year is not None
                else "living status as the record stores it"
            )
            + "</p>"
        )
        for section in self.sections:
            body.append(f"<section><h2>{esc(section.heading)}</h2>")
            if section.caveat:
                body.append(f'<p class="withheld">{esc(section.caveat)}</p>')
            if section.rows:
                body.append(
                    "<table><thead><tr><th>What is asserted</th><th>Statement</th>"
                    "<th>Strength</th><th>Source</th></tr></thead><tbody>"
                )
                for row in section.rows:
                    statement = esc(row.statement)
                    if row.withheld:
                        statement = f'<span class="withheld">{statement}</span>'
                    body.append(
                        f"<tr><td>{esc(row.subject)}</td><td>{statement}</td>"
                        f"<td>{esc(row.strength)}</td><td>{esc(row.source)}</td></tr>"
                    )
                body.append("</tbody></table>")
            if section.notes:
                body.append("<ul>")
                body.extend(f"<li>{esc(note)}</li>" for note in section.notes)
                body.append("</ul>")
            body.append("</section>")
        if self.footer:
            body.append(f"<footer>{esc(self.footer)}</footer>")
        return (
            '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
            '<meta charset="utf-8">\n'
            f"<title>{esc(self.title)}</title>\n"
            f"<style>{PRINT_CSS}</style>\n"
            '</head>\n<body>\n<div class="report">\n'
            + "\n".join(body)
            + "\n</div>\n</body>\n</html>\n"
        )


def esc(value: str) -> str:
    """Escape for HTML text. amp first, or `&lt;` becomes `&amp;lt;`."""
    return (
        value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )
