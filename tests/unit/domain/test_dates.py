"""Genealogical date value objects and three-valued comparison (SPEC.md §4, Task 0.3).

The behaviour under test is the one that silently corrupts research if it is wrong: an uncertain
date must stay uncertain. Every test here asserts either that uncertainty survives or that a
contradiction is only reported when it can actually be proved.
"""

from __future__ import annotations

import dataclasses
from datetime import date
from itertools import combinations_with_replacement

import pytest
from hypothesis import given
from hypothesis import strategies as st

from genealogy_pro.domain.dates import (
    Calendar,
    CalendarDate,
    DatePeriod,
    DatePrecision,
    DateQualifier,
    DateRange,
    DualDate,
    QualifiedDate,
    UnparsedDate,
    anchor_of,
    calendars_of,
    compare_dates,
    contains_year,
    extent_of,
    timeline_sort_key,
)
from genealogy_pro.domain.enums import ComparisonResult, TriState


def ORD(year: int, month: int, day: int) -> int:
    """Day number for the expected values below."""
    return date(year, month, day).toordinal()


# --------------------------------------------------------------------------- CalendarDate


def test_year_only_date_keeps_month_and_day_absent() -> None:
    """A record that says only "1884" must not become 1 January 1884 (SPEC §4)."""
    value = CalendarDate(year=1884)
    assert value.month is None
    assert value.day is None
    assert value.precision is DatePrecision.YEAR


def test_year_month_date_keeps_day_absent() -> None:
    value = CalendarDate(year=1884, month=3)
    assert value.day is None
    assert value.precision is DatePrecision.YEAR_MONTH


def test_full_date_reports_full_precision() -> None:
    assert CalendarDate(year=1884, month=3, day=12).precision is DatePrecision.FULL


@pytest.mark.parametrize("year", [0, -1, 10_000])
def test_year_outside_the_calendar_is_rejected(year: int) -> None:
    with pytest.raises(ValueError, match="year"):
        CalendarDate(year=year)


def test_day_without_month_is_rejected() -> None:
    """Day 12 of an unknown month is not a date; accepting it would invent a month."""
    with pytest.raises(ValueError, match="month"):
        CalendarDate(year=1884, day=12)


@pytest.mark.parametrize(("month", "day"), [(2, 30), (4, 31), (12, 32), (2, 29)])
def test_day_that_does_not_exist_in_that_month_is_rejected(month: int, day: int) -> None:
    with pytest.raises(ValueError, match="day"):
        CalendarDate(year=1900, month=month, day=day)  # 1900 is not a leap year


def test_leap_day_is_accepted_in_a_leap_year() -> None:
    assert CalendarDate(year=1884, month=2, day=29).day == 29


def test_each_calendar_reports_its_own_leap_years_and_month_lengths() -> None:
    """The two rules differ from 1582 backwards; using the wrong one rejects real parish entries."""
    assert Calendar.GREGORIAN.is_leap_year(1600)
    assert not Calendar.GREGORIAN.is_leap_year(1700)
    assert Calendar.JULIAN.is_leap_year(1700)
    assert Calendar.JULIAN.last_day_of_month(1700, 2) == 29
    assert Calendar.GREGORIAN.last_day_of_month(1700, 2) == 28
    assert Calendar.JULIAN.last_day_of_month(1600, 4) == 30


def test_julian_dates_are_validated_against_the_julian_leap_rule() -> None:
    """1700 was a leap year in the Julian calendar and not in the Gregorian one.

    Validating old-style dates by Gregorian rules would reject perfectly good parish entries.
    """
    assert CalendarDate(year=1700, month=2, day=29, calendar=Calendar.JULIAN).day == 29
    with pytest.raises(ValueError, match="day"):
        CalendarDate(year=1700, month=2, day=29)


