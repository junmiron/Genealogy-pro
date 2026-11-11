"""The report renderer, tested without a database (Task 2.2, SPEC §4, §12).

These are the properties a printed page has to keep whatever the data behind it is: nothing in a
name can become markup, every section says what it does not contain, the page carries print CSS, and
the bytes do not move when the same document is rendered twice. A renderer tested only through the
CLI is tested through a database, and a database cannot tell you that a surname with an ampersand
escaped wrongly.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Final

import pytest

from genealogy_pro.domain.enums import ConfidenceBand
from genealogy_pro.reports.document import (
    BAND_WORDS,
    PRINT_CSS,
    ReportDocument,
    ReportRow,
    ReportSection,
    esc,
)

#: A name a real tree contains. `&` and `<` are not edge cases here; they are what happens when a
#: record carries a place name or a scanned ligature.
TRICKY: Final[str] = "Muñoz & <script>Outeiro</script>"


@pytest.fixture
def seeded_document() -> Iterator[ReportDocument]:
    """One document with a hostile name, a note list and a footer, reused by every test below."""
    yield ReportDocument(
        title="Proof argument: birth of Aurora",
        subject=TRICKY,
        generated_from="CLM-1",
        reference_year=2026,
        sections=(
            ReportSection(
                heading="The claim",
                rows=(
                    ReportRow(
                        subject=TRICKY,
                        statement="born 1884",
                        strength="proven",
                        source="CLM-1",
                    ),
                ),
            ),
            ReportSection(
                heading="What is missing", notes=("no death record", "& no burial entry")
            ),
        ),
        footer="Confidence is a point total, never a probability.",
    )
    return ReportDocument(
        title="Proof argument: birth of Aurora",
        subject=TRICKY,
        generated_from="CLM-1",
        reference_year=2026,
        sections=(
            ReportSection(
                heading="The claim",
                rows=(
                    ReportRow(
                        subject=TRICKY, statement="born 1884", strength="proven", source="CLM-1"
                    ),
                ),
            ),
            ReportSection(
                heading="What is missing", notes=("no death record", "& no burial entry")
            ),
        ),
        footer="Confidence is a point total, never a probability.",
    )


def test_markup_in_a_name_cannot_become_markup(seeded_document: ReportDocument) -> None:
    page = seeded_document.to_html()

    assert "<script>Outeiro</script>" not in page, "a record's text must never execute"
    assert "&lt;script&gt;Outeiro&lt;/script&gt;" in page
    assert "&amp;" in page, "an ampersand survives as an ampersand, not as the start of an entity"
    assert "Muñoz" in page, "a non-ASCII name is printed as written, not mangled"


def test_escaping_orders_amp_before_the_angle_brackets() -> None:
    """Escape the ampersand last and every entity in a name becomes a second entity."""
    assert esc("A & B") == "A &amp; B"
    assert esc("<a>") == "&lt;a&gt;", "not `&amp;lt;a&amp;gt;`"
    assert esc("&lt;") == "&amp;lt;", "a literal `&lt;` in a record prints as `&lt;`"
    assert esc('say "hello"') == "say &quot;hello&quot;"


def test_every_section_states_what_it_does_not_contain() -> None:
    """SPEC §4: absence is a value. A section with nothing in it prints that, not a blank table."""
    empty = ReportSection(
        heading="Disagreements on file", caveat="Nothing disagrees with this person."
    )
    page = ReportDocument(
        title="x",
        subject="x",
        generated_from="CLM-2",
        reference_year=None,
        sections=(empty,),
    ).to_html()

    assert "<table" not in page, "an empty section must not render an empty table"
    assert "Nothing disagrees with this person." in page


def test_the_page_carries_the_print_rules_a_pdf_needs(seeded_document: ReportDocument) -> None:
    page = seeded_document.to_html()

    assert "@media print" in page, (
        "PDF comes from the browser, so the CSS must say what printing means"
    )
    assert "page-break-inside: avoid" in PRINT_CSS, "a table split across two sheets is unreadable"
    assert "max-width: 170mm" in PRINT_CSS, (
        "physical units, so the page measures the same everywhere"
    )
    assert 'lang="en"' in page


def test_rendering_the_same_document_twice_gives_the_same_bytes(
    seeded_document: ReportDocument,
) -> None:
    assert seeded_document.to_html() == seeded_document.to_html(), (
        "SPEC §12: the report is deterministic, so a reprint is a citation, not a new claim"
    )


def test_a_reference_year_of_none_says_so_instead_of_printing_zero(
    seeded_document: ReportDocument,
) -> None:
    unnamed = ReportDocument(
        title="x",
        subject="x",
        generated_from="CLM-3",
        reference_year=None,
        sections=(),
    ).to_html()

    assert "measured against None" not in unnamed
    assert "living status as the record stores it" in unnamed
    assert "2026" in seeded_document.to_html()


def test_band_words_come_from_the_domain_and_cannot_go_stale() -> None:
    """A hand-typed list of band names rots the day someone adds one to the enum."""
    assert set(BAND_WORDS) == {band.value for band in ConfidenceBand}
    assert BAND_WORDS["proven"] == "Proven", "spelled for a reader, not echoed as an enum value"
    assert BAND_WORDS["highly_likely"] == "Highly likely"


def test_a_withheld_row_is_marked_as_withheld(seeded_document: ReportDocument) -> None:
    page = ReportDocument(
        title="y",
        subject="y",
        generated_from="CLM-4",
        reference_year=2026,
        sections=(
            ReportSection(
                heading="What the documents say",
                rows=(
                    ReportRow(
                        subject="witness",
                        statement="withheld",
                        strength="withheld",
                        source="SRC-1",
                        withheld=True,
                    ),
                ),
            ),
        ),
    ).to_html()

    assert 'class="withheld"' in page
