"""Product or fee confusion in reviews (architecture 11.1, WL-3).

Confusion means the customer did not know about, understand or see a charge, or can't tell why a
step is stuck. Calling a charge high is an opinion, not confusion. Rules decide, so the same
review always gets the same tag and it costs no tokens.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from supportdesk.ported.bolosip.textutil import split_sentences

METHOD = "rules-v1"
FEE_THEME = "charges_fees"
MIN_REVIEWS = 3
WEEKS = 4

_I = re.IGNORECASE
_BROKERAGE = r"\bbro+c?k\w{0,4}ges?\b|\bbokarage\b|\bbroker charg\w*"  # not "broker"
_FNO = re.compile(r"\bf\s?(?:&|n|and|-)?\s?o\b|\bfutures?\b|\boptions? trad\w*|\bderivativ\w*", _I)

# The specific charge comes first. Each review can name several.
TOPICS: dict[str, re.Pattern[str]] = {
    "dp_charge": re.compile(r"\bd\.?p\.?\s*(?:charg\w*|fees?)|\bdepositor\w+|\bcdsl\b", _I),
    "statutory": re.compile(
        r"\bstt\b|\bgst\b|\bstamp duty\b|\btax(?:es)?\b|\bgovernment charg\w*"
        r"|\bcharg\w* by (?:the )?gov\w*|\bexchange charg\w*|\bturnover (?:fee|charge)s?",
        _I,
    ),
    "penalty": re.compile(
        r"\bpenalt\w*|\bdelay\w* (?:payment|charge)\w*|\blate (?:payment|fee)\w*"
        r"|\bsquare[ -]?off charg\w*|\bauto square\w* .{0,12}charg\w*|\bauction\b",
        _I,
    ),
    "mtf": re.compile(r"\bmtf\b|\bmargin trad\w*", _I),
    "subscription": re.compile(r"\bsubscri\w*|\bapi\b|\bauto[- ]?renew\w*", _I),
    "bank_charge": re.compile(
        r"\bbank charg\w*"
        r"|\b(?:sip|mandate|autopay|ecs|nach)\b.{0,60}\b(?:fail\w*|bounce\w*|return\w*)"
        r".{0,60}\bcharg\w*",
        _I,
    ),
    "account": re.compile(
        r"\bamc\b|\bddpi\b|\b(?:maint\w+|annual|activation|opening) charg\w*", _I
    ),
    "brokerage": re.compile(_BROKERAGE, _I),
}
FEE = re.compile(
    rf"{_BROKERAGE}|\bcharg(?:e[ds]?|es|ing)\b|\bfees?\b|\bdeduct\w*|\bcommission\b"
    r"|\bgst\b|\bstt\b|\bpenalt\w*|\bnegative balance\b|\bhidden cost\w*",
    _I,
)
PROCESS: dict[str, re.Pattern[str]] = {
    "kyc": re.compile(r"\be?-?kyc\b|\bverif\w* (?:of )?(?:my )?(?:pan|aadhaa?r|account)\b", _I),
    "withdrawal": re.compile(r"\bwithdr\w*\b", _I),
}

# Did not see, know or understand.
_UNSEEN = (
    r"\b(?:not|n't|never|no|nobody|no one|without|neglects? to|fails? to|hid(?:e|es|ing))\b"
    r"[^.!?\n]{0,30}\b(?:show\w*|display\w*|mention\w*|explain\w*|disclos\w*|transparen\w*|inform\w*|clear\w*"
    r"|clarif\w*|told|tell\w*|notice|notif\w*|consent|permission|detail\w*|aware)\b"
)
_LOST = (
    r"\b(?:do(?:es)?\s?n[o']?t|did\s?n[o']?t|can\s?n?[o']?t|dont|didnt|cant|never)\s+(?:\w+\s+)?"
    r"(?:understand\w*|know)\s+(?:about|what|why|where|how|the|these|this|for)\b"
    r"|\bconfus\w*|\bunclear\b|\bclarif\w*|\bmislead\w*|\bsurpris\w*|\bunexpected\w*"
    r"|\bshock\w*|\bunknown (?:charg\w*|fees?|deduct\w*)|\birrelevant\b|\bsomehow\b"
    r"|\b(?:for|with) no reason\b|\bwithout (?:any )?reason\b|\bunnecessar\w+ (?:charg|deduct)\w*"
    r"|\bwhat (?:is|are|'s) (?:this|these|the|that)\b[^.!?\n]{0,30}\b(?:charg|fee|deduct)\w*"
    r"|\bwhy\b[^.!?\n]{0,40}\b(?:deduct\w*|cut|taken|negative)\b"
    r"|\bwhere (?:is|did|does|has)\b[^.!?\n]{0,30}\b(?:money|amount|go|gone|went|come|came)\b"
    r"|\bautomatic\w* (?:deduct|debit|charg|cut)\w*"
    r"|\b(?:money|amount) (?:is |was |got )?(?:auto\w* )?deducted\b"
)
_HIDDEN = re.compile(r"\bhidden\b(?:\s+\w+){0,2}\s+(?:charg\w*|cost\w*|fees?|brok\w*)", _I)
_NOT_HIDDEN = re.compile(r"\b(?:no|zero|without|any|not|0)\b[^.!?\n]{0,12}\bhidden\b", _I)
_CONFUSED = re.compile(f"{_UNSEEN}|{_LOST}", _I)
_STUCK = re.compile(
    r"\b(?:on hold|pending|stuck|under (?:review|process)|reject\w*|not (?:verif|approv|complet"
    r"|receiv|credit|arriv|process)\w*|never (?:receiv|credit|arriv)\w*)",
    _I,
)
NEAR = 130  # characters between the charge and the words that show confusion


@dataclass(frozen=True)
class Tag:
    topic: str
    confused: bool


def _near(text: str, subject: re.Pattern[str], words: re.Pattern[str]) -> bool:
    places = [m.start() for m in subject.finditer(text)]
    return any(abs(m.start() - p) <= NEAR for m in words.finditer(text) for p in places)


def _fee_confusion(text: str, rating: int) -> bool:
    # "No hidden charges" is praise, unless the review is a complaint.
    if _HIDDEN.search(text) and (rating <= 2 or not _NOT_HIDDEN.search(text)):
        return True
    return _near(text, FEE, _CONFUSED)


def tag(text: str, rating: int, *, fee_theme: bool = False) -> list[Tag]:
    """The fee or process topics a review names, and whether it shows confusion about them."""
    text = " ".join(text.replace("’", "'").split())
    found: list[Tag] = []
    if fee_theme or FEE.search(text):
        confused = _fee_confusion(text, rating)
        named = [topic for topic, pattern in TOPICS.items() if pattern.search(text)]
        if "brokerage" in named and _FNO.search(text):
            named[named.index("brokerage")] = "fno"
        if confused and len(named) > 1:  # keep the charges named where the confusion is
            spots = [s for s in split_sentences(text) if _CONFUSED.search(s) or _HIDDEN.search(s)]
            close = [t for t in named if t != "fno" and any(TOPICS[t].search(s) for s in spots)]
            named = close or named
        found += [Tag(topic, confused) for topic in named or ["unexplained"]]
    for topic, pattern in PROCESS.items():
        if pattern.search(text):
            stuck = _near(text, pattern, _STUCK) or _near(text, pattern, _CONFUSED)
            found.append(Tag(topic, stuck))
    return found


def tag_reviews(db: sqlite3.Connection, start: date, end: date) -> int:
    """Tag every review in the window again, inside the caller's transaction."""
    window = (start.isoformat(), end.isoformat())
    rows = db.execute(
        "SELECT r.review_key, r.text, r.rating,"
        " EXISTS (SELECT 1 FROM assignments a WHERE a.review_key = r.review_key"
        "  AND a.theme_id = ?) AS fee FROM reviews r WHERE r.review_date BETWEEN ? AND ?",
        (FEE_THEME, *window),
    ).fetchall()
    db.execute(
        "DELETE FROM review_fee_tags WHERE review_key IN"
        " (SELECT review_key FROM reviews WHERE review_date BETWEEN ? AND ?)",
        window,
    )
    tags = [
        (r["review_key"], t.topic, int(t.confused), METHOD)
        for r in rows
        for t in tag(r["text"], r["rating"], fee_theme=bool(r["fee"]))
    ]
    db.executemany("INSERT INTO review_fee_tags VALUES (?, ?, ?, ?)", tags)
    return len({t[0] for t in tags})


