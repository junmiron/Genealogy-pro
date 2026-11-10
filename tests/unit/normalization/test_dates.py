"""Genealogical date grammar (SPEC.md §4, Task 0.3).

Two properties matter more than any other here: nothing is invented, and nothing is thrown away.
A missing day stays missing; text we cannot understand comes back as :class:`UnparsedDate` with the
original string intact so a later repair pass — or the researcher — can still see it.
"""

from __future__ import annotations

import calendar as py_calendar

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from genealogy_pro.domain.dates import (
    Calendar,
    CalendarDate,
    DatePeriod,
    DateQualifier,
    DateRange,
    DualDate,
    QualifiedDate,
    UnparsedDate,
)
from genealogy_pro.normalization.dates import (
    DEFAULT_MONTH_VOCABULARY,
    MonthVocabulary,
    format_date,
    parse_date,
)


def exact(year: int, month: int | None = None, day: int | None = None) -> QualifiedDate:
    return QualifiedDate(CalendarDate(year=year, month=month, day=day))


# --------------------------------------------------------------------------- exact forms


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12 MAR 1884", exact(1884, 3, 12)),
        ("12 mar 1884", exact(1884, 3, 12)),
        ("  12   MAR   1884  ", exact(1884, 3, 12)),
        ("MAR 1884", exact(1884, 3)),
        ("1884 MAR", exact(1884, 3)),
        ("March 3, 1884", exact(1884, 3, 3)),
        ("March 1884", exact(1884, 3)),
        ("1884", exact(1884)),
        ("1 MAR 1900", exact(1900, 3, 1)),
        ("29 FEB 1884", exact(1884, 2, 29)),
    ],
)
def test_exact_dates_in_gedcom_and_common_forms(text: str, expected: QualifiedDate) -> None:
    assert parse_date(text) == expected


@pytest.mark.parametrize(
    ("text", "month"),
    [
        ("1884-03-12", 3),
        ("1900-01-01", 1),
    ],
)
def test_iso_dates_are_unambiguous_and_accepted(text: str, month: int) -> None:
    assert parse_date(text) == exact(int(text[:4]), month, int(text[8:10]))


def test_iso_without_day_keeps_the_day_absent() -> None:
    parsed = parse_date("1884-03")
    assert parsed == exact(1884, 3)
    assert isinstance(parsed, QualifiedDate) and parsed.value.day is None


# --------------------------------------------------------------------------- languages


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Spanish, including the connective words records and handwritten notes actually use.
        ("12 de marzo de 1884", exact(1884, 3, 12)),
        ("el 4 de julio de 1902", exact(1902, 7, 4)),
        ("3 de diciembre de 1899", exact(1899, 12, 3)),
        ("el 4º de julio de 1902", exact(1902, 7, 4)),  # ordinal marker, as notes write it
    ],
)
def test_spanish_dates(text: str, expected: QualifiedDate) -> None:
    assert parse_date(text) == expected


@pytest.mark.parametrize(
    ("month_name", "month"),
    [
        ("xaneiro", 1),
        ("febreiro", 2),
        ("marzo", 3),
        ("abril", 4),
        ("maio", 5),
        ("xuño", 6),
        ("xullo", 7),
        ("agosto", 8),
        ("setembro", 9),
        ("outubro", 10),
        ("novembro", 11),
        ("decembro", 12),
    ],
)
def test_galician_month_names(month_name: str, month: int) -> None:
    assert parse_date(f"3 de {month_name} de 1902") == exact(1902, month, 3)


