"""Genealogical date values and three-valued comparison (SPEC.md §4).

Two rules shape everything here, both of them consequences of "evidence-first, never invent":

1. **Absent components stay absent.** A record that says 1884 does not become 1 January 1884. The
   day and month are ``None``, not defaults, all the way to storage and back.
2. **Comparison is three-valued.** `consistent` / `conflicting` / `indeterminate`. Two dates
   conflict only when no single real event could satisfy both assertions; they are indeterminate
   whenever the information needed to decide is missing. Turning "unknown" into "contradiction"
   would manufacture conflicts that waste research time, and turning it into "agreement" would
   hide them — so the third value is not a fallback, it is the honest answer.

The type lives in ``domain`` rather than ``normalization`` because storage must persist parsed
dates without importing the grammar (see the dependency direction in CAPABILITY-MAP.md): this
module holds *what a date is*, :mod:`genealogy_pro.normalization.dates` holds *how one is written*.

No calendar conversion happens anywhere in this module. A Julian and a Gregorian assertion about
the same event are simply not comparable until someone cites the conversion, so they compare as
indeterminate.
"""

from __future__ import annotations

import calendar as py_calendar
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from genealogy_pro.domain.enums import ComparisonResult, TriState

_MAX_YEAR = 9999

#: The Julian Day Number of 0001-01-01 (proleptic Gregorian) is 1721426, and `toordinal()` calls
#: that same day 1 — so `ordinal = jdn - this` lands both calendars on the ordinal scale of
#: :meth:`datetime.date.toordinal`. See :meth:`Calendar.ordinal` for why that matters.
_JDN_MINUS_ORDINAL = 1721425


