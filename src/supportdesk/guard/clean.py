"""A cleaned copy of a text, used only to look for patterns (architecture 7.2, GAP-16).

Every cleaned character remembers where it came from, so a match is redacted in the
original and a quote still shows exactly what the person wrote.
"""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass

# `&amp;#8203;` is decoded too: exports are sometimes escaped twice.
_ENTITY = re.compile(r"&(?:amp;)*(?:#\d{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,30});")

# Letters from other alphabets that look the same as a Latin letter.
_LOOKALIKE = str.maketrans(
    "АВЕКМНОРСТУХІЈЅԚԜаеорсухіјѕԁԛԝһ" + "ΑΒΕΖΗΙΚΜΝΟΡΤΥΧοαν" + "ıɑɡ",
    "ABEKMHOPCTYXIJSQWaeopcyxijsdqwh" + "ABEZHIKMNOPTYXoav" + "iag",
)
_INVISIBLE = {0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x3164, 0xFFA0}


@dataclass(frozen=True)
class Cleaned:
    text: str
    spans: tuple[tuple[int, int], ...]  # for each cleaned character, its place in the original

    def original(self, start: int, end: int) -> tuple[int, int]:
        return self.spans[start][0], self.spans[end - 1][1]


def _drop(char: str) -> bool:
    code = ord(char)
    return (
        unicodedata.category(char) == "Cf"
        or code in _INVISIBLE
        or 0xFE00 <= code <= 0xFE0F  # variation selectors
        or 0x0300 <= code <= 0x036F  # marks placed over a letter or digit
        or 0x20D0 <= code <= 0x20FF  # the box around a keycap digit
        or (unicodedata.category(char) == "Cc" and char not in "\n\r\t")
    )


def _plain(char: str) -> str:
    out = []
    for c in unicodedata.normalize("NFKC", char):
        if _drop(c):
            continue
        digit = unicodedata.decimal(c, None)
        if digit is not None:
            out.append(str(digit))
        elif unicodedata.category(c) == "Pd" or c == "\u2212":
            out.append("-")
        elif unicodedata.category(c) == "Zs" or c == "\u2800":
            out.append(" ")
        else:
            out.append(c.translate(_LOOKALIKE))
    return "".join(out)


def clean(text: str) -> Cleaned:
    if text.isascii() and "&" not in text and text.isprintable():  # most messages
        return Cleaned(text, tuple((i, i + 1) for i in range(len(text))))
    chars: list[str] = []
    spans: list[tuple[int, int]] = []

    def add(source: str, start: int, end: int) -> None:
        for c in source:
            for plain in _plain(c):
                chars.append(plain)
                spans.append((start, end))

    cursor = 0
    for match in _ENTITY.finditer(text):
        decoded, before = match.group(), ""
        while decoded != before:
            before, decoded = decoded, html.unescape(decoded)
        if decoded == match.group():
            continue
        for i in range(cursor, match.start()):
            add(text[i], i, i + 1)
        add(decoded, *match.span())
        cursor = match.end()
    for i in range(cursor, len(text)):
        add(text[i], i, i + 1)
    return Cleaned("".join(chars), tuple(spans))