@pytest.mark.parametrize(
    ("month_name", "month"),
    [
        ("stycznia", 1),
        ("lutego", 2),
        ("marca", 3),
        ("kwietnia", 4),
        ("maja", 5),
        ("czerwca", 6),
        ("lipca", 7),
        ("sierpnia", 8),
        ("września", 9),
        ("października", 10),
        ("listopada", 11),
        ("grudnia", 12),
    ],
)
def test_polish_genitive_month_names(month_name: str, month: int) -> None:
    """Records write "12 marca 1884" in the genitive, not "marzec"."""
    assert parse_date(f"12 {month_name} 1884") == exact(1884, month, 12)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12 marzo 1884", exact(1884, 3, 12)),
        ("3 janvier 1900", exact(1900, 1, 3)),
        ("3. Januar 1900", exact(1900, 1, 3)),  # German ordinal-dot style
        ("5 martii 1700", exact(1700, 3, 5)),  # Latin genitive, as parish registers write it
    ],
)
def test_other_pack_languages_use_the_default_vocabulary(
    text: str, expected: QualifiedDate
) -> None:
    assert parse_date(text) == expected


def test_accents_are_folded_for_matching_but_preserved_in_raw_text() -> None:
    with_accents = parse_date("después de 1884")
    without_accents = parse_date("DESPUES DE 1884")
    assert with_accents == without_accents == QualifiedDate(CalendarDate(1884), DateQualifier.AFTER)


def test_month_vocabulary_never_maps_one_token_to_two_months() -> None:
    """A silent collision here would mis-date records with no error at all."""
    seen: dict[str, int] = {}
    for token, month in DEFAULT_MONTH_VOCABULARY.tokens.items():
        assert seen.setdefault(token, month) == month, f"token {token!r} is ambiguous"


@pytest.mark.parametrize(
    ("language", "groups"), list(DEFAULT_MONTH_VOCABULARY.language_names.items())
)
def test_every_bundled_language_covers_all_twelve_months(language: str, groups: tuple) -> None:
    assert len(groups) == 12, f"{language} is missing a month"
    assert all(group for group in groups), f"{language} has an empty month entry"


def test_a_pack_can_extend_the_vocabulary_without_touching_the_default() -> None:
    """Region packs (Task 1.8) add spellings; the engine must not be edited to do it."""
    extended = DEFAULT_MONTH_VOCABULARY.extended_with({6: ("xunho",)})
    assert parse_date("3 de xunho de 1902", vocabulary=extended) == exact(1902, 6, 3)
    assert isinstance(parse_date("3 de xunho de 1902"), UnparsedDate)


def test_vocabulary_extension_rejects_a_token_that_already_means_another_month() -> None:
    with pytest.raises(ValueError, match="already means"):
        DEFAULT_MONTH_VOCABULARY.extended_with({6: ("marzo",)})


def test_building_a_vocabulary_requires_twelve_months_per_language() -> None:
    with pytest.raises(ValueError, match="12"):
        MonthVocabulary.from_language_name_lists({"zz": [("uno",), ("dos",)]})


def test_building_a_vocabulary_rejects_a_month_with_no_spelling() -> None:
    with pytest.raises(ValueError, match="no spelling"):
        MonthVocabulary.from_language_name_lists({"zz": [()] + [("x",)] * 11})


def test_vocabulary_extension_rejects_a_month_number_out_of_range() -> None:
    with pytest.raises(ValueError, match="1-12"):
        DEFAULT_MONTH_VOCABULARY.extended_with({13: ("undecimber",)})


def test_vocabulary_extension_rejects_a_blank_spelling() -> None:
    with pytest.raises(ValueError, match="blank"):
        DEFAULT_MONTH_VOCABULARY.extended_with({6: ("   ",)})


# --------------------------------------------------------------------------- qualifiers


