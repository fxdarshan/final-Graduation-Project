"""Personal data patterns, merged from BoloSIP and Pulse (architecture 7.2).

Patterns run on the cleaned copy from clean.py. A hit holds a kind and a position in the
original text, never the matched text, so hits are safe to log.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from supportdesk.guard.clean import clean
from supportdesk.guard.names import cued_names, likely_names
from supportdesk.guard.safetext import _KEY, SafeText

REDACTED = "[redacted]"
# Raise this when a pattern changes: stored text is then scanned again at the next start (PRV-18).
PATTERN_VERSION = 1

_I = re.IGNORECASE
_S = r"(?<![A-Za-z0-9])"  # not inside a longer word, hash or code
_E = r"(?![A-Za-z0-9])"


@dataclass(frozen=True)
class Hit:
    """One match: its kind and position. Never holds the matched text."""

    kind: str
    start: int
    end: int


# --- what is not personal data ------------------------------------------------------------------

_AMOUNT = re.compile(
    r"(?:₹|\b(?:rs|inr|rupees?)\b\.?)\s*\d[\d,]*(?:\.\d+)?"
    r"|(?<![\d.])\d[\d,]*(?:\.\d+)?\s*(?:/-|%|(?:rs|rupees?|inr|rupaye|rupay|paise|paisa|shares?|units?|qty"
    r"|quantity|lots?|days?|times|lakhs?|lacs?|crores?|cr|points?|percent)\b)",
    _I,
)
_PUBLIC = re.compile(
    r"\bIN[EF][0-9A-Z]{9}\b"  # ISINs of shares and schemes
    r"|(?<!\d)1[ -]?8[06]0[\s-]?\d{2,4}[\s-]?\d{3,4}(?:[\s-]?\d{1,4})?(?!\d)"  # toll-free
    r"|\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b|\b[0-9a-f]{32,64}\b",  # our own ids
    _I,
)
_DATE = re.compile(
    r"(?<!\d)(?:\d{1,2}[./-]\d{1,2}[./-](?:19|20)\d{2}|(?:19|20)\d{2}[./-]\d{1,2}[./-]\d{1,2})(?!\d)"
)
_YEARS = re.compile(r"(?:19[5-9]\d|20\d\d)(?:\D{0,3}(?:19[5-9]\d|20\d\d|\d\d))*")


def _years(value: str) -> bool:
    return bool(_YEARS.fullmatch(value.strip(" -/.:")))


def _prices(value: str) -> bool:
    """A row of prices such as "75.25 80.30 95" has the shape of a phone number."""
    return sum(bool(re.fullmatch(r"\d{1,3}\.\d{1,2}", t)) for t in value.split()) >= 2


# --- patterns -----------------------------------------------------------------------------------

_NUMBER_WORD = (
    r"(?:zero|one|two|three|four|five|six|seven|eight|nine|oh|double|triple|ten|eleven|twelve"
    r"|(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty"
    r"|shunya|shoonya|sifar|ek|do|teen|tin|cha+r|pa+n?ch|che|chh?[ae]h?|sa+th?|a+th|nau|no"
    r"|शून्य|जीरो|एक|दो|तीन|चार|पांच|पाँच|छह|छः|छे|सात|आठ|नौ)"
)
_GAP = r"[\s,.\-/]{1,3}"
_WORDS = rf"(?<!\w){_NUMBER_WORD}(?:{_GAP}(?:{_NUMBER_WORD}|\d))"
_ID_WORD = r"(?:id|code|no|nos|number|numbers|num|nbr|#)"
_FILL = r"(?:\s*(?:is|hai|he|ka|ki|ke|mera|meri|my|of|with|ending|ends|in|code|the|:|=|-|\.)(?![A-Za-z]))"
_REF = (
    r"(?:a/?c|acc|acct|accounts?|khata|folio|client|customer|user|demat|dp|bo|orders?|ticket"
    r"|ref|reference|txn|transaction|utr|rrn|complaint|application|request|crn|card|passport"
    r"|voter|licen[cs]e|kyc)"
)
# An id has digits; letters, dashes and single spaces between digit groups may be part of it.
_ID = r"(?P<id>(?=(?:[A-Za-z/-]*\d){%d})(?:[A-Za-z0-9/-]+(?:[ .]\d{3,})*))" + _E
_MAIL_END = r"(?:com|in|co|org|net|edu|gov|io|me|info|biz)"
_MAILER = (
    r"(?:gmail|googlemail|yahoo|ymail|outlook|hotmail|live|icloud|rediffmail|proton|protonmail)"
)
_UPI = (
    r"(?:ok(?:axis|sbi|icici|hdfcbank)|ybl|ibl|axl|paytm|pt(?:yes|axis|sbi|hdfc)|upi|apl|yapl"
    r"|rapl|sbi|hdfcbank|icici|axisbank|kotak|fbl|airtel|jio|freecharge|waicici|groww|grow)"
)
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
_BORN = (
    r"(?:\bd\.?\s?o\.?\s?b\b\.?|\bdate\s+of\s+birth\b|\bbirth\s?-?(?:date|day)\b|\bborn\b"
    r"|\bjana?m\s*(?:din|tithi|date)\b|जन्म\S*(?:\s+(?:तिथि|दिन|तारीख))?)"
)
_SECRET_WORD = (
    r"(?:otp|one[\s-]?time[\s-]?password|verification\s+code|security\s+code|m?pin|cvv|tpin"
    r"|passcode|password|ओटीपी)"
)

Check = Callable[[str], bool]


@dataclass(frozen=True)
class _Pattern:
    kind: str
    regex: re.Pattern[str]
    number: bool = False  # amounts, dates and prices are exempt
    reject: Check | None = None


def _p(kind: str, regex: str, flags: int = _I, **kw: object) -> _Pattern:
    return _Pattern(kind, re.compile(regex, flags), **kw)  # type: ignore[arg-type]


_PATTERNS: tuple[_Pattern, ...] = (
    _p(
        "key",
        r"\bgsk_\w{10,}|\bbearer\s+[\w.~+/-]{8,}|\bya29\.\S+|\bAIza[\w-]{20,}|\bgh[pousr]_\w{20,}",
    ),
    _p("link", r"\bhttps?://\S+|\bwww\.\S+"),
    # Email: normal, spaced out, and written in words.
    _p("email", r"(?<![\w.+%-])[\w.+%-]+@[\w-]+(?:\.[\w-]+)+"),
    _p(
        "email",
        rf"(?<![\w.+-])[\w+-]+(?:\s?\.\s?[\w+-]+){{0,3}}\s{{0,3}}@\s{{0,3}}[\w-]+(?:\s{{0,2}}\.\s{{0,2}}{_MAIL_END}\b)+",
    ),
    _p(
        "email",
        r"(?<![\w.+-])[\w.+-]+(?:\s+dot\s+[\w+-]+){0,3}\s*(?:\(at\)|\[at\]|\{at\}|@|\sat(?:\s+the\s+rate(?:\s+of)?)?\s)"
        r"\s*[\w-]+(?:\s*(?:\(dot\)|\[dot\]|\{dot\}|\sdot\s)\s*[a-z]{2,6}\b)+",
    ),
    _p(
        "email",
        rf"(?<![\w.+-])[\w.+-]+(?:\s+dot\s+[\w+-]+){{0,3}}\s+at(?:\s+the\s+rate(?:\s+of)?)?\s+{_MAILER}\b(?:\s*\.\s*\w+)*",
    ),
    _p("upi_id", r"(?<![\w.-])[\w.-]{2,}@[A-Za-z][A-Za-z0-9]+\b"),
    _p("upi_id", rf"(?<![\w.-])[\w.-]{{2,}}\s*(?:@|\sat\s+the\s+rate\s)\s*{_UPI}\b"),
    _p("handle", r"(?<![\w.@])@[A-Za-z_][\w.]+"),
    # PAN, also inside a GSTIN. With spaces it needs capitals or the word PAN, because
    # "since 2020 a" has the same shape.
    _p("pan", rf"{_S}\d{{2}}[A-Z]{{5}}\d{{4}}[A-Z][0-9A-Z]{{3}}{_E}"),
    _p("pan", rf"{_S}[A-Z]{{5}}[._/-]?\d{{4}}[._/-]?[A-Z]{_E}"),
    _p("pan", rf"{_S}[A-Z]{{5}}[\s._/-]{{1,3}}\d{{4}}[\s._/-]{{1,3}}[A-Z]{_E}", 0),
    _p(
        "pan",
        r"pan(?:\W{0,3}(?:card|no|number|num|is|hai|mera|my|ka))*\W{0,3}"
        rf"(?P<id>[A-Z]{{5}}[\s._/-]{{0,3}}\d{{4}}[\s._/-]{{0,3}}[A-Z]){_E}",
    ),
    _p("pan", rf"{_S}(?:[A-Z][\s.-]{{1,2}}){{5}}(?:\d[\s.-]{{1,2}}){{4}}[A-Z]{_E}"),
    _p("demat_id", rf"{_S}IN[\s-]?\d{{6}}[\s-]?\d{{8}}{_E}"),
    _p("passport", rf"\bpassport\b\D{{0,15}}(?P<id>[A-Z]\s?\d{{7}}){_E}"),
    _p("ifsc", r"\b[A-Z]{4}0(?=[A-Z0-9]{6}\b)(?=[A-Z]*\d)[A-Z0-9]{6}\b"),
    _p(
        "masked_number",
        rf"{_S}(?<![Xx*\u2022#][\s-])(?:[Xx*\u2022#]{{2,}}[\s-]?)+\d{{2,6}}(?![A-Za-z0-9]|\s*%)",
        0,
    ),
    _p(
        "aadhaar", rf"{_S}\d{{4}}[\s./-]\d{{4}}[\s./-]\d{{4}}(?:[\s./-]\d{{4}})?{_E}", reject=_years
    ),
    _p(
        "aadhaar",
        r"(?:\ba+dha+r\b|आधार)\D{0,20}(?P<id>\d{4}(?:[\s./-]?\d{4}){0,3})(?!\d)",
        number=True,
        reject=_years,
    ),
    # Secrets: before or after the word.
    _p(
        "otp",
        rf"\b{_SECRET_WORD}\b\D{{0,20}}?(?P<id>\d(?:[\s-]?\d){{2,7}})(?!\d)",
        number=True,
        reject=_years,
    ),
    _p(
        "otp",
        rf"(?<!\d)(?P<id>\d{{4,8}})(?=\W{{0,3}}(?:(?:is|hai|my|the|mera|ye|yeh)\W{{1,2}}){{0,3}}{_SECRET_WORD}\b)",
        number=True,
        reject=_years,
    ),
    _p(
        "password",
        r"\b(?:password|passcode|pass\s?word)\b\s*(?:is|hai|:|=|-)\s*(?P<id>(?=\S*[\d@#$!&*])\S{4,})",
    ),
    _p(
        "otp",
        rf"\b{_SECRET_WORD}\b\W{{0,3}}(?:\w+\W{{1,2}}){{0,3}}?(?P<id>{_WORDS}(?:{_GAP}(?:{_NUMBER_WORD}|\d)){{2,}})(?!\w)",
    ),
    # Phone numbers. Separators may be spaces, dots, slashes or brackets.
    _p(
        "phone",
        r"(?<!\d)(?<!\d[.,])(?:(?:\+|00)?91[\s./()-]{0,3}|0)?[6-9](?:[\s./()-]{0,3}\d){9}(?!\d|[.,]\d)",
        number=True,
        reject=_prices,
    ),
    _p("phone", r"(?<![\d.,])[6-9]\d{4}\s?,\s?\d{5}(?![\d.,]\d|\d)", number=True),
    _p("phone", r"(?<![\w+])\+\d{1,3}(?:[\s.()-]{0,2}\d){7,12}(?!\d)", number=True),
    _p("phone", r"(?<![\d.,])0\d{2,4}[\s-]\d{3,4}[\s-]?\d{4}(?!\d)", number=True),
    _p(
        "number_in_words",
        rf"{_WORDS}(?:{_GAP}(?:{_NUMBER_WORD}|\d)){{5,}}(?!\w)",
    ),
    _p(
        "number_in_words",
        rf"(?<!\w)(?:{_NUMBER_WORD}|\d{{1,6}})(?:{_GAP}(?:{_NUMBER_WORD}|\d{{1,6}})){{3,}}(?!\w)",
        reject=lambda v: (
            len(re.findall(r"[^\W\d]+", v)) < 3
            or len(re.findall(r"[^\W\d]+", v)) + len(re.sub(r"\D", "", v)) < 7
        ),
    ),
    _p(
        "reference_id",
        rf"\b{_REF}\b(?:\W{{0,3}}\w+){{0,3}}\W{{1,3}}(?P<id>{_WORDS}(?:{_GAP}(?:{_NUMBER_WORD}|\d)){{2,}})(?!\w)",
    ),
    # Account, folio, order and similar ids. Only the id itself is redacted.
    _p(
        "reference_id",
        rf"\b{_REF}\s*[.:#-]*\s*{_FILL}{{0,3}}\s*{_ID_WORD}\b\.?{_FILL}{{0,4}}\s*" + _ID % 4,
        number=True,
    ),
    _p("reference_id", rf"\b{_REF}\s*[.:#=-]*\s*" + _ID % 5, number=True, reject=_years),
    _p("reference_id", rf"\b{_REF}\b{_FILL}{{1,4}}\s*" + _ID % 7, number=True, reject=_years),
    _p(
        "reference_id",
        r"\b(?:a/?c|acc|account|card|folio|demat)\b(?:\s+\w+)?\s+(?:ending|ends)(?:\s+(?:with|in))?\s*(?P<id>\d{3,})",
    ),
    _p(
        "reference_id",
        rf"(?<![\w.,])(?P<id>\w*\d[\w/ -]{{3,24}}\d)\s+(?:is|hai|yeh|ye)?\s*(?:my|mera|meri|the)\s+(?:\w+\s+)?{_REF}\b",
        number=True,
    ),
    _p("long_number", r"(?<!\d)(?<!\d[.,])\d{9,}(?!\d|[.,]\d)", number=True),
    _p(
        "long_number",
        r"(?<![\w.,])\d{2,}(?:[/-]\d{2,}){1,}(?![\w]|[.,]\d)",
        number=True,
        reject=lambda v: len(re.sub(r"\D", "", v)) < 9 or _years(v),
    ),
    _p(
        "birth_date",
        rf"{_BORN}\W{{0,4}}(?:(?:is|was|on|in|hai|:|-)\W{{0,2}}){{0,2}}"
        rf"(?P<id>\d{{1,4}}\s?[./\s-]\s?(?:\d{{1,2}}|{_MONTH})\s?[./,\s-]\s?\d{{2,4}}"
        rf"|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}(?:\W{{1,2}}\d{{2,4}})?"
        rf"|{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:\W{{1,2}}\d{{2,4}})?|\d{{8}}|\d{{6}}|(?:19|20)\d{{2}})(?!\d)",
    ),
)


def _overlaps(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(a < end and start < b for a, b in spans)


def _merge(hits: Iterable[Hit]) -> list[Hit]:
    merged: list[Hit] = []
    for hit in sorted(hits, key=lambda h: (h.start, -h.end)):
        if merged and hit.start < merged[-1].end:
            last = merged[-1]
            merged[-1] = Hit(last.kind, last.start, max(last.end, hit.end))
        else:
            merged.append(hit)
    return merged


def find(text: str) -> list[Hit]:
    """Everything that looks personal, as positions in the original text."""
    if not text:
        return []
    copy = clean(text)
    plain = copy.text
    public = [m.span() for m in _PUBLIC.finditer(plain)]
    exempt = [m.span() for r in (_AMOUNT, _DATE) for m in r.finditer(plain)]
    found: list[Hit] = []
    for pattern in _PATTERNS:
        for match in pattern.regex.finditer(plain):
            start, end = match.span("id") if "id" in pattern.regex.groupindex else match.span()
            if _overlaps(start, end, public) and pattern.kind not in ("link", "email", "key"):
                continue
            if pattern.number and _overlaps(start, end, exempt):
                continue
            if pattern.reject and pattern.reject(plain[start:end]):
                continue
            found.append(Hit(pattern.kind, *copy.original(start, end)))
    found += [Hit("name", *copy.original(*span)) for span in cued_names(plain)]
    return _merge(found)


def find_likely_names(text: str) -> list[Hit]:
    """Possible names without a cue. For flags only (PRV-06)."""
    copy = clean(text)
    return [Hit("possible_name", *copy.original(*s)) for s in likely_names(copy.text)]


def redact(raw: str) -> SafeText:
    """Remove personal data. The only way to create a SafeText."""
    text, kinds = raw, []
    for _ in range(4):  # removing one value can bring another into view
        hits = find(text)
        if not hits:
            break
        parts, cursor = [], 0
        for hit in hits:
            parts += [text[cursor : hit.start], REDACTED]
            cursor = hit.end
            if hit.kind not in kinds:
                kinds.append(hit.kind)
        text = "".join([*parts, text[cursor:]])
    return SafeText(text, tuple(kinds), key=_KEY)