class Calendar(StrEnum):
    """The reckoning a date was written in; only the two West European ones appear here."""

    GREGORIAN = "gregorian"
    JULIAN = "julian"

    def is_leap_year(self, year: int) -> bool:
        """Leap rule *of this calendar*.

        Worth its own method: 1700 was a leap year in the Julian reckoning but not in the Gregorian,
        so validating an old-style parish entry by Gregorian rules rejects a real record.
        """
        if self is Calendar.JULIAN:
            return year % 4 == 0
        return py_calendar.isleap(year)

    def last_day_of_month(self, year: int, month: int) -> int:
        if self is Calendar.JULIAN and month == 2:
            return 29 if self.is_leap_year(year) else 28
        return py_calendar.monthrange(year, month)[1]

    def ordinal(self, year: int, month: int, day: int) -> int:
        """Day number of this calendar's civil date, on the proleptic-Gregorian ordinal scale.

        Never hands a calendar-specific day to :class:`datetime.date`, which is what makes it safe.
        1500 and 1700 are leap years in the Julian reckoning and common years in the proleptic
        Gregorian one, so `date(1500, 2, 29)` — a real day named by an old-style parish entry —
        raises instead of counting. Every month-end therefore goes through this arithmetic.

        The formula is the standard Julian Day Number, shifted by a constant chosen so Gregorian
        results are identical to :meth:`datetime.date.toordinal`. Cross-calendar comparison stays
        refused by :func:`compare_dates`; within one calendar the scale is continuous and correct.
        """
        shifted_year = year + 4800 - (14 - month) // 12
        shifted_month = month + 12 * ((14 - month) // 12) - 3
        day_number = day + (153 * shifted_month + 2) // 5 + 365 * shifted_year + shifted_year // 4
        if self is Calendar.JULIAN:
            return day_number - 32083 - _JDN_MINUS_ORDINAL
        return day_number - shifted_year // 100 + shifted_year // 400 - 32045 - _JDN_MINUS_ORDINAL


class DatePrecision(StrEnum):
    """How much of the date the source actually states. Drives repair reports and scoring."""

    YEAR = "year"
    YEAR_MONTH = "year_month"
    FULL = "full"


class DateQualifier(StrEnum):
    """What the source claims about the date it gives (GEDCOM's date-status prefixes)."""

    EXACT = "exact"
    ABOUT = "about"
    CALCULATED = "calculated"
    ESTIMATED = "estimated"
    BEFORE = "before"
    AFTER = "after"
    INTEREST = "interest"

    @property
    def approximate(self) -> bool:
        """True when the source gives a point but not its precision.

        These four assert *whereabouts*, not bounds: ``ABT 1884`` does not exclude 1885, and no
        rule in this module pretends otherwise. Their extent is therefore unknown rather than
        widened by an invented tolerance: a tolerance would be our number, not the record's, and
        it would move confidence scores invisibly.
        """
        return self in _APPROXIMATE_QUALIFIERS

    @property
    def gedcom_token(self) -> str:
        """The 5.5.1 prefix for this qualifier; empty for an unqualified date."""
        return _GEDCOM_TOKEN_BY_QUALIFIER[self]


_APPROXIMATE_QUALIFIERS = frozenset(
    {DateQualifier.ABOUT, DateQualifier.CALCULATED, DateQualifier.ESTIMATED, DateQualifier.INTEREST}
)

_GEDCOM_TOKEN_BY_QUALIFIER: dict[DateQualifier, str] = {
    DateQualifier.EXACT: "",
    DateQualifier.ABOUT: "ABT",
    DateQualifier.CALCULATED: "CAL",
    DateQualifier.ESTIMATED: "EST",
    DateQualifier.BEFORE: "BEF",
    DateQualifier.AFTER: "AFT",
    DateQualifier.INTEREST: "INT",
}


@dataclass(frozen=True, slots=True)
class CalendarDate:
    """A date as stated by a source: year always, month and day only when the record gives them.

    ``calendar`` belongs to the components rather than to the surrounding expression because it is
    the *numbers* that are reckoned differently — 5 January 1700 old style is a different instant,
    not a different way of writing the same one.
    """

    year: int
    month: int | None = None
    day: int | None = None
    calendar: Calendar = Calendar.GREGORIAN

    def __post_init__(self) -> None:
        if not 1 <= self.year <= _MAX_YEAR:
            raise ValueError(f"year must be 1-{_MAX_YEAR}, got {self.year}")
        if self.month is not None and not 1 <= self.month <= 12:
            raise ValueError(f"month must be 1-12, got {self.month}")
        if self.day is not None:
            if self.month is None:
                # Accepting this would mean choosing a month the record never named.
                raise ValueError("a day requires a month; day-of-year alone is not a date")
            last = self.calendar.last_day_of_month(self.year, self.month)
            if not 1 <= self.day <= last:
                raise ValueError(
                    f"day {self.day} does not exist in {self.calendar.value} "
                    f"{self.year}-{self.month:02d} (last day is {last})"
                )

    @property
    def precision(self) -> DatePrecision:
        if self.day is not None:
            return DatePrecision.FULL
        if self.month is not None:
            return DatePrecision.YEAR_MONTH
        return DatePrecision.YEAR

    def iso(self) -> str:
        """ISO 8601 text for the parts that are known — never padded into false precision."""
        if self.day is not None and self.month is not None:
            return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"
        if self.month is not None:
            return f"{self.year:04d}-{self.month:02d}"
        return f"{self.year:04d}"

    def to_ordinal_range(self) -> tuple[int, int]:
        """First and last day (proleptic-Gregorian ordinals) covered by this statement.

        The span is exactly what the statement names: one day when the day is given, one month when
        only month and year are, one year when only the year is. A year-only date covering its whole
        year is what makes ``1884`` consistent with ``12 MAR 1884`` instead of conflicting with it.

        Day numbers come from :meth:`Calendar.ordinal`, each calendar counting its own days —
        including the Julian leap days that the proleptic Gregorian calendar lacks. Cross-calendar
        comparison stays refused by :func:`compare_dates`.
        """
        month = self.month
        if month is None:
            first = self.calendar.ordinal(self.year, 1, 1)
            return (first, self.calendar.ordinal(self.year, 12, 31))
        if self.day is not None:
            stated = self.calendar.ordinal(self.year, month, self.day)
            return (stated, stated)
        last_day = self.calendar.last_day_of_month(self.year, month)
        return (
            self.calendar.ordinal(self.year, month, 1),
            self.calendar.ordinal(self.year, month, last_day),
        )


@dataclass(frozen=True, slots=True)
class DateExtent:
    """Days an assertion allows the real event to fall on. ``None`` means unbounded, not unknown.

    An *unknown* extent is the absence of a :class:`DateExtent` (see :func:`extent_of`), which stops
    "spans all of history" and "we have no idea" collapsing into each other — the first can
    contradict a date, the second never can.
    """

    start: int | None
    end: int | None

    def overlaps(self, other: DateExtent) -> bool:
        """True unless one extent ends strictly before the other begins."""
        if self.start is not None and other.end is not None and self.start > other.end:
            return False
        return not (other.start is not None and self.end is not None and other.start > self.end)

    def hull(self, other: DateExtent) -> DateExtent:
        """Smallest extent covering both — conservative: it can only ever under-report conflicts."""
        return DateExtent(
            start=_min_bound(self.start, other.start),
            end=_max_bound(self.end, other.end),
        )

    def contains_year(self, year: int) -> TriState:
        """YES if any day of `year` is allowed, NO if none is — never both, never neither."""
        candidate = DateExtent(date(year, 1, 1).toordinal(), date(year, 12, 31).toordinal())
        return TriState.YES if candidate.overlaps(self) else TriState.NO


def _is_reversed(start: CalendarDate, end: CalendarDate) -> bool:
    """True when the first statement names only days after every day the second one names."""
    return start.to_ordinal_range()[0] > end.to_ordinal_range()[1]


def _min_bound(left: int | None, right: int | None) -> int | None:
    """Minimum treating ``None`` as unbounded (i.e. never the winner)."""
    if left is None or right is None:
        return None
    return min(left, right)


def _max_bound(left: int | None, right: int | None) -> int | None:
    if left is None or right is None:
        return None
    return max(left, right)


# --------------------------------------------------------------------------- expressions


@dataclass(frozen=True, slots=True)
class QualifiedDate:
    """One stated date plus what the source says about its accuracy.

    ``phrase`` keeps GEDCOM's trailing parenthetical (``12 MAR 1884 (intestate)``). It is not a date
    and must never be scored as one, but discarding it would lose the researcher's own words.
    """

    value: CalendarDate
    qualifier: DateQualifier = DateQualifier.EXACT
    phrase: str | None = None


@dataclass(frozen=True, slots=True)
class DatePeriod:
    """GEDCOM ``BET <a> AND <b>`` — the event lies within these bounds and nowhere else."""

    start: CalendarDate
    end: CalendarDate
    phrase: str | None = None

    def __post_init__(self) -> None:
        if _is_reversed(self.start, self.end):
            raise ValueError(f"period start {self.start.iso()} is after its end {self.end.iso()}")


@dataclass(frozen=True, slots=True)
class DateRange:
    """GEDCOM ``FROM <a> [TO <b>]``: a span observed to be running. Either end may be open.

    Both bounds default to absent so the one-sided form reads naturally (``DateRange(end=x)``);
    constructing one with neither bound is refused below rather than silently meaning "always".
    """

    start: CalendarDate | None = None
    end: CalendarDate | None = None
    phrase: str | None = None

    def __post_init__(self) -> None:
        start, end = self.start, self.end
        if start is None and end is None:
            raise ValueError("a range with neither bound asserts nothing")
        if start is not None and end is not None and _is_reversed(start, end):
            raise ValueError(f"range start {start.iso()} is after its end {end.iso()}")


@dataclass(frozen=True, slots=True)
class DualDate:
    """The same instant written twice, old style and new (``1624/25``, ``O.S. / N.S.``).

    Kept as two parts rather than collapsed to one year: which side a scribe used is itself evidence
    about the parish, and collapsing silently picks an answer the record did not give.
    """

    first: QualifiedDate
    second: QualifiedDate
    phrase: str | None = None

    def __post_init__(self) -> None:
        """Both writings must name almost the same year — that is what dual dating *means*.

        Parishes disagreed about when the year began, so old and new style differ by at most one
        year. Refusing anything wider is what stops ``1624/99`` from being stored as a pair of years
        1,525 apart, which would then poison every comparison it took part in.
        """
        gap = abs(self.first.value.year - self.second.value.year)
        if gap > 1:
            raise ValueError(
                f"dual dating expects the two writings within one year, got "
                f"{self.first.value.iso()} and {self.second.value.iso()}"
            )


@dataclass(frozen=True, slots=True)
class UnparsedDate:
    """Text we could not read as a date, preserved exactly as written.

    This is the only container allowed to hold an uninterpretable value, and it exists so that
    "could not parse" stays visible in a repair report instead of becoming ``None`` — a missing date
    and a garbled one call for completely different research actions.
    """

    raw: str
    reason: str


type GenealogicalDate = QualifiedDate | DatePeriod | DateRange | DualDate | UnparsedDate


def calendars_of(expression: GenealogicalDate) -> frozenset[Calendar]:
    """Which reckonings appear in an expression — the guard against cross-calendar comparison."""
    if isinstance(expression, UnparsedDate):
        return frozenset()
    if isinstance(expression, QualifiedDate):
        return frozenset({expression.value.calendar})
    if isinstance(expression, DatePeriod):
        return frozenset({expression.start.calendar, expression.end.calendar})
    if isinstance(expression, DualDate):
        return calendars_of(expression.first) | calendars_of(expression.second)
    range_ = expression
    found: set[Calendar] = set()
    if range_.start is not None:
        found.add(range_.start.calendar)
    if range_.end is not None:
        found.add(range_.end.calendar)
    return frozenset(found)


def extent_of(expression: GenealogicalDate) -> DateExtent | None:
    """The days consistent with an assertion, or ``None`` when its width is unknown.

    ``None`` comes back for approximate qualifiers and unparsed text. Callers must treat that as
    "cannot decide", never as "unbounded" — the difference is the whole content of SPEC §4's rule
    that uncertainty survives end to end.
    """
    if isinstance(expression, UnparsedDate):
        return None
    if isinstance(expression, QualifiedDate):
        return _extent_of_qualified(expression)
    if isinstance(expression, DatePeriod):
        return DateExtent(
            expression.start.to_ordinal_range()[0],
            expression.end.to_ordinal_range()[1],
        )
    if isinstance(expression, DateRange):
        start = expression.start.to_ordinal_range()[0] if expression.start is not None else None
        end = expression.end.to_ordinal_range()[1] if expression.end is not None else None
        return DateExtent(start, end)
    return _hull_of(extent_of(expression.first), extent_of(expression.second))


def _extent_of_qualified(expression: QualifiedDate) -> DateExtent | None:
    """A stated date spans what it names; ``BEF``/``AFT`` cut it at the boundary, exclusively."""
    if expression.qualifier.approximate:
        return None
    first, last = expression.value.to_ordinal_range()
    if expression.qualifier is DateQualifier.BEFORE:
        # "before X" excludes X itself; the boundary belongs to the other side of the argument.
        return DateExtent(None, last - 1)
    if expression.qualifier is DateQualifier.AFTER:
        return DateExtent(first + 1, None)
    return DateExtent(first, last)


def _hull_of(left: DateExtent | None, right: DateExtent | None) -> DateExtent | None:
    """Combine two extents, skipping unknown ones instead of treating them as empty."""
    if left is None:
        return right
    if right is None:
        return left
    return left.hull(right)


def compare_dates(left: GenealogicalDate, right: GenealogicalDate) -> ComparisonResult:
    """Three-valued comparison (SPEC.md §4). Symmetric, and never a guess.

    Decides *only* what the pair makes decidable: conflicting when their extents cannot both contain
    one real date, consistent when they can, indeterminate whenever an extent is unknown or the two
    sides are written in different reckonings.

    Note that ``ABT 1884`` against itself is indeterminate, not consistent. Scribes writing "about"
    may have meant a six-month window and a twenty-year one; asserting agreement would import a
    tolerance neither record stated. Callers get the safe half of that: approximate dates never
    produce a conflict, so they can never knock a claim's ``consistency`` component down.
    """
    if isinstance(left, UnparsedDate) or isinstance(right, UnparsedDate):
        return ComparisonResult.INDETERMINATE

    left_calendars = calendars_of(left)
    right_calendars = calendars_of(right)
    if left_calendars and right_calendars and left_calendars.isdisjoint(right_calendars):
        # Comparing these needs a conversion nobody has cited for this record. See module docstring.
        return ComparisonResult.INDETERMINATE

    left_extent = extent_of(left)
    right_extent = extent_of(right)
    if left_extent is None or right_extent is None:
        return ComparisonResult.INDETERMINATE
    return (
        ComparisonResult.CONSISTENT
        if left_extent.overlaps(right_extent)
        else ComparisonResult.CONFLICTING
    )


def contains_year(expression: GenealogicalDate, year: int) -> TriState:
    """Does this date fall in ``year``? Answers UNKNOWN when it cannot say.

    Used by filters and gap reports ("ancestors born in the 1880s"). Answering NO for an approximate
    date would drop candidates a researcher should be shown, so silence stays silence.
    """
    extent = extent_of(expression)
    if extent is None:
        return TriState.UNKNOWN
    return extent.contains_year(year)


def anchor_of(expression: GenealogicalDate) -> CalendarDate | None:
    """Best single point for ordering and proximity, or ``None`` when there is none.

    **An ordering key, never a conclusion.** It must not be rendered as the event's date or written
    back to a record: periods and open ranges return their earliest consistent day, dual dates the
    new-style side, approximate dates the point the source gave. Consumers that need precision —
    scoring, proof arguments — have to handle the qualifier themselves.
    """
    if isinstance(expression, UnparsedDate):
        return None
    if isinstance(expression, QualifiedDate):
        return expression.value
    if isinstance(expression, DatePeriod):
        return expression.start
    if isinstance(expression, DualDate):
        return expression.second.value
    # DateRange guarantees at least one bound; whichever exists is the earliest consistent day.
    return expression.start if expression.start is not None else expression.end


_LAST_POSSIBLE_ORDINAL = date(_MAX_YEAR, 12, 31).toordinal()


def timeline_sort_key(expression: GenealogicalDate) -> tuple[int, int]:
    """Stable chronological sort key; undatable entries go last rather than to year 1."""
    anchor = anchor_of(expression)
    if anchor is None:
        return (1, _LAST_POSSIBLE_ORDINAL + 1)
    return (0, anchor.to_ordinal_range()[0])


__all__ = [
    "Calendar",
    "CalendarDate",
    "DateExtent",
    "DatePeriod",
    "DatePrecision",
    "DateQualifier",
    "DateRange",
    "DualDate",
    "GenealogicalDate",
    "QualifiedDate",
    "UnparsedDate",
    "anchor_of",
    "calendars_of",
    "compare_dates",
    "contains_year",
    "extent_of",
    "timeline_sort_key",
]