@pytest.mark.parametrize(
    ("text", "qualifier"),
    [
        ("ABT 1884", DateQualifier.ABOUT),
        ("about 1884", DateQualifier.ABOUT),
        ("circa 1884", DateQualifier.ABOUT),
        ("ca. 1884", DateQualifier.ABOUT),
        ("h. 1884", DateQualifier.ABOUT),  # Spanish "hacia" — the usual form in civil records
        ("hacia 1884", DateQualifier.ABOUT),
        ("EST 1884", DateQualifier.ESTIMATED),
        ("CAL 1884", DateQualifier.CALCULATED),
        ("calculated from 1884", DateQualifier.CALCULATED),
        ("INT 1884", DateQualifier.INTEREST),
        ("BEF 1884", DateQualifier.BEFORE),
        ("before 1884", DateQualifier.BEFORE),
        ("antes de 1884", DateQualifier.BEFORE),
        ("AFT 1884", DateQualifier.AFTER),
        ("after 1884", DateQualifier.AFTER),
        ("despues de 1884", DateQualifier.AFTER),
    ],
)
def test_qualifier_keywords(text: str, qualifier: DateQualifier) -> None:
    parsed = parse_date(text)
    assert isinstance(parsed, QualifiedDate)
    assert parsed.qualifier is qualifier
    assert parsed.value == CalendarDate(1884)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "BET 1 JAN 1800 AND 31 DEC 1850",
            DatePeriod(CalendarDate(1800, 1, 1), CalendarDate(1850, 12, 31)),
        ),
        ("bet jan 1800 and dec 1850", DatePeriod(CalendarDate(1800, 1), CalendarDate(1850, 12))),
        ("entre 1800 y 1850", DatePeriod(CalendarDate(1800), CalendarDate(1850))),
    ],
)
def test_between_periods(text: str, expected: DatePeriod) -> None:
    assert parse_date(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("FROM 1884 TO 1890", DateRange(CalendarDate(1884), CalendarDate(1890))),
        ("desde 1884 hasta 1890", DateRange(CalendarDate(1884), CalendarDate(1890))),
        ("FROM 1884", DateRange(CalendarDate(1884), None)),
        ("TO 1890", DateRange(None, CalendarDate(1890))),
    ],
)
def test_open_and_closed_ranges(text: str, expected: DateRange) -> None:
    assert parse_date(text) == expected


# --------------------------------------------------------------------------- calendar escapes


def test_julian_escape_marks_the_calendar() -> None:
    parsed = parse_date("@#DJULIAN 1 JAN 1700@")
    assert parsed == QualifiedDate(CalendarDate(1700, 1, 1, Calendar.JULIAN))


def test_gregorian_escape_is_explicit_but_equivalent() -> None:
    assert parse_date("@#DGREGORIAN 1 JAN 1700@") == exact(1700, 1, 1)


def test_bare_escape_defaults_to_the_gregorian_calendar() -> None:
    """Producers such as MyHeritage write `@#D<date>@` with no calendar name."""
    assert parse_date("@#D12 MAR 1884@") == exact(1884, 3, 12)


def test_an_unsupported_calendar_is_kept_as_unparsed_text() -> None:
    parsed = parse_date("@#DHEBREW 5 AV 5744@")
    assert isinstance(parsed, UnparsedDate)
    assert "calendar" in parsed.reason.lower()
    assert parsed.raw == "@#DHEBREW 5 AV 5744@"


# --------------------------------------------------------------------------- dual dating


def test_dual_dated_year_shorthand_expands_the_second_year() -> None:
    """`1624/25` is one instant written old-style and new-style, not two different events."""
    parsed = parse_date("1624/25")
    assert isinstance(parsed, DualDate)
    assert parsed.first.value == CalendarDate(1624)
    assert parsed.second.value == CalendarDate(1625)


def test_dual_dated_full_dates_round_trip() -> None:
    parsed = parse_date("12 MAR 1624/12 MAR 1625")
    assert isinstance(parsed, DualDate)
    assert parsed.first.value == CalendarDate(1624, 3, 12)
    assert parsed.second.value == CalendarDate(1625, 3, 12)


def test_dual_dated_century_crossover_expands_correctly() -> None:
    """``1699/00`` is 1700 new style, not 1600."""
    parsed = parse_date("1699/00")
    assert isinstance(parsed, DualDate)
    assert (parsed.first.value.year, parsed.second.value.year) == (1699, 1700)


def test_dual_shorthand_inheriting_an_impossible_day_is_refused() -> None:
    """29 Feb 1896 old style has no 29 Feb new-style year; carrying the day over would invent it."""
    assert isinstance(parse_date("29 FEB 1896/97"), UnparsedDate)