@dataclass(frozen=True)
class Group:
    """One explainer topic and the reviews confused about it."""

    topic: str
    reviews: tuple[str, ...]
    most_named: str | None  # the specific charge or step named most often
    counts: dict[str, int] = field(default_factory=dict)


def groups(db: sqlite3.Connection, start: date, end: date, tags_of: dict[str, list[str]]):
    """Groups with at least 3 confused reviews, most first. `tags_of`: explainer topic -> tags."""
    owner = {tag_: topic for topic, tags in tags_of.items() for tag_ in tags}
    members: dict[str, set[str]] = {}
    named: dict[str, Counter[str]] = {}
    for key, topic in db.execute(
        "SELECT t.review_key, t.fee_topic FROM review_fee_tags t JOIN reviews r USING (review_key)"
        " WHERE t.is_confusion = 1 AND r.review_date BETWEEN ? AND ?",
        (start.isoformat(), end.isoformat()),
    ):
        group = owner.get(topic, topic)
        members.setdefault(group, set()).add(key)
        named.setdefault(group, Counter())[topic] += 1
    out = []
    for group, keys in members.items():
        if len(keys) < MIN_REVIEWS:
            continue
        specific = [(n, t) for t, n in named[group].items() if t != "unexplained"]
        top = min(specific, key=lambda x: (-x[0], x[1]))[1] if specific else None
        out.append(Group(group, tuple(sorted(keys)), top, dict(named[group])))
    return sorted(out, key=lambda g: (-len(g.reviews), g.topic))
