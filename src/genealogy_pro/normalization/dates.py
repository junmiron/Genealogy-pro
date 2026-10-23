"""Genealogical date grammar: reading and writing dates the way records state them (SPEC.md §4).

The parser is forgiving about *input* and strict about *output*: anything it cannot read comes back
as :class:`~genealogy_pro.domain.dates.UnparsedDate` carrying the original string — never ``None``,
never a plausible-looking guess. The formatter emits canonical GEDCOM so that import → export →
import is stable (Task 1.6's byte-stability property).

Month spellings are data, not code: :class:`MonthVocabulary` ships with the languages of the target
regions and region packs (Task 1.8) extend it through ``parse_date(vocabulary=...)`` without any
change here — that is what makes "add Poland, no code changes" true for dates as well as records.

Deliberately *not* supported, each because supporting it would mean inventing something:

* Numeric dates such as ``3/1/1900`` — day-first or month-first depends on who wrote it.
* A month with a one- or two-digit year (``JAN 1``): the number could be the day or the year, so it
  stays unparsed. Years below 100 therefore do not round-trip through text when a month is named.
* A day and month with no year; a date without a year cannot be placed in a lifetime.
* Calendar conversion. Old-style and new-style assertions compare as indeterminate (see
  :func:`genealogy_pro.domain.dates.compare_dates`).
* Movable feasts ("San Juan", ``Easter``). The computus belongs to a region pack, not the engine.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Self

from genealogy_pro.domain.dates import (
    Calendar,
    CalendarDate,
    DatePeriod,
    DateQualifier,
    DateRange,
    DualDate,
    GenealogicalDate,
    QualifiedDate,
    UnparsedDate,
)
from genealogy_pro.normalization.text import canonical_token

# --------------------------------------------------------------------------- month vocabulary


@dataclass(frozen=True, slots=True)
class MonthVocabulary:
    """Folded month spelling → month number, plus the language lists it was built from.

    Frozen and passed explicitly rather than mutated globally: two records in one import can be in
    different languages, and a pack must never change how another pack's records read.
    """

    tokens: Mapping[str, int]
    language_names: Mapping[str, tuple[tuple[str, ...], ...]]

    @classmethod
    def from_language_name_lists(cls, name_lists: Mapping[str, Sequence[Sequence[str]]]) -> Self:
        """Build a vocabulary from ``{language: (12 tuples of accepted spellings)}``.

        Raises:
            ValueError: a language without exactly 12 month groups, or one spelling that two
                languages claim for different months. An ambiguous token would mis-date records
                silently, which is the worst failure this module could have.
        """
        tokens: dict[str, int] = {}
        languages: dict[str, tuple[tuple[str, ...], ...]] = {}
        for language, months in name_lists.items():
            if len(months) != 12:
                raise ValueError(f"language {language!r} must list 12 months, got {len(months)}")
            groups: list[tuple[str, ...]] = []
            for number, spellings in enumerate(months, start=1):
                forms = tuple(spellings)
                if not forms:
                    raise ValueError(f"language {language!r} month {number} has no spelling")
                groups.append(forms)
                _add_tokens(tokens, forms, number, ambiguous_context=f"in language {language!r}")
            languages[language] = tuple(groups)
        return cls(tokens=tokens, language_names=languages)

    def extended_with(self, extra: Mapping[int, Sequence[str]]) -> MonthVocabulary:
        """Return a copy with more spellings accepted; the receiver is untouched.

        This is the seam region packs use. Conflicts are refused rather than last-write-wins.
        """
        merged = dict(self.tokens)
        for number, spellings in extra.items():
            if not 1 <= number <= 12:
                raise ValueError(f"month number must be 1-12, got {number}")
            _add_tokens(merged, tuple(spellings), number, ambiguous_context="in the extension")
        return MonthVocabulary(tokens=merged, language_names=self.language_names)

    def lookup(self, token: str) -> int | None:
        """Month number for an already-canonicalised token."""
        return self.tokens.get(token)


def _add_tokens(
    tokens: dict[str, int], spellings: tuple[str, ...], month: int, *, ambiguous_context: str
) -> None:
    for spelling in spellings:
        key = canonical_token(spelling)
        if not key:
            raise ValueError("month spellings must not be blank")
        existing = tokens.get(key)
        if existing is not None and existing != month:
            raise ValueError(
                f"month token {key!r} is ambiguous: it already means month {existing}, "
                f"not {month} {ambiguous_context}"
            )
        tokens[key] = month


#: Full names, the case forms records actually use (Spanish/Galician/Polish/Latin write months in
#: the genitive), and the abbreviations archives catalogue by. Accents are folded on both sides, so
#: one spelling per form is enough.
_MONTH_NAME_LISTS: dict[str, tuple[tuple[str, ...], ...]] = {
    "en": (
        ("january", "jan"),
        ("february", "feb"),
        ("march", "mar"),
        ("april", "apr"),
        ("may",),
        ("june", "jun"),
        ("july", "jul"),
        ("august", "aug"),
        ("september", "sept", "sep"),
        ("october", "oct"),
        ("november", "nov"),
        ("december", "dec"),
    ),
    "es": (
        ("enero", "ene"),
        ("febrero", "feb"),
        ("marzo", "mar"),
        ("abril", "abr"),
        ("mayo", "may"),
        ("junio", "jun"),
        ("julio", "jul"),
        ("agosto", "ago"),
        ("septiembre", "setiembre", "set", "sep"),
        ("octubre", "oct"),
        ("noviembre", "nov"),
        ("diciembre", "dic"),
    ),
    "gl": (
        ("xaneiro", "xan"),
        ("febreiro", "feb"),
        ("marzo", "mar"),
        ("abril", "abr"),
        ("maio", "mai"),
        ("xuño", "xun"),
        ("xullo", "xul"),
        ("agosto", "ago"),
        ("setembro", "set", "sep"),
        ("outubro", "out"),
        ("novembro", "nov"),
        ("decembro", "dec"),
    ),
    # Parish registers are frequently Latin, and in the genitive: "die 5 martii 1700".
    "la": (
        ("januarius", "januarii", "jan"),
        ("februarius", "februarii", "feb"),
        ("martius", "martii", "mar"),
        ("aprilis", "apr"),
        ("maius", "majus", "mai"),
        ("junius", "junii", "jun"),
        ("julius", "julii", "jul"),
        ("augustus", "augusti", "aug"),
        ("september", "septembris", "sept"),
        ("october", "octobris", "oct"),
        ("november", "novembris", "nov"),
        ("december", "decembris", "dec"),
    ),
    "pl": (
        ("stycznia", "styczeń", "sty"),
        ("lutego", "luty", "lut"),
        ("marca", "marzec", "mar"),
        ("kwietnia", "kwiecień", "kwi"),
        ("maja", "maj", "maja"),
        ("czerwca", "czerwiec", "cze"),
        ("lipca", "lipiec", "lip"),
        ("sierpnia", "sierpień", "sie"),
        ("września", "wrzesień", "wrz"),
        ("października", "październik", "paź"),
        ("listopada", "listopad", "lis"),
        ("grudnia", "grudzień", "gru"),
    ),
    "it": (
        ("gennaio", "gen"),
        ("febbraio", "feb"),
        ("marzo", "mar"),
        ("aprile", "apr"),
        ("maggio", "mag"),
        ("giugno", "giu"),
        ("luglio", "lug"),
        ("agosto", "ago"),
        ("settembre", "set"),
        ("ottobre", "ott"),
        ("novembre", "nov"),
        ("dicembre", "dic"),
    ),
    "fr": (
        ("janvier", "janv", "jan"),
        ("février", "fevr", "fev"),
        ("mars", "mar"),
        ("avril", "avr"),
        ("mai",),
        ("juin", "jun"),
        ("juillet", "juil", "jul"),
        ("août", "aou"),
        ("septembre", "sept"),
        ("octobre", "oct"),
        ("novembre", "nov"),
        ("décembre", "dic"),
    ),
    "de": (
        ("januar", "jan"),
        ("februar", "feb"),
        ("märz", "mar"),
        ("april", "apr"),
        ("mai",),
        ("juni", "jun"),
        ("juli", "jul"),
        ("august", "aug"),
        ("september", "sept"),
        ("oktober", "oct"),
        ("november", "nov"),
        ("dezember", "dez"),
    ),
}

DEFAULT_MONTH_VOCABULARY = MonthVocabulary.from_language_name_lists(_MONTH_NAME_LISTS)

# --------------------------------------------------------------------------- keyword tables

_ESCAPE_PREFIX = "@#D"

_CALENDAR_BY_TOKEN: Mapping[str, Calendar] = {
    "gregorian": Calendar.GREGORIAN,
    "julian": Calendar.JULIAN,
}

#: Recognised but out of scope; named so the repair report can say why rather than "unparsed".
_UNSUPPORTED_CALENDARS = frozenset({"hebrew", "french", "french r", "roman"})

_QUALIFIER_BY_TOKEN: Mapping[str, DateQualifier] = {
    "abt": DateQualifier.ABOUT,
    "about": DateQualifier.ABOUT,
    "circa": DateQualifier.ABOUT,
    "ca": DateQualifier.ABOUT,
    "h": DateQualifier.ABOUT,  # "h. 1884" — how Spanish civil records write "hacia"
    "hacia": DateQualifier.ABOUT,
    "cerca": DateQualifier.ABOUT,
    "est": DateQualifier.ESTIMATED,
    "estimated": DateQualifier.ESTIMATED,
    "calculado": DateQualifier.CALCULATED,
    "calculada": DateQualifier.CALCULATED,
    "calculated": DateQualifier.CALCULATED,
    "cal": DateQualifier.CALCULATED,
    "int": DateQualifier.INTEREST,
    "bef": DateQualifier.BEFORE,
    "before": DateQualifier.BEFORE,
    "antes": DateQualifier.BEFORE,
    "aft": DateQualifier.AFTER,
    "after": DateQualifier.AFTER,
    "despues": DateQualifier.AFTER,
}

_BETWEEN_LEADS = frozenset({"bet", "between", "entre"})
_AND_TOKENS = frozenset({"and", "y", "e", "et"})
_FROM_LEADS = frozenset({"from", "desde", "dende"})
_TO_TOKENS = frozenset({"to", "hasta", "al", "until", "till"})

#: Words that carry no date information between a qualifier and the date, or inside a phrase such as
#: "el 12 de marzo de 1884". Only these exact function words are skipped; another unrecognised word
#: fails the parse, so prose is never quietly swallowed.
_CONNECTIVE_TOKENS = frozenset(
    {
        "de",
        "del",
        "el",
        "la",
        "los",
        "las",
        "un",
        "una",
        "en",
        "a",
        "the",
        "of",
        "from",
        "den",
        "anno",
        "ano",
        "an",
    }
)

_CANONICAL_MONTHS = (
    "JAN",
    "FEB",
    "MAR",
    "APR",
    "MAY",
    "JUN",
    "JUL",
    "AUG",
    "SEP",
    "OCT",
    "NOV",
    "DEC",
)

# Numerals are matched as ASCII on purpose. ``\d`` also matches Unicode digits whose ``int()``
# conversion differs or fails outright ('²' is a digit but not an int), and no Galician, Spanish or
# Polish record uses another numeral system — that comes back unparsed rather than mis-read.
_ISO_DATE = re.compile(r"^([0-9]{3,4})(?:-([0-9]{1,2}))?(?:-([0-9]{1,2}))?$")
_NUMERIC_WITH_SEPARATORS = re.compile(r"^[0-9]{1,4}[/.][0-9]{1,2}([/.][0-9]{1,4})?$")
_ORDINAL_TOKEN = re.compile(r"^([0-9]{1,3})(?:º|ª|°|o|a|er|e|nd)$")


# --------------------------------------------------------------------------- public API


def parse_date(
    text: str, *, vocabulary: MonthVocabulary = DEFAULT_MONTH_VOCABULARY
) -> GenealogicalDate:
    """Read one date string. Never raises; never invents a component it was not given.

    Unreadable input returns :class:`UnparsedDate` with the original text and a reason, so an import
    can list what needs a human instead of dropping rows.
    """
    raw = text.strip()
    if not raw:
        return UnparsedDate(raw=raw, reason="empty date")

    body, phrase = _split_trailing_phrase(raw)
    parsed, reason = _parse_expression(body, vocabulary=vocabulary)
    if parsed is None:
        # The phrase stays inside `raw`: an unreadable date with a note must still show both.
        return UnparsedDate(raw=raw, reason=reason)
    if phrase is not None and isinstance(parsed, QualifiedDate | DatePeriod | DateRange | DualDate):
        return dataclasses.replace(parsed, phrase=phrase)
    return parsed


def format_date(expression: GenealogicalDate) -> str:
    """Canonical GEDCOM text for a value. Round-trips through :func:`parse_date` unchanged."""
    if isinstance(expression, UnparsedDate):
        return expression.raw
    if isinstance(expression, QualifiedDate):
        return _with_phrase(_format_qualified(expression), expression.phrase)
    if isinstance(expression, DatePeriod):
        start = _format_qualified(QualifiedDate(expression.start))
        end = _format_qualified(QualifiedDate(expression.end))
        return _with_phrase(f"BET {start} AND {end}", expression.phrase)
    if isinstance(expression, DateRange):
        return _with_phrase(_format_range(expression), expression.phrase)
    first = _format_qualified(expression.first)
    second = _format_qualified(expression.second)
    return _with_phrase(f"{first}/{second}", expression.phrase)


# --------------------------------------------------------------------------- splitting helpers


def _split_trailing_phrase(raw: str) -> tuple[str, str | None]:
    """Peel a trailing parenthetical (GEDCOM's ``DATE ... (<phrase>)``) off the date itself."""
    if not raw.endswith(")"):
        return raw, None
    open_index = raw.rfind("(")
    if open_index <= 0:
        return raw, None
    body = raw[:open_index].strip()
    phrase = raw[open_index + 1 : -1].strip()
    if not body or not phrase:
        return raw, None
    return body, phrase


def _split_outside_escapes(text: str) -> list[str]:
    """Split on ``/`` outside calendar escapes, so an escaped pair still reads as two parts."""
    parts: list[str] = []
    current: list[str] = []
    depth = 0
    index = 0
    while index < len(text):
        if text.startswith(_ESCAPE_PREFIX, index):
            depth += 1
            current.append(_ESCAPE_PREFIX)
            index += len(_ESCAPE_PREFIX)
            continue
        character = text[index]
        if character == "@" and depth > 0:
            depth -= 1
        elif character == "/" and depth == 0:
            parts.append("".join(current))
            current = []
            index += 1
            continue
        current.append(character)
        index += 1
    parts.append("".join(current))
    return parts


def _tokenize(text: str) -> list[str]:
    """Fold, lower-case and strip record punctuation from each token.

    ``"el 4º de julio de 1902"`` and ``"March 3, 1884."`` both reduce to comparable tokens; the raw
    string is retained separately by :class:`UnparsedDate` whenever this loses a reader's meaning.
    """
    tokens: list[str] = []
    for chunk in text.split():
        token = canonical_token(chunk).strip(".,;:!?" + "\u00a1\u00bf")
        if token:
            tokens.append(token)
    return tokens


# --------------------------------------------------------------------------- expression parsing

type _ParseResult = tuple[GenealogicalDate | None, str]


def _parse_expression(body: str, *, vocabulary: MonthVocabulary) -> _ParseResult:
    parts = [part.strip() for part in _split_outside_escapes(body)]
    if len(parts) == 2 and all(parts):
        dual, dual_reason = _parse_dual(parts, vocabulary=vocabulary)
        if dual is not None:
            return dual, ""
        single, single_reason = _parse_single(body, vocabulary=vocabulary)
        # The slash-specific reason explains more than a generic one about the whole string: it says
        # why the two halves were rejected as a pair, which is what a repair report needs.
        if single is None and dual_reason:
            return None, dual_reason
        return single, single_reason
    return _parse_single(body, vocabulary=vocabulary)


def _parse_dual(parts: list[str], *, vocabulary: MonthVocabulary) -> _ParseResult:
    first, first_reason = _parse_single(parts[0], vocabulary=vocabulary)
    second, second_reason = _parse_single(parts[1], vocabulary=vocabulary)
    if isinstance(first, QualifiedDate):
        # Shorthand is tried first: a bare "25" would otherwise parse happily as the year AD 25.
        expanded = _expand_second_year(parts[1].strip(), first)
        if expanded is not None:
            return DualDate(first=first, second=expanded), ""
    if isinstance(first, QualifiedDate) and isinstance(second, QualifiedDate):
        try:
            return DualDate(first=first, second=second), ""
        except ValueError as error:  # e.g. "1624/99": two years, not one date written twice
            return None, str(error)
    reason = first_reason or second_reason or "neither side of '/' is a date"
    return None, reason


def _expand_second_year(text: str, first: QualifiedDate) -> QualifiedDate | None:
    """Expand ``1624/25`` — the new-style year written without its century.

    Dual dating exists because parishes disagreed about when the year began, so the two writings of
    one entry differ by exactly one year; anything else is left unparsed rather than stretched into
    a dual date. Month and day carry over from the old-style side, which is what the shorthand
    means (``12 MAR 1624/5`` is 12 March 1625 new style).
    """
    if len(text) > 2 or not (text.isascii() and text.isdigit()):
        # isdigit() accepts glyphs that int() rejects ('²'), so ASCII is checked first.
        return None
    century = first.value.year - (first.value.year % 100)
    candidate = century + int(text)
    if candidate <= first.value.year:
        candidate += 100
    if candidate - first.value.year != 1:
        return None
    try:
        return QualifiedDate(
            CalendarDate(
                year=candidate,
                month=first.value.month,
                day=first.value.day,
                calendar=first.value.calendar,
            )
        )
    except ValueError:
        return None


def _parse_single(text: str, *, vocabulary: MonthVocabulary) -> _ParseResult:
    """Parse one date expression with no top-level ``/``: escape, keyword, then the date."""
    calendar, stripped, reason = _strip_calendar_escape(text.strip())
    if calendar is None:  # an escape we refuse to interpret; never fall back to a guess
        return None, reason

    tokens = _tokenize(stripped)
    if not tokens:
        return None, "no date words recognised"

    compound, compound_reason = _parse_compound(tokens, vocabulary=vocabulary, calendar=calendar)
    if compound is not None or compound_reason:
        return compound, compound_reason

    qualifier, remaining = _pop_qualifier(tokens)
    date_value, date_reason = _parse_date_parts(remaining, vocabulary=vocabulary, calendar=calendar)
    if date_value is None:
        return None, date_reason
    return QualifiedDate(value=date_value, qualifier=qualifier), ""


def _strip_calendar_escape(text: str) -> tuple[Calendar | None, str, str]:
    """Handle ``@#D<calendar> <date>@`` and bare ``@#D<date>@``, returning calendar and inner text.

    A bare escape keeps Gregorian: that is what producers that emit ``@#D`` without a name mean, and
    inventing no calendar at all would leave the date unusable. An *unrecognised* calendar name is
    refused instead — misreading a Hebrew date as Gregorian would be a silent fabrication.
    """
    if not text.startswith(_ESCAPE_PREFIX):
        return Calendar.GREGORIAN, text, ""
    close = text.rfind("@")
    if close < len(_ESCAPE_PREFIX):
        return None, "", "unterminated calendar escape"
    inner = text[len(_ESCAPE_PREFIX) : close].strip()
    trailing = text[close + 1 :].strip()
    if not inner:
        return None, "", "empty calendar escape"
    head, _, rest = inner.partition(" ")
    token = canonical_token(head)
    if token in _UNSUPPORTED_CALENDARS:
        return None, "", f"unsupported calendar {token!r}: no conversion is defined for it"
    known = _CALENDAR_BY_TOKEN.get(token)
    if known is not None:
        inner = rest.strip()
    else:
        known = Calendar.GREGORIAN
    combined = f"{inner} {trailing}".strip()
    return known, combined, ""


def _parse_compound(
    tokens: list[str], *, vocabulary: MonthVocabulary, calendar: Calendar
) -> _ParseResult:
    """``BET a AND b``, ``FROM a [TO b]`` and a leading ``TO b``."""
    lead = tokens[0]
    if lead in _BETWEEN_LEADS:
        return _parse_between(tokens[1:], vocabulary=vocabulary, calendar=calendar)
    if lead in _FROM_LEADS:
        return _parse_from(tokens[1:], vocabulary=vocabulary, calendar=calendar)
    if lead in _TO_TOKENS:
        end, reason = _parse_date_parts(tokens[1:], vocabulary=vocabulary, calendar=calendar)
        if end is None:
            return None, f"range has no usable end date ({reason})"
        return DateRange(start=None, end=end), ""
    return None, ""


def _parse_between(
    tokens: list[str], *, vocabulary: MonthVocabulary, calendar: Calendar
) -> _ParseResult:
    for index, token in enumerate(tokens):
        if token not in _AND_TOKENS or index == 0:
            continue
        start, start_reason = _parse_date_parts(
            tokens[:index], vocabulary=vocabulary, calendar=calendar
        )
        end, end_reason = _parse_date_parts(
            tokens[index + 1 :], vocabulary=vocabulary, calendar=calendar
        )
        if start is None or end is None:
            return None, f"incomplete between-and period ({start_reason or end_reason})"
        try:
            return DatePeriod(start=start, end=end), ""
        except (
            ValueError
        ) as error:  # reversed bounds: report, never silently swap the record's order
            return None, str(error)
    return None, "between … and is missing its second date"


def _parse_from(
    tokens: list[str], *, vocabulary: MonthVocabulary, calendar: Calendar
) -> _ParseResult:
    for index, token in enumerate(tokens):
        if token not in _TO_TOKENS or index == 0:
            continue
        start, start_reason = _parse_date_parts(
            tokens[:index], vocabulary=vocabulary, calendar=calendar
        )
        end, end_reason = _parse_date_parts(
            tokens[index + 1 :], vocabulary=vocabulary, calendar=calendar
        )
        if start is None or end is None:
            return None, f"incomplete from-to range ({start_reason or end_reason})"
        try:
            return DateRange(start=start, end=end), ""
        except ValueError as error:
            return None, str(error)
    start, start_reason = _parse_date_parts(tokens, vocabulary=vocabulary, calendar=calendar)
    if start is None:
        return None, f"range has no usable start date ({start_reason})"
    return DateRange(start=start, end=None), ""


def _pop_qualifier(tokens: list[str]) -> tuple[DateQualifier, list[str]]:
    """Take a leading qualifier keyword plus any function words glued to it."""
    qualifier = _QUALIFIER_BY_TOKEN.get(tokens[0])
    if qualifier is None:
        return DateQualifier.EXACT, tokens
    remaining = tokens[1:]
    while remaining and remaining[0] in _CONNECTIVE_TOKENS:
        remaining = remaining[1:]
    return qualifier, remaining


# --------------------------------------------------------------------------- single-date parsing


def _parse_date_parts(
    tokens: list[str], *, vocabulary: MonthVocabulary, calendar: Calendar
) -> tuple[CalendarDate | None, str]:
    """Resolve day/month/year from tokens without trusting their order.

    Order is not evidence — ``March 3, 1884`` and ``3 March 1884`` are the same statement, and
    records mix them freely. What *is* evidence is magnitude: a number over 31 cannot be a day of a
    month.
    """
    if len(tokens) == 1:
        single, reason = _parse_one_token(tokens[0], calendar=calendar)
        if single is not None or reason:
            return single, reason

    month, numbers, reason = _collect_month_and_numbers(tokens, vocabulary=vocabulary)
    if reason:
        return None, reason
    return _build_from_parts(month, numbers, calendar=calendar)


def _parse_one_token(token: str, *, calendar: Calendar) -> tuple[CalendarDate | None, str]:
    """A lone token is ISO, an ambiguous numeric scribble, or a bare year."""
    if _NUMERIC_WITH_SEPARATORS.match(token):
        # 3/1/1900 is 3 January or 1 March depending on who wrote it. Choosing would be a guess.
        return None, (
            "ambiguous numeric date: day/month order is not recorded, "
            "so reading it would be a guess"
        )
    iso = _ISO_DATE.match(token)
    if iso is not None:
        return _build_iso(iso, calendar=calendar)
    number = _number_of(token)
    if number is None:
        return None, ""  # not numeric at all: let the caller try it as a month name
    try:
        return CalendarDate(year=number, calendar=calendar), ""
    except ValueError as error:
        return None, str(error)


def _collect_month_and_numbers(
    tokens: list[str], *, vocabulary: MonthVocabulary
) -> tuple[int | None, list[int], str]:
    """Split tokens into one month name, the numbers, and connective words to ignore.

    Anything outside those three categories fails the parse. Prose is never quietly swallowed: a
    word we do not understand means the whole date goes to the repair report.
    """
    month: int | None = None
    numbers: list[int] = []
    for token in tokens:
        looked_up = vocabulary.lookup(token)
        if looked_up is not None:
            if month is not None and month != looked_up:
                return None, [], f"two different months are named ({month} and {looked_up})"
            month = looked_up
        elif (number := _number_of(token)) is not None:
            numbers.append(number)
        elif token not in _CONNECTIVE_TOKENS:
            return None, [], f"unrecognised date word {token!r}"
    return month, numbers, ""


def _build_from_parts(
    month: int | None, numbers: list[int], *, calendar: Calendar
) -> tuple[CalendarDate | None, str]:
    """Decide which number is the year and which is the day, then build the value."""
    if month is None and len(numbers) == 1:
        # A lone number is a year whatever its magnitude (GEDCOM's rule). With a month present the
        # same number could be a day, which is why "MAR 4" stays unparsed rather than guessed.
        return _build(year=numbers[0], month=None, day=None, calendar=calendar)

    years = [number for number in numbers if number >= 100]
    days = [number for number in numbers if number < 100]
    if len(years) > 1:
        return None, f"more than one year is stated: {numbers}"
    if len(days) > 1:
        return None, f"more than one day of the month is stated: {numbers}"
    if not years:
        return None, "no year given; a date without a year cannot be placed in a lifetime"
    return _build(
        year=years[0],
        month=month,
        day=days[0] if days else None,
        calendar=calendar,
    )


def _build_iso(iso: re.Match[str], *, calendar: Calendar) -> tuple[CalendarDate | None, str]:
    year_text, month_text, day_text = iso.group(1), iso.group(2), iso.group(3)
    return _build(
        year=int(year_text),
        month=int(month_text) if month_text else None,
        day=int(day_text) if day_text else None,
        calendar=calendar,
    )


def _build(
    *, year: int, month: int | None, day: int | None, calendar: Calendar
) -> tuple[CalendarDate | None, str]:
    """Construct a date; an impossible one becomes a repair reason instead of a crash."""
    try:
        return CalendarDate(year=year, month=month, day=day, calendar=calendar), ""
    except ValueError as error:
        return None, str(error)


def _number_of(token: str) -> int | None:
    """Integer value of a plain or ordinal token (``4``, ``4º``, ``3er``, ``2e``).

    Ordinal markers are worth handling: Spanish and Galician records and notes write "4º de marzo",
    French "2e mai", German "3. Januar" (the dot is already stripped by the tokenizer).
    """
    if token.isascii() and token.isdigit():
        return int(token)
    ordinal = _ORDINAL_TOKEN.match(token)
    return int(ordinal.group(1)) if ordinal else None


# --------------------------------------------------------------------------- formatting helpers


def _format_calendar_date(value: CalendarDate) -> str:
    if value.day is not None and value.month is not None:
        return f"{value.day} {_CANONICAL_MONTHS[value.month - 1]} {value.year}"
    if value.month is not None:
        return f"{_CANONICAL_MONTHS[value.month - 1]} {value.year}"
    return str(value.year)


def _format_qualified(expression: QualifiedDate, *, mark_calendar: bool = True) -> str:
    text = _format_calendar_date(expression.value)
    token = expression.qualifier.gedcom_token
    if token:
        text = f"{token} {text}"
    if mark_calendar and expression.value.calendar is Calendar.JULIAN:
        # Only old style gets an escape: writing @#DGREGORIAN on every date would churn the user's
        # file on export without saying anything new.
        return f"{_ESCAPE_PREFIX}{expression.value.calendar.value.upper()} {text}@"
    return text


def _format_range(expression: DateRange) -> str:
    if expression.start is not None and expression.end is not None:
        start = _format_qualified(QualifiedDate(expression.start))
        end = _format_qualified(QualifiedDate(expression.end))
        return f"FROM {start} TO {end}"
    if expression.start is not None:
        return f"FROM {_format_qualified(QualifiedDate(expression.start))}"
    assert expression.end is not None  # guaranteed by DateRange's invariants
    return f"TO {_format_qualified(QualifiedDate(expression.end))}"


def _with_phrase(text: str, phrase: str | None) -> str:
    return f"{text} ({phrase})" if phrase else text
