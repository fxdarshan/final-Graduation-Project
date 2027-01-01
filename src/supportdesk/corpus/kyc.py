"""Finds the KYC fact that answers a question (architecture 8.2, set D).

Like the fee search, it works by topic, not similarity: the facts are few, and a similar but
wrong KYC fact is worse than "not covered". Every fact is general. A question about a
person's own KYC, such as "why is my KYC on hold?", gets the general fact and the page where
the status can be checked, never a claim about that person's record.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from supportdesk.corpus.fees import FeeCorpus
from supportdesk.corpus.search import Found, Miss, other_provider, tidy

_KYC = re.compile(
    r"\b(?:e-?kyc|c-?kyc|ckycr?|kyc|know your (?:customer|client)|kra|kyc registration agenc\w*|pan[- ]aadhaa?r)\b"
)
# The platform's own screens and steps: no official page describes them (RL-6).
_APP = re.compile(r"\b(?:groww|app|application|website|portal of groww)\b")

# No official page in the corpus states a KYC fee, so a question about one is not covered.
_COST = re.compile(r"\b(?:fees?|charges?|charged|cost\w*|price|paid|pay|kitna paisa|free)\b")

# Order matters: the first topic that matches wins. Narrow topics come before broad ones.
_TOPICS: list[tuple[str, str]] = [
    ("kyc_complaint", r"\b(?:complain\w*|grievance\w*|scores)\b"),
    # No official page gives the time KYC takes. This topic has no fact, so it is a miss.
    (
        "kyc_time",
        r"\bhow\s+(?:long|many\s+days)\b|\bkitne\s+din\b|\btime\s+(?:does|will|it)\b.*\btake",
    ),
    (
        "kyc_minor",
        r"\b(?:minor|child|kid|son|daughter|turn\w* 18|becom\w* (?:an? )?(?:major|adult)|majority)\b",
    ),
    (
        "kyc_exit",
        r"\b(?:redeem\w*|redemption|withdraw\w*|sell\w*|exit)\b.*\b(?:on hold|not (?:verified|validated)|rejected|pending|incomplete|hold)\b|\b(?:on hold|not (?:verified|validated)|rejected|pending|incomplete)\b.*\b(?:redeem\w*|redemption|withdraw\w*|sell\w*|exit)\b",
    ),
    (
        "pan_aadhaar",
        r"\b(?:pan|aadhaa?r)\b.*\b(?:link\w*|seed\w*|connect\w*)\b|\b(?:link\w*|seed\w*)\b.*\b(?:pan|aadhaa?r)\b",
    ),
    (
        "kyc_update",
        r"\b(?:update|updating|change|changed|changing|married|surname|modif\w*|correct\w*|edit)\b",
    ),
    (
        "ckyc_number",
        r"\b(?:ckyc number|kin|14[- ]digit|kyc (?:id|identification)? ?number|ckycr?)\b",
    ),
    ("kyc_validated", r"\bvalidat\w*"),
    # Before the status: "PEP status" names a detail on the form, not the KYC status.
    (
        "kyc_additional",
        r"\b(?:additional|extra|income|occupation|politically exposed|pep|tax residen\w*)\b",
    ),
    (
        "kyc_status",
        r"\b(?:on hold|hold|rejected|status|pending|not (?:verified|done|complete\w*)|incomplete|blocked|stuck|verified|registered|under process)\b",
    ),
    (
        "kyc_documents",
        r"\b(?:documents?|docs?|proofs?|papers?|accepted|passport|voter id|driving licen[cs]e|id proof|address proof|attest\w*)\b",
    ),
    ("kra_what", r"\b(?:kra|registration agenc\w*)\b"),
    (
        "kyc_once",
        r"\b(?:again|twice|enough|valid for|work for|same kyc|every (?:fund|amc|time)|each (?:fund|amc)|another (?:fund|amc|broker)|different (?:fund|amc|broker)s?|once|already)\b",
    ),
    (
        "kyc_what",
        r"\bwhy\b.*\b(?:need\w*|required|mandatory|compulsory|necessary|important|zaroori)\b|\bmatlab\b|\bkya\s+(?:hai|hota)\b",
    ),
    (
        "kyc_mandatory",
        r"\b(?:mandatory|compulsory|required|need(?:ed)?|necessary|must|without kyc|skip)\b",
    ),
    ("kyc_how", r"\b(?:how|steps?|process|procedure|where|complete|done?|kaise|karein|kare)\b"),
    ("kyc_what_general", r"\b(?:what|why|meaning|mean|stand for|purpose|use|point)\b"),
]
TOPICS = [(topic, re.compile(pattern)) for topic, pattern in _TOPICS]


def topic_of(text: str) -> str | None:
    return next((topic for topic, pattern in TOPICS if pattern.search(text)), None)


def is_kyc(question: str) -> bool:
    return bool(_KYC.search(tidy(question)))


def search(corpus: FeeCorpus, question: str, *, config: Path, today: date) -> Found | Miss:
    searched = tuple(s.name for s in corpus.sources.values() if s.authority is not None)
    text = tidy(question)
    if not _KYC.search(text):
        return Miss("no_kyc_named", searched)
    if other_provider(question, config):
        return Miss("other_provider", searched)
    if _COST.search(text):
        return Miss("no_fee_stated", searched)
    topic = topic_of(text)
    if topic is None:
        return Miss("no_topic", searched)
    if topic in ("kyc_how", "kyc_update") and _APP.search(text):
        return Miss("platform_steps", searched)  # how to do it in Groww's app: no official page
    topic = topic.removesuffix("_general")  # a second, broader pattern for the same topic
    facts = [f for f in corpus.current(today) if f.topic == topic]
    return Found(facts[0]) if len(facts) == 1 else Miss("no_topic", searched)