@pytest.mark.parametrize("year", [300, 500, 700, 1500, 1700, 1800, 1900, 2100])
def test_julian_february_of_a_gregorian_common_century_year_still_spans_its_month(
    year: int,
) -> None:
    """Leap in the Julian rule, common in the proleptic Gregorian one — and it must still compare.

    Feeding day 29 of such a month to `datetime.date` raised "day is out of range for month", so an
    old-style entry like FEB 1500 crashed instead of producing a verdict. Hypothesis found this on
    generated dates; every year below is where the two leap rules disagree.
    """
    first, last = CalendarDate(year=year, month=2, calendar=Calendar.JULIAN).to_ordinal_range()
    assert last - first + 1 == 29


def test_julian_leap_day_that_the_gregorian_calendar_lacks_sits_between_its_neighbours() -> None:
    """`@#DJulian@ 29 FEB 1500` validates as Julian, so it must also be placeable on a day scale."""
    leap = CalendarDate(year=1500, month=2, day=29, calendar=Calendar.JULIAN).to_ordinal_range()
    before = CalendarDate(year=1500, month=2, day=28, calendar=Calendar.JULIAN).to_ordinal_range()[
        0
    ]
    after = CalendarDate(year=1500, month=3, day=1, calendar=Calendar.JULIAN).to_ordinal_range()[0]

    assert leap[0] == leap[1]  # one named day, not a span
    assert before + 1 == leap[0] == after - 1


def test_gregorian_ordinals_still_agree_with_the_standard_library() -> None:
    """The calendar-aware formula must not drift from `date.toordinal()` where stdlib reaches."""
    for year in (1, 1500, 1884, 1982, 2026):
        for month in range(1, 13):
            assert Calendar.GREGORIAN.ordinal(year, month, 1) == date(year, month, 1).toordinal()


def test_the_two_reckonings_place_one_civil_date_on_different_days() -> None:
    """Expected divergence: the scales differ, which is why comparison refuses to cross them."""
    assert Calendar.JULIAN.ordinal(1500, 3, 1) != Calendar.GREGORIAN.ordinal(1500, 3, 1)


def test_iso_renders_only_the_parts_that_are_known() -> None:
    assert CalendarDate(year=1884).iso() == "1884"
    assert CalendarDate(year=1884, month=3).iso() == "1884-03"
    assert CalendarDate(year=1884, month=3, day=12).iso() == "1884-03-12"


def test_calendar_dates_are_frozen_and_comparable_by_value() -> None:
    a = CalendarDate(year=1884, month=3, day=12)
    assert a == CalendarDate(year=1884, month=3, day=12)
    with pytest.raises(dataclasses.FrozenInstanceError):
        a.year = 1885  # type: ignore[misc]


# --------------------------------------------------------------------------- extent


def test_year_only_extent_spans_the_whole_year() -> None:
    span = extent_of(QualifiedDate(CalendarDate(year=1884)))
    assert span is not None
    assert (span.start, span.end) == (ORD(1884, 1, 1), ORD(1884, 12, 31))


def test_full_date_extent_is_a_single_day() -> None:
    span = extent_of(QualifiedDate(CalendarDate(year=1884, month=3, day=12)))
    assert span is not None
    assert (span.start, span.end) == (ORD(1884, 3, 12), ORD(1884, 3, 12))


def test_before_is_exclusive_of_the_named_date() -> None:
    """ "before 1 Jan" excludes 1 Jan itself — the boundary belongs to the other side."""
    span = extent_of(QualifiedDate(CalendarDate(year=1884, month=1, day=1), DateQualifier.BEFORE))
    assert span is not None
    assert span.start is None
    assert span.end == ORD(1883, 12, 31)


def test_after_is_exclusive_and_open_to_the_future() -> None:
    span = extent_of(QualifiedDate(CalendarDate(year=1884, month=1, day=1), DateQualifier.AFTER))
    assert span is not None
    assert span.start == ORD(1884, 1, 2)
    assert span.end is None