@pytest.mark.parametrize("text", ["1624/\u00b2", "1624/2\u00b2", "1624/\uff15"])
def test_dual_dated_shorthand_with_a_non_ascii_digit_is_refused_not_crashed(text: str) -> None:
    """`str.isdigit()` is true for glyphs `int()` rejects, such as the superscript two.

    A scribbled second year in a parish register must land in the repair report like any other
    unreadable date; an exception here would abort the whole import over one glyph.
    """
    parsed = parse_date(text)
    assert isinstance(parsed, UnparsedDate)
    assert parsed.raw == text
    assert parsed.reason


def test_ambiguous_numeric_slash_dates_are_not_guessed_at() -> None:
    """3/1/1900 is 3 January or 1 March depending on who wrote it — refuse instead of choosing."""
    parsed = parse_date("3/1/1900")
    assert isinstance(parsed, UnparsedDate)
    assert "ambiguous" in parsed.reason.lower()


# ---------------------------------------------------------------------- phrases and repair text


def test_trailing_phrase_is_preserved_verbatim() -> None:
    parsed = parse_date("12 MAR 1884 (intestate)")
    assert isinstance(parsed, QualifiedDate)
    assert parsed.value == CalendarDate(1884, 3, 12)
    assert parsed.phrase == "intestate"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "@",
        "/",
        "1884/",
        "MAR",
        "32 MAR 1884",
        "29 FEB 1900",  # not a leap year
        "13 MONTH 1884",
        "the spring of last year",
        "sometime in the 1900s?",
        "1884-13-01",
    ],
)
def test_unintelligible_text_is_never_lost_and_never_raises(text: str) -> None:
    parsed = parse_date(text)
    assert isinstance(parsed, UnparsedDate)
    assert parsed.raw == text.strip()
    assert parsed.reason


@pytest.mark.parametrize(
    ("text", "reason_fragment"),
    [
        # Each reason is a line in Task 1.5's repair report, so it has to name the problem.
        ("@#DJULIAN 1 JAN 1700", "unterminated calendar escape"),
        ("@#D@", "empty calendar escape"),
        ("@#DGREGORIAN @", "no date words"),
        ("TO soon", "no usable end date"),
        ("BET 1800 AND xyz", "incomplete between-and period"),
        ("BET 1900 AND 1800", "after its end"),
        ("BET 1800", "missing its second date"),
        ("FROM 1800 TO xyz", "incomplete from-to range"),
        ("FROM 1900 TO 1800", "after its end"),
        ("FROM soon", "no usable start date"),
        ("12 MAR JUL 1884", "two different months"),
        ("99999", "year must be 1-9999"),
        ("1884 1885", "more than one year"),
        ("3 4 MAR 1884", "more than one day of the month"),
        ("1624/99", "dual dating expects"),
        ("( )", "unrecognised date word"),
    ],
)
def test_failure_reasons_name_the_problem_for_the_repair_report(
    text: str, reason_fragment: str
) -> None:
    parsed = parse_date(text)
    assert isinstance(parsed, UnparsedDate)
    assert reason_fragment in parsed.reason


def test_an_empty_parenthetical_is_not_treated_as_a_phrase() -> None:
    """Nothing would be gained by stripping "()": the whole string stays visible for repair."""
    parsed = parse_date("1884 ()")
    assert isinstance(parsed, UnparsedDate)
    assert parsed.raw == "1884 ()"


def test_unparsed_raw_text_keeps_its_original_spelling_and_case() -> None:
    parsed = parse_date("Somer Time, ye Old Style")
    assert isinstance(parsed, UnparsedDate)
    assert parsed.raw == "Somer Time, ye Old Style"


