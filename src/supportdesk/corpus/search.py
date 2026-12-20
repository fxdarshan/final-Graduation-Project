"""Finds the fee fact that answers a question (architecture 8.5).

Fees are found by name, not by similarity. There are about 30 facts, many of which differ
only in the product ("STT on futures", "STT on options"), and similarity search ranks such
neighbours almost equally. A question that names no known fee is a miss, never a guess.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml

from supportdesk.corpus.fees import Fact, FeeCorpus

SEARCHED = ("platform", "regulator")
_CHARGE = (
    r"(?:charg\w*|fees?|cost\w*|rates?|pric\w*|pay\w*|paid|kitn\w+|how much|percent\w*|%|interest"
    r"|penalt\w*|paise|paisa|free|commission|amount|lagt\w*|leta|deduct\w*|cut|kat\w*|taken?)"
)

# The first matching line wins, so a more specific fee comes before a more general one.
_TOPICS = [
    ("dp_counting", r"\b(?:dp|depository|demat)\b.*\b(?:per (?:stock|order|share|scrip|company|day)"
                    r"|how (?:many|often)|each|every|twice|once|two|2|multiple|separate|times|baar)\b"
                    r"|\b(?:twice|two|2|multiple|many|double|\d+ times|\d+x)\b.*\b(?:dp|depository)\b"),
    ("mtf_interest", r"\binterest\b.*\b(?:mtf|margin trad\w+|funded|pay later)\b"
                     r"|\b(?:mtf|margin trad\w+|funded|pay later)\b.*\binterest\b"),
    ("physical_delivery", r"\bphysical(?:ly)? (?:deliver\w+|settle\w+)\b"),
    ("auto_square_off", r"\bsquared?\s?-?\s?off\b"
                        r"|\b(?:closed|exited)\b.*\bintra\s?day\b|\bposition\b.*\b(?:closed|cut)\b.*\b(?:system|automatic\w*|groww)\b"),
    ("delayed_payment", r"\b(?:delay\w*|late)\s+payment\b|\bdpc\b"),
    ("cash_shortfall", r"\bshort\s?fall\b"),
    ("auction", r"\bauction\b|\bshort delivery\b"),
    ("pledge", r"\b(?:un)?-?pledg\w+\b"),
    ("ddpi", r"\bddpi\b|\bpower of attorney\b|\bpoa\b"),
    ("api", r"\bapi\b"),
    ("account_maintenance", r"\bamc\b|\bmaint[ea]n\w*\b|\b(?:annual|yearly)\b.*\b(?:demat|account)\b"),
    ("account_opening", r"\baccount\b.*\b(?:open\w*|khol\w*)\b|\b(?:open\w*|khol\w*)\b.*\baccount\b"),
    ("stt", r"\bstt\b|\bsecurit(?:y|ies) transaction tax\b|\btransaction tax\b"),
    ("stamp_duty", r"\bstamp\b"),
    ("sebi_turnover", rf"\bsebi\b.*\b{_CHARGE}|\b{_CHARGE}\b.*\bsebi\b|\bturnover (?:fee|charge)s?\b"),
    ("investor_protection", r"\bipft?\b|\binvestor protection\b"),
    ("exchange_charge", rf"\b(?:exchange|nse|bse)\b.*\b(?:{_CHARGE}|txn|transaction)"
                        r"|\b(?:transaction|txn) charges?\b"),
    ("gst", r"\bgst\b|\bgoods and services? tax\b|\b18\s?(?:%|percent)"),
    ("dp_charge", r"\bdp\b|\bdepos\w*ry\b|\bdemat\b.*\b(?:debit|sell\w*|sold|sale)\b"),
    ("brokerage", r"\bbroke?ra+ge?\b|\bbroker(?:age)? (?:fee|charge)s?\b"
                  r"|\b(?:per|flat|each)\b.*\b(?:order|fee|lot)\b.*\b(?:charge|fee|cost|order)s?\b"
                  r"|\b(?:rs|rupees?|₹)\b.*\bper order\b|\bgroww\b.*\b(?:take|charge|fee|cost)s?\b.*\bper order\b"),
]  # fmt: skip
# These need a word about cost too: "how do I open an account" is not a question about a fee.
_NEEDS_COST = {"account_opening", "account_maintenance", "pledge", "ddpi", "api", "auction"}
_COST = re.compile(rf"\b{_CHARGE}|\bfor free\b")
# Facts about Groww's share trading fees say nothing about a mutual fund's own costs.
_ANY_PRODUCT = {"account_opening", "account_maintenance", "pledge"}
TOPICS = [(topic, re.compile(pattern)) for topic, pattern in _TOPICS]

_PRODUCTS = [
    (("mtf",), r"\bmtf\b|\bmargin trad\w+\b|\bpay later\b"),
    (("futures",), r"\bfutures?\b(?! plan)"),
    (("options",), r"\boptions?\b(?=.*\b(?:trad\w+|stt|premium|sell\w*|buy\w*|order|charge\w*|nse|stamp)\b)"
                   r"|\b(?:nifty|index|stock|call|put|buy\w*|sell\w*|on|an|for) options?\b"),
    (("futures", "options"), r"\bf\s?(?:&|n|and)\s?o\b|\bderivatives?\b"),
    (("intraday",), r"\bintra\s?-?\s?day\b|\bsame[ -]day\b|\bmis\b"),
    (("delivery",), r"\bdelivery\b|\bholdings?\b|\bcnc\b|\bto hold\b|\band hold\b|\blong term\b"),
    (("mutual_fund",), r"\bmutual funds?\b|\bmf\b|\bsips?\b|\blump\s?sum\b|\bunits?\b|\bfund\b|\bfof\b|\bredeem\w*|\bredemption\b"
                       r"|\bhdfc\b.*\b(?:cap|fund|index|debt|gilt|liquid|hybrid|savings)\b"),
]  # fmt: skip
PRODUCTS = [(products, re.compile(pattern)) for products, pattern in _PRODUCTS]
_EQUITY = re.compile(r"\b(?:shares?|stocks?|equity|equities|scrips?)\b")

# Real subjects for which no official page is in the corpus. Never answered with a neighbour.
_OUTSIDE = re.compile(
    r"\bus stocks?\b|\bamerican\b|\bipos?\b|\bnri\b|\bcrypto\w*|\bbitcoin\b|\bcommodit\w+|\bmcx\b"
    r"|\bcurrency\b|\bbuy\s?-?backs?\b|\bofs\b|\bcapital gains?\b|\b[ls]tcg\b|\bincome tax\b"
    r"|\b(?:short|long)[ -]term gains?\b|\bwithdraw\w*\b.*\b(?:money|bank|balance|funds?)\b"
    r"|\b(?:money|bank|balance)\b.*\bwithdraw\w*|\btransfer\w*\b|\breject\w*|\bcancel\w*|\bloan\b|\bbonds?\b|\bupi\b"
)
# "Charged when I sold shares" names no fee. The one that applies only to selling is the DP charge.
_CHARGED = re.compile(
    r"\b(?:charg\w*|deduct\w*|cut|kat\w*|debit\w*|fees?|taken|extra|rupees?|paise|paisa|less|took)\b"
)
_SOLD = re.compile(r"\b(?:sold|sell\w*|sale|bech\w*|exited)\b")
_FUND_FEE = re.compile(r"\b(?:groww|platform|app|commission)\b")
_FUND_COST = re.compile(r"\b(?:expense|exit load|ter|nav|benchmark|stamp|minimum|lock)\b")
_OURS = re.compile(r"\bgroww\w*\b|\bhdfc (?:mutual fund|mf)\b")


@dataclass(frozen=True)
class Found:
    fact: Fact


@dataclass(frozen=True)
class Ask:
    """The fee differs by product and none was named (GAP-03)."""

    topic: str
    products: tuple[str, ...]


@dataclass(frozen=True)
class Miss:
    reason: str  # no_fee_named, other_provider, outside, other_product
    searched: tuple[str, ...] = SEARCHED


Result = Found | Ask | Miss


def tidy(question: str) -> str:
    text = unicodedata.normalize("NFKC", question).lower().replace("’", "'")
    text = re.sub(r"\bd\.?\s?p\.(?=\s|$)", "dp", text)
    return " ".join(text.split())


@lru_cache(maxsize=4)
def _providers(path: Path) -> re.Pattern[str]:
    names = yaml.safe_load(path.read_text("utf-8"))
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(tidy(n)) for n in names) + r")(?!\w)")


def other_provider(question: str, config: Path) -> bool:
    """True if it asks about another broker or app, and not about Groww (GAP-05)."""
    text = tidy(question)
    return bool(_providers(config / "other_providers.yaml").search(text)) and not _OURS.search(text)


def topic_of(text: str) -> str | None:
    for topic, pattern in TOPICS:
        if pattern.search(text) and (topic not in _NEEDS_COST or _COST.search(text)):
            return topic
    if _FUND_COST.search(text):
        return None  # the fund's own cost, answered from the scheme facts
    if "mutual_fund" in products_of(text):
        return "brokerage" if _FUND_FEE.search(text) else None
    if _SOLD.search(text) and (_CHARGED.search(text) or re.search(r"\bwom[ae]n\b", text)):
        return "dp_charge"
    if {"futures", "options", "mtf"} & set(products_of(text)) and _COST.search(text):
        return "brokerage"  # what Groww itself charges for the product
    return None


def products_of(text: str) -> tuple[str, ...]:
    named: list[str] = []
    for products, pattern in PRODUCTS:
        if pattern.search(text):
            named += [p for p in products if p not in named]
    return tuple(named)


def search(corpus: FeeCorpus, question: str, *, config: Path, today: date) -> Result:
    if other_provider(question, config):
        return Miss("other_provider")
    text = tidy(question)
    topic = topic_of(text)
    if topic is None or (_OUTSIDE.search(text) and topic in ("dp_charge", "brokerage")):
        return Miss("outside" if _OUTSIDE.search(text) else "no_fee_named")
    facts = [f for f in corpus.current(today) if f.topic == topic]
    named = products_of(text)
    if named:
        general = named != ("mutual_fund",) or topic in _ANY_PRODUCT
        fits = [
            f for f in facts if (general if not f.products else bool(set(f.products) & set(named)))
        ]
        if not fits:
            return Miss("other_product")
    elif topic == "dp_charge":  # it exists only when shares leave the demat account
        fits = [f for f in facts if "delivery" in f.products]
    elif _EQUITY.search(text):
        fits = [f for f in facts if not f.products or {"delivery", "intraday"} & set(f.products)]
    else:
        fits = facts
    if len(fits) == 1:
        return Found(fits[0])
    if not fits:
        return Miss("no_fee_named")  # for example, an undecided conflict
    options = tuple(dict.fromkeys(p for f in fits for p in f.products))
    return Ask(topic, options)