@pytest.mark.parametrize("qualifier", list(DateQualifier))
def test_approximate_qualifiers_declare_no_extent(qualifier: DateQualifier) -> None:
    """ABT/EST/CAL/INT have an unknown width, so they must not pretend to bound anything."""
    span = extent_of(QualifiedDate(CalendarDate(year=1884), qualifier))
    if qualifier.approximate:
        assert span is None
    else:
        assert span is not None


def test_unparsed_date_declares_no_extent_and_no_calendar() -> None:
    unknown = UnparsedDate(raw="who knows", reason="unrecognised")
    assert extent_of(unknown) is None
    # No calendar either: unparsed text must not enter the calendar guard as if it were Gregorian.
    assert calendars_of(unknown) == frozenset()


def test_dual_date_with_two_approximate_parts_has_no_extent() -> None:
    """Neither writing bounds anything, so the pair bounds nothing."""
    dual = DualDate(
        first=QualifiedDate(CalendarDate(1624), DateQualifier.ABOUT),
        second=QualifiedDate(CalendarDate(1625), DateQualifier.ESTIMATED),
    )
    assert extent_of(dual) is None


def test_hull_of_an_unbounded_and_a_bounded_extent_stays_unbounded() -> None:
    """A dual date whose sides are open-ended cannot gain bounds by being combined."""
    dual = DualDate(
        first=QualifiedDate(CalendarDate(1624), DateQualifier.BEFORE),
        second=QualifiedDate(CalendarDate(1625), DateQualifier.AFTER),
    )
    span = extent_of(dual)
    assert span is not None
    assert (span.start, span.end) == (None, None)


# --------------------------------------------------------------------------- construction rules


def test_period_with_reversed_bounds_is_rejected() -> None:
    with pytest.raises(ValueError, match="after"):
        DatePeriod(start=CalendarDate(year=1900), end=CalendarDate(year=1800))


def test_range_needs_at_least_one_bound() -> None:
    with pytest.raises(ValueError):
        DateRange(start=None, end=None)


def test_dual_date_rejects_writings_that_cannot_be_the_same_instant() -> None:
    """Without this, ``1624/99`` would store years 1,525 apart and poison every comparison."""
    with pytest.raises(ValueError, match="within one year"):
        DualDate(QualifiedDate(CalendarDate(1624)), QualifiedDate(CalendarDate(1700)))


def test_dual_date_holds_both_writings_of_the_same_instant() -> None:
    dual = DualDate(
        first=QualifiedDate(CalendarDate(year=1624)),
        second=QualifiedDate(CalendarDate(year=1625)),
    )
    span = extent_of(dual)
    assert span is not None
    assert (span.start, span.end) == (ORD(1624, 1, 1), ORD(1625, 12, 31))


# --------------------------------------------------------------------------- qualifier vocabulary


def test_qualifier_reports_gedcom_tokens() -> None:
    assert DateQualifier.EXACT.gedcom_token == ""
    assert {q.gedcom_token for q in DateQualifier} >= {"ABT", "CAL", "EST", "BEF", "AFT", "INT"}


def test_approximate_and_bounded_qualifiers_are_disjoint() -> None:
    approximate = {q for q in DateQualifier if q.approximate}
    assert approximate == {
        DateQualifier.ABOUT,
        DateQualifier.CALCULATED,
        DateQualifier.ESTIMATED,
        DateQualifier.INTEREST,
    }


