"""Byte-stable re-emission of a parsed GEDCOM file (mapping doc, section 10).

The parse keeps every line verbatim and the tokenizer keeps the envelope -- BOM, line ending, blank
line positions, final terminator -- so serializing a parse reproduces the source bytes. That is the
property the round-trip contract rests on: a MyHeritage export imported and exported again is the
same file, unknown vendor tags included.
"""

from __future__ import annotations

from typing import Final, Literal

from genealogy_pro.gedcom.parse.model import ParsedGedcom

LineEnding = Literal["\r\n", "\n", "\r"]

_UTF8_BOM: Final[bytes] = b"\xef\xbb\xbf"
_SOURCE_ENDINGS: Final[dict[str, LineEnding]] = {"crlf": "\r\n", "lf": "\n", "cr": "\r"}
_DEFAULT_ENDING: Final[LineEnding] = "\r\n"


def serialize(
    parsed: ParsedGedcom, *, bom: bool | None = None, newline: LineEnding | None = None
) -> bytes:
    """Render a parse back to GEDCOM bytes.

    The envelope follows the source: a BOM when the input had one, the line ending the input used,
    blank lines in place and the same final terminator. ``bom`` and ``newline`` override that when a
    file is written for a consumer that expects one shape.

    Two losses, both already visible in the repair report: a malformed line has no model entry and
    is not re-emitted, and a file whose endings were mixed comes out with a single ending (CRLF
    unless ``newline`` says otherwise), since one line ending per file is all GEDCOM allows.
    """
    ending: LineEnding = (
        newline
        if newline is not None
        else _SOURCE_ENDINGS.get(parsed.line_endings, _DEFAULT_ENDING)
    )
    rendered = {line.line_no: line.render() for line in parsed.all_lines}
    positions = sorted((*rendered, *parsed.blank_lines))
    parts = [rendered.get(number, "") for number in positions]

    text = ending.join(parts)
    if parts and parsed.final_newline:
        text += ending

    data = text.encode("utf-8")
    with_bom = parsed.bom_present if bom is None else bom
    return _UTF8_BOM + data if with_bom else data