# --------------------------------------------------------------------------- formatting


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (exact(1884, 3, 12), "12 MAR 1884"),
        (exact(1884, 3), "MAR 1884"),
        (exact(1884), "1884"),
        (QualifiedDate(CalendarDate(1884), DateQualifier.ABOUT), "ABT 1884"),
        (QualifiedDate(CalendarDate(1884, 1, 1), DateQualifier.BEFORE), "BEF 1 JAN 1884"),
        (QualifiedDate(CalendarDate(1884, 1, 1), DateQualifier.AFTER), "AFT 1 JAN 1884"),
        (QualifiedDate(CalendarDate(1884), DateQualifier.CALCULATED), "CAL 1884"),
        (QualifiedDate(CalendarDate(1884), DateQualifier.ESTIMATED), "EST 1884"),
        (QualifiedDate(CalendarDate(1884), DateQualifier.INTEREST), "INT 1884"),
        (
            QualifiedDate(CalendarDate(1884, 3, 12), phrase="intestate"),
            "12 MAR 1884 (intestate)",
        ),
        (
            QualifiedDate(CalendarDate(1700, 1, 1, Calendar.JULIAN)),
            "@#DJULIAN 1 JAN 1700@",
        ),
        (
            DatePeriod(CalendarDate(1800, 1, 1), CalendarDate(1850, 12, 31)),
            "BET 1 JAN 1800 AND 31 DEC 1850",
        ),
        (DateRange(CalendarDate(1884), None), "FROM 1884"),
        (DateRange(None, CalendarDate(1890)), "TO 1890"),
        (DateRange(CalendarDate(1884), CalendarDate(1890)), "FROM 1884 TO 1890"),
        (
            DualDate(QualifiedDate(CalendarDate(1624)), QualifiedDate(CalendarDate(1625))),
            "1624/1625",
        ),
        (UnparsedDate(raw="the spring of last year", reason="no year"), "the spring of last year"),
    ],
)
def test_formatting_is_canonical_gedcom(expression: object, expected: str) -> None:
    assert format_date(expression) == expected  # type: ignore[arg-type]


def test_a_month_with_a_tiny_year_is_refused_rather_than_resolved_by_guessing() -> None:
    """Documented limit: "JAN 1" is January AD 1 or day 1 of January; the record does not say."""
    assert isinstance(parse_date("JAN 1"), UnparsedDate)


def test_formatting_a_partial_date_invents_nothing() -> None:
    """No zero-padding to a first of the month — that is how fake precision enters a tree."""
    formatted = format_date(exact(1884))
    assert formatted == "1884"
    assert "-01" not in formatted


# --------------------------------------------------------------------------- round-trip properties

_months = st.integers(min_value=1, max_value=12)


# Years start at 100 on purpose: with a month named, "JAN 1" is ambiguous between day and year, so
# the parser refuses it (documented in the grammar) and such values cannot round-trip through text.
@st.composite
def gregorian_dates(draw: st.DrawFn) -> CalendarDate:
    year = draw(st.integers(min_value=100, max_value=2400))
    month_or_none = draw(st.one_of(st.none(), _months))
    if month_or_none is None:
        return CalendarDate(year=year)
    last_day = py_calendar.monthrange(year, month_or_none)[1]
    day_or_none = draw(st.one_of(st.none(), st.integers(min_value=1, max_value=last_day)))
    return CalendarDate(year=year, month=month_or_none, day=day_or_none)