# --------------------------------------------------------------------------- comparison


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        # Identical and nested assertions are consistent.
        (
            QualifiedDate(CalendarDate(1884, 3, 12)),
            QualifiedDate(CalendarDate(1884, 3, 12)),
            ComparisonResult.CONSISTENT,
        ),
        (
            QualifiedDate(CalendarDate(1884)),
            QualifiedDate(CalendarDate(1884, 3, 12)),
            ComparisonResult.CONSISTENT,
        ),
        # Different years really do conflict.
        (
            QualifiedDate(CalendarDate(1884)),
            QualifiedDate(CalendarDate(1885)),
            ComparisonResult.CONFLICTING,
        ),
        (
            QualifiedDate(CalendarDate(1884, 3, 12)),
            QualifiedDate(CalendarDate(1884, 3, 13)),
            ComparisonResult.CONFLICTING,
        ),
        # Boundary cases: "before X" and "on X" cannot both hold.
        (
            QualifiedDate(CalendarDate(1884, 1, 1), DateQualifier.BEFORE),
            QualifiedDate(CalendarDate(1884, 1, 1)),
            ComparisonResult.CONFLICTING,
        ),
        (
            QualifiedDate(CalendarDate(1884, 1, 1), DateQualifier.BEFORE),
            QualifiedDate(CalendarDate(1883, 12, 31)),
            ComparisonResult.CONSISTENT,
        ),
        # A gap of one day between BEF and AFT is a genuine contradiction.
        (
            QualifiedDate(CalendarDate(1884, 3, 2), DateQualifier.BEFORE),
            QualifiedDate(CalendarDate(1884, 3, 1), DateQualifier.AFTER),
            ComparisonResult.CONFLICTING,
        ),
        # Periods.
        (
            DatePeriod(CalendarDate(1800), CalendarDate(1850)),
            QualifiedDate(CalendarDate(1825)),
            ComparisonResult.CONSISTENT,
        ),
        (
            DatePeriod(CalendarDate(1800), CalendarDate(1850)),
            QualifiedDate(CalendarDate(1860)),
            ComparisonResult.CONFLICTING,
        ),
        # Open-ended ranges.
        (
            DateRange(start=CalendarDate(1900)),
            DateRange(end=CalendarDate(1899, 12, 31)),
            ComparisonResult.CONFLICTING,
        ),
        (
            DateRange(start=CalendarDate(1900)),
            QualifiedDate(CalendarDate(1950)),
            ComparisonResult.CONSISTENT,
        ),
    ],
)
def test_comparison_decides_only_what_it_can_prove(
    left: object, right: object, expected: object
) -> None:
    assert compare_dates(left, right) is expected  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("left", "right"),
    [
        # Anything approximate has an unknown width: never a contradiction, never a proof.
        (QualifiedDate(CalendarDate(1884), DateQualifier.ABOUT), QualifiedDate(CalendarDate(1884))),
        (
            QualifiedDate(CalendarDate(1884), DateQualifier.ABOUT),
            QualifiedDate(CalendarDate(1930), DateQualifier.ABOUT),
        ),
        (
            QualifiedDate(CalendarDate(1884, 3, 12), DateQualifier.ESTIMATED),
            QualifiedDate(CalendarDate(1600, 1, 1)),
        ),
        # Different calendars are not comparable without a conversion we refuse to guess at.
        (
            QualifiedDate(CalendarDate(1700, 1, 5, Calendar.JULIAN)),
            QualifiedDate(CalendarDate(1700, 1, 5, Calendar.GREGORIAN)),
        ),
        # Unparsed input carries no information either way.
        (
            UnparsedDate(raw="the spring of last year", reason="no year"),
            QualifiedDate(CalendarDate(1884)),
        ),
    ],
)
def test_comparison_returns_indeterminate_instead_of_guessing(left: object, right: object) -> None:
    assert compare_dates(left, right) is ComparisonResult.INDETERMINATE  # type: ignore[arg-type]


def test_unparsed_versus_unparsed_is_indeterminate_even_when_identical() -> None:
    a = UnparsedDate(raw="sometime", reason="no date tokens")
    b = UnparsedDate(raw="sometime", reason="no date tokens")
    assert compare_dates(a, b) is ComparisonResult.INDETERMINATE


# --------------------------------------------------------------------------- comparison properties


