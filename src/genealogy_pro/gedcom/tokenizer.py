"""Tokenizer for GEDCOM 5.5.1 files: raw bytes to a verbatim line model plus findings.

The tokenizer is deliberately dumb about content: it splits, classifies and preserves. It never
interprets tags or values (that is the parser's job) and it never raises on malformed input --
problems become :class:`Finding` objects so one bad file can always produce a repair report.

Losslessness contract (mapping doc, section 10): every well-formed line re-renders to its exact
source text via :meth:`GedcomLine.render`, which is what makes the byte-stable serializer possible.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from genealogy_pro.gedcom.escape import unescape_value
from genealogy_pro.gedcom.repair import Finding, FindingCode, FindingSeverity

_UTF8_BOM: Final[bytes] = b"\xef\xbb\xbf"

# One GEDCOM line: level, optional record pointer, tag, then the value tail verbatim. The tail
# keeps its separating space so rendering can reproduce the source byte for byte; a line with no
# value part simply has an empty tail (tag-plus-trailing-space lines still match).
_LINE_RE: Final[re.Pattern[str]] = re.compile(
    r"^(?P<level>\d+) "
    r"(?:(?P<pointer>@[^@\s]+@) )?"
    r"(?P<tag>[A-Za-z0-9_]+)"
    r"(?P<value_tail>.*)$"
)

_CRLF_RE: Final[re.Pattern[str]] = re.compile(r"\r\n")
_LF_ONLY_RE: Final[re.Pattern[str]] = re.compile(r"(?<!\r)\n")
_CR_ONLY_RE: Final[re.Pattern[str]] = re.compile(r"\r(?!\n)")
_SPLIT_RE: Final[re.Pattern[str]] = re.compile(r"\r\n|\n|\r")


@dataclass(frozen=True, slots=True)
class GedcomLine:
    """One well-formed GEDCOM line as the tokenizer sees it."""

    level: int
    tag: str
    pointer: str | None = None
    value_tail: str = ""
    line_no: int = 0

    @property
    def value(self) -> str | None:
        """The value part of this line, with GEDCOM's special characters decoded.

        The single separating space is not included; any further spaces belong to the value and are
        preserved (GEDCOM's own rule). A lone trailing space after the tag counts as no value at
        all -- it is whitespace noise, not an empty value. `_X_`, `&#` and `&/` are read back as the
        newline, `@` and `/` they stand for (5.5.1 §1.6), because an export that writes them has to
        be readable by the same tool that wrote it; `render()` still reproduces the source text.
        """
        if len(self.value_tail) < 2 or self.value_tail[0] != " ":
            return None
        return unescape_value(self.value_tail[1:])

    def render(self) -> str:
        """Reconstruct this line's exact source text (the lossless round-trip)."""
        prefix = f"{self.level} "
        if self.pointer is not None:
            prefix += f"{self.pointer} "
        return prefix + self.tag + self.value_tail


@dataclass(frozen=True, slots=True)
class TokenizedFile:
    """The tokenizer's complete output for one file."""

    lines: tuple[GedcomLine, ...] = ()
    findings: tuple[Finding, ...] = ()
    bom_present: bool = False
    line_endings: str = ""  # "crlf" | "lf" | "cr" | "mixed"; "" when no terminator is present
    blank_line_count: int = 0
    blank_lines: tuple[int, ...] = ()  # line numbers of the blank lines, for the serializer
    final_newline: bool = False  # whether the source ended with a terminator


def tokenize(data: bytes) -> TokenizedFile:
    """Tokenize raw GEDCOM file bytes into a verbatim line model.

    Never raises on malformed input: every problem becomes a finding in the result. Decoding is
    strict UTF-8 -- ANSEL is never assumed, so an undecodable file yields one ENCODING_ISSUE error
    and zero lines instead of a crash.
    """
    bom_present = data.startswith(_UTF8_BOM)
    payload = data[len(_UTF8_BOM) :] if bom_present else data

    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        finding = Finding(
            code=FindingCode.ENCODING_ISSUE,
            severity=FindingSeverity.ERROR,
            message="file is not valid UTF-8; GEDCOM 5.5.1 requires UTF-8",
            detail=str(exc),
        )
        return TokenizedFile(findings=(finding,), bom_present=bom_present)

    if text == "":
        return TokenizedFile(bom_present=bom_present)

    crlf = len(_CRLF_RE.findall(text))
    lf_only = len(_LF_ONLY_RE.findall(text))
    cr_only = len(_CR_ONLY_RE.findall(text))
    if crlf and (lf_only or cr_only):
        line_endings = "mixed"
    elif crlf:
        line_endings = "crlf"
    elif lf_only:
        line_endings = "lf"
    elif cr_only:
        line_endings = "cr"
    else:  # non-empty text without any terminator (a single unterminated line)
        line_endings = ""

    segments = _SPLIT_RE.split(text)
    if segments and segments[-1] == "":
        segments.pop()  # a trailing terminator ends the last line; it is not a blank one

    lines: list[GedcomLine] = []
    findings: list[Finding] = []
    blank_lines: list[int] = []
    prev_level: int | None = None

    for line_no, raw in enumerate(segments, start=1):
        if not raw.strip():
            blank_lines.append(line_no)
            continue
        match = _LINE_RE.match(raw)
        if match is None:
            findings.append(
                Finding(
                    code=FindingCode.MALFORMED_LINE,
                    severity=FindingSeverity.ERROR,
                    message="line does not match the GEDCOM line grammar",
                    line_no=line_no,
                    detail=raw,
                )
            )
            continue
        level = int(match["level"])
        if prev_level is not None and level > prev_level + 1:
            findings.append(
                Finding(
                    code=FindingCode.LEVEL_JUMP,
                    severity=FindingSeverity.WARNING,
                    message=f"level jumps from {prev_level} to {level}",
                    line_no=line_no,
                )
            )
        lines.append(
            GedcomLine(
                level=level,
                tag=match["tag"],
                pointer=match["pointer"],
                value_tail=match["value_tail"],
                line_no=line_no,
            )
        )
        prev_level = level

    return TokenizedFile(
        lines=tuple(lines),
        findings=tuple(findings),
        bom_present=bom_present,
        line_endings=line_endings,
        blank_line_count=len(blank_lines),
        blank_lines=tuple(blank_lines),
        final_newline=text.endswith(("\n", "\r")),
    )