@st.composite
def round_trippable_expressions(draw: st.DrawFn) -> object:
    """Values whose canonical text is stable in both directions.

    Dual dates are generated without qualifiers or phrases on their parts: GEDCOM has no syntax for
    a qualified half of a dual date, so the parser would have to invent one.
    """
    kind = draw(st.integers(min_value=0, max_value=4))
    if kind == 0:
        return QualifiedDate(
            value=draw(gregorian_dates()),
            qualifier=draw(st.sampled_from(DateQualifier)),
            phrase=draw(st.one_of(st.none(), st.just("parish register no. 12"))),
        )
    if kind == 1:
        left, right = draw(gregorian_dates()), draw(gregorian_dates())
        start, end = sorted((left, right), key=lambda d: d.to_ordinal_range()[0])
        return DatePeriod(start=start, end=end)
    if kind == 2:
        start = draw(st.one_of(st.none(), gregorian_dates()))
        end = draw(st.one_of(st.none(), gregorian_dates()))
        if start is None and end is None:
            return DateRange(CalendarDate(year=1900), None)
        # CalendarDate has no ordering on purpose: a year-only date and a day inside it are equal in
        # span but not equal as values. Order by the first day each one names.
        if (
            start is not None
            and end is not None
            and start.to_ordinal_range()[0] > end.to_ordinal_range()[1]
        ):
            start, end = end, start
        return DateRange(start=start, end=end)
    if kind == 3:
        # Old style and new style name the same instant, so the years are one apart by definition.
        first = draw(gregorian_dates())
        return DualDate(QualifiedDate(first), QualifiedDate(CalendarDate(year=first.year + 1)))
    # Julian dates are generated year-only: their day-of-month validity follows the Julian
    # leap rule (1700 was a leap year), which is not the Gregorian one.
    return QualifiedDate(
        value=CalendarDate(
            year=draw(st.integers(min_value=1, max_value=2400)), calendar=Calendar.JULIAN
        ),
        qualifier=draw(st.sampled_from(DateQualifier)),
    )


@given(expression=round_trippable_expressions())
def test_format_then_parse_returns_an_equal_value(expression: object) -> None:
    assert parse_date(format_date(expression)) == expression  # type: ignore[arg-type]


CORPUS = [
    "12 MAR 1884",
    "MAR 1884",
    "1884",
    "ABT 1884",
    "h. 1884",
    "BET 1 JAN 1800 AND 31 DEC 1850",
    "FROM 1884 TO 1890",
    "TO 1890",
    "@#DJULIAN 1 JAN 1700@",
    "@#DHEBREW 5 AV 5744@",
    "1624/25",
    "3/1/1900",
    "",
    "?",
    "el 4 de xullo de 1902",
    "12 pażdziernika 1884",
    "después de 1884",
    "12 MAR 1884 (intestate)",
]


@given(text=st.one_of(st.sampled_from(CORPUS), st.text(max_size=40)))
@settings(suppress_health_check=[HealthCheck.too_slow])
def test_parsing_is_stable_after_one_normalisation_pass(text: str) -> None:
    """parse(format(parse(x))) == parse(x): a second pass never changes an already-parsed value."""
    once = parse_date(text)
    twice = parse_date(format_date(once))
    assert twice == once


@given(text=st.one_of(st.sampled_from(CORPUS), st.text(max_size=40)))
@settings(suppress_health_check=[HealthCheck.too_slow])
def test_parse_never_raises_and_always_keeps_the_original_text(text: str) -> None:
    parsed = parse_date(text)
    assert isinstance(parsed, QualifiedDate | DatePeriod | DateRange | DualDate | UnparsedDate)
    if isinstance(parsed, UnparsedDate):
        assert parsed.raw == text.strip()


def test_a_year_written_alongside_a_connective_word_still_reads_as_a_year() -> None:
    """`el 1884` is how a parish register writes a bare year. Dropping the connective is not
    inference about the date: there is exactly one number, and GEDCOM says a lone number is a year.
    The branch that decides this is only reached when the token list has more than one token."""
    parsed = parse_date("el 1884")

    assert isinstance(parsed, QualifiedDate)
    assert parsed.value.year == 1884
    assert parsed.value.month is None


def test_a_pack_month_spelling_containing_a_slash_is_not_read_as_a_dual_date() -> None:
    """A region pack may write an ambiguous register month as `ene/abr`. The pair reading fails —
    neither half is a date on its own — and the fallback that re-parses the whole string against
    the pack's vocabulary is what makes the spelling survive. Without it a legitimate pack month
    would be reported to the repair list as garbage."""
    vocabulary = DEFAULT_MONTH_VOCABULARY.extended_with({1: ("ene/abr",)})
    parsed = parse_date("ene/abr 1884", vocabulary=vocabulary)

    assert isinstance(parsed, QualifiedDate)
    assert parsed.value.year == 1884
    assert parsed.value.month == 1