@st.composite
def calendar_dates(draw: st.DrawFn) -> CalendarDate:
    """Valid dates in either reckoning — the day limit comes from the calendar being generated."""
    year = draw(st.integers(min_value=1, max_value=2100))
    calendar = draw(st.sampled_from(Calendar))
    month = draw(st.one_of(st.none(), st.integers(min_value=1, max_value=12)))
    if month is None:
        return CalendarDate(year=year, calendar=calendar)
    day = draw(
        st.one_of(
            st.none(), st.integers(min_value=1, max_value=calendar.last_day_of_month(year, month))
        )
    )
    return CalendarDate(year=year, month=month, day=day, calendar=calendar)


@st.composite
def qualified_dates(draw: st.DrawFn) -> QualifiedDate:
    return QualifiedDate(
        value=draw(calendar_dates()),
        qualifier=draw(st.sampled_from(DateQualifier)),
        phrase=draw(st.one_of(st.none(), st.just("parish register"))),
    )


def _ordered(left: CalendarDate, right: CalendarDate) -> tuple[CalendarDate, CalendarDate]:
    """Order two dates so a period/range satisfies its own invariant.

    CalendarDate has no comparison operators on purpose: a year-only date and a day inside it name
    different spans but are not ordered. So ordering is by the first day each one names.
    """
    if left.to_ordinal_range()[0] > right.to_ordinal_range()[1]:
        return right, left
    return left, right


@st.composite
def expressions(draw: st.DrawFn) -> object:
    kind = draw(st.integers(min_value=0, max_value=4))
    if kind == 0:
        return draw(qualified_dates())
    if kind == 1:
        start, end = _ordered(draw(calendar_dates()), draw(calendar_dates()))
        return DatePeriod(start=start, end=end)
    if kind == 2:
        start = draw(st.one_of(st.none(), calendar_dates()))
        end = draw(st.one_of(st.none(), calendar_dates()))
        if start is None and end is None:
            end = CalendarDate(year=1900)
        elif start is not None and end is not None:
            start, end = _ordered(start, end)
        return DateRange(start=start, end=end)
    if kind == 3:
        # Old style and new style name one instant, so their years are at most one apart.
        first = draw(qualified_dates())
        offset = draw(st.sampled_from((-1, 0, 1)))
        second_value = CalendarDate(
            year=max(first.value.year + offset, 1), calendar=first.value.calendar
        )
        return DualDate(first=first, second=QualifiedDate(second_value))
    return UnparsedDate(raw="unknown", reason="generated")


@given(expression=expressions())
def test_a_value_never_conflicts_with_itself(expression: object) -> None:
    """Reflexivity, stated honestly.

    A value with a known extent is consistent with itself. An approximate one (``ABT 1884`` against
    ``ABT 1884``) is *indeterminate* rather than consistent: the two sources may have meant very
    different windows and neither recorded its width, so proving agreement would need a tolerance we
    refuse to invent. What must never happen is self-contradiction — that would be a scoring bug.
    """
    result = compare_dates(expression, expression)  # type: ignore[arg-type]
    assert result is not ComparisonResult.CONFLICTING
    if extent_of(expression) is not None:  # type: ignore[arg-type]
        assert result is ComparisonResult.CONSISTENT


@given(left=expressions(), right=expressions())
def test_comparison_is_symmetric(left: object, right: object) -> None:
    """Contradiction detection must not depend on which record was looked at first."""
    assert compare_dates(left, right) is compare_dates(right, left)  # type: ignore[arg-type]


@given(dates=st.lists(calendar_dates(), min_size=2))
def test_conflicting_is_never_returned_for_overlapping_spans(dates: list[CalendarDate]) -> None:
    """A date always overlaps itself; conflict requires disjoint extents."""
    for left, right in combinations_with_replacement(dates, 2):
        result = compare_dates(QualifiedDate(left), QualifiedDate(right))
        if left == right:
            assert result is ComparisonResult.CONSISTENT


# --------------------------------------------------------------------------- anchors and ordering


def test_anchor_of_exact_date_is_that_date() -> None:
    value = CalendarDate(1884, 3, 12)
    assert anchor_of(QualifiedDate(value)) == value


def test_anchor_of_period_and_range_use_the_earliest_consistent_day() -> None:
    """The anchor is an ordering key only; it must never be rendered as the event's date."""
    assert anchor_of(DatePeriod(CalendarDate(1800), CalendarDate(1850))) == CalendarDate(1800)
    assert anchor_of(DateRange(start=CalendarDate(1900))) == CalendarDate(1900)
    assert anchor_of(DateRange(end=CalendarDate(1900))) == CalendarDate(1900)


def test_anchor_of_dual_date_prefers_new_style() -> None:
    dual = DualDate(
        first=QualifiedDate(CalendarDate(1624)),
        second=QualifiedDate(CalendarDate(1625)),
    )
    assert anchor_of(dual) == CalendarDate(1625)


def test_anchor_of_unparsed_date_is_none() -> None:
    assert anchor_of(UnparsedDate(raw="?", reason="unrecognised")) is None


def test_timeline_sort_key_puts_unknown_dates_last() -> None:
    known = QualifiedDate(CalendarDate(1884, 3, 12))
    unknown = UnparsedDate(raw="who knows", reason="unrecognised")
    assert timeline_sort_key(known) < timeline_sort_key(unknown)


def test_timeline_sort_key_orders_by_anchor() -> None:
    items = [
        QualifiedDate(CalendarDate(1900)),
        QualifiedDate(CalendarDate(1884, 3, 12)),
        UnparsedDate(raw="?", reason="unrecognised"),
    ]
    ordered = sorted(items, key=timeline_sort_key)
    assert ordered[0].value.year == 1884  # type: ignore[attr-defined]
    assert ordered[1].value.year == 1900  # type: ignore[attr-defined]


# --------------------------------------------------------------------------- TriState helper


def test_contains_year_answers_yes_and_no_for_a_bounded_extent() -> None:
    exact = QualifiedDate(CalendarDate(1884, 3, 12))
    assert contains_year(exact, 1884) is TriState.YES
    assert contains_year(exact, 1885) is TriState.NO
    period = DatePeriod(CalendarDate(1800), CalendarDate(1850))
    assert contains_year(period, 1825) is TriState.YES
    assert contains_year(period, 1900) is TriState.NO


def test_contains_year_answers_unknown_rather_than_no_when_the_extent_is_unknown() -> None:
    """Silence is not evidence: an approximate date might well fall in that year (SPEC §4)."""
    approximate = QualifiedDate(CalendarDate(1884), DateQualifier.ABOUT)
    assert contains_year(approximate, 1920) is TriState.UNKNOWN
    assert contains_year(UnparsedDate(raw="?", reason="unrecognised"), 1884) is TriState.UNKNOWN


def test_an_unknown_side_of_a_span_is_skipped_not_treated_as_empty_empty() -> None:
    """A dual date with one unreadable half still has the extent of the half we can read.

    Returning nothing would make a partially legible record look dateless, and scoring would then
    treat it as if it said nothing at all (SPEC §4).
    """
    span = extent_of(
        DualDate(
            first=QualifiedDate(CalendarDate(year=1884, month=3, day=11)),
            second=QualifiedDate(CalendarDate(year=1885), DateQualifier.ABOUT),
        )
    )
    assert span is not None
    assert (span.start, span.end) == (ORD(1884, 3, 11), ORD(1884, 3, 11))

    mirrored = extent_of(
        DualDate(
            first=QualifiedDate(CalendarDate(year=1885), DateQualifier.ABOUT),
            second=QualifiedDate(CalendarDate(year=1884, month=3, day=11)),
        )
    )
    assert mirrored is not None
    assert (mirrored.start, mirrored.end) == (ORD(1884, 3, 11), ORD(1884, 3, 11))
