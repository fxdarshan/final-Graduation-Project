"""Explainers built from facts (architecture 11.3, WL-5, WL-6). No language model is involved.

Each bullet is one stored fact, word for word, so a figure can't drift from its source.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date
from functools import cache
from pathlib import Path

import yaml

from supportdesk import guard
from supportdesk.corpus.fees import CorpusError, Fact, FeeCorpus
from supportdesk.ported.bolosip.textutil import split_sentences
from supportdesk.response import reviewer
from supportdesk.response.replies import draft, show_date

MAX_BULLETS = 6
PAGES = 2
_FIGURE = re.compile(r"\d+(?:[.,]\d+)*")


class NoExplainer(Exception):
    """Why this topic gets no explainer. The pulse goes ahead without it (GAP-22)."""


@dataclass(frozen=True)
class Topic:
    id: str
    name: str
    title: str
    tags: tuple[str, ...]
    bullets: tuple[tuple[str, str | None], ...]  # fact id, page to cite instead of its own
    short_answer: str | None
    keys: tuple[str, ...]


@dataclass(frozen=True)
class Explainer:
    topic: Topic
    bullets: tuple[Fact, ...]  # source_url is the page this explainer cites
    short_fact: Fact
    last_checked: date

    @property
    def pages(self) -> list[str]:
        return list(dict.fromkeys(f.source_url for f in self.bullets))

    @property
    def short_answer(self) -> str:
        return draft(self.short_fact.text, self.short_fact)

    def doc_text(self) -> str:
        lines = [self.topic.title, ""]
        lines += [f"- {f.text}" for f in self.bullets]
        lines += ["", "Official sources:", *self.pages]
        lines += [f"Last checked: {show_date(self.last_checked)}"]
        return "\n".join(lines)


@cache
def _raw(path: Path) -> dict:
    return yaml.safe_load(path.read_text("utf-8"))


def tag_names(config: Path) -> dict[str, str]:
    return _raw(config / "explainers.yaml")["tag_names"]


def load(config: Path, facts: dict[str, Fact], corpora: dict[str, FeeCorpus]) -> dict[str, Topic]:
    """Read and check explainers.yaml. A mistake in it stops the app, like one in the facts."""
    problems, topics, owner = [], {}, {}
    for topic_id, t in _raw(config / "explainers.yaml")["topics"].items():
        topic = Topic(
            topic_id, t["name"], t.get("title", t["name"]), tuple(t["tags"]),
            tuple((b["fact"], b.get("cite")) for b in t["bullets"]),
            t.get("short_answer"), tuple(t.get("keys", ())),
        )  # fmt: skip
        topics[topic_id] = topic
        for tag in topic.tags:
            if owner.setdefault(tag, topic_id) != topic_id:
                problems.append(f"{topic_id}: {tag} already belongs to {owner[tag]}")
        if len(topic.bullets) > MAX_BULLETS:
            problems.append(f"{topic_id}: more than {MAX_BULLETS} bullets")
        for fact_id, cite in topic.bullets:
            fact = facts.get(fact_id)
            if fact is None:
                problems.append(f"{topic_id}: unknown fact {fact_id}")
            elif cite and not _states(fact, cite, corpora):
                problems.append(f"{topic_id}: {cite} doesn't state every figure of {fact_id}")
        if not topic.bullets:
            continue
        short = facts.get(topic.short_answer or "")
        if short is None or topic.bullets[0][0] != topic.short_answer:
            problems.append(f"{topic_id}: the short answer must be the first bullet's fact")
            continue
        problems += [
            f"{topic_id}: {key} is not answered by {short.id} (GAP-01)"
            for key in topic.keys
            if not answers(short, key, facts)
        ]
    if problems:
        raise CorpusError("explainers.yaml: " + "; ".join(problems))
    return topics


def _states(fact: Fact, page: str, corpora: dict[str, FeeCorpus]) -> bool:
    """The daily check proves every figure of the fact on this page too."""
    name = fact.id.split(":")[1]
    for corpus in corpora.values():
        if page in corpus.sources:
            shown = " ".join(
                part
                for c in corpus.checks
                if c.source == page and c.owner == name
                for row in c.show
                for part in row
            )
            return bool(shown) and set(_FIGURE.findall(fact.text)) <= set(_FIGURE.findall(shown))
    return False


def answers(fact: Fact, key: str, facts: dict[str, Fact]) -> bool:
    """Whether a question key asks for exactly this fact."""
    family, topic, *product = key.split(".")
    if fact.set == "process":
        return family == "kyc" and topic == fact.topic.removesuffix("_general")
    if family != "fee" or topic != fact.topic:
        return False
    if product:
        return product[0] in fact.products
    # Without a product, the key could mean another product's fee, unless no other fact has one.
    return not any(f.topic == fact.topic and f.id != fact.id for f in facts.values())


def build(
    topic: Topic, facts: dict[str, Fact], corpora: dict[str, FeeCorpus], today: date
) -> Explainer:
    """Raises NoExplainer with the reason if the topic can't be explained from two pages."""
    current = {f.id for c in corpora.values() for f in c.current(today)}
    sources = {k: s for c in corpora.values() for k, s in c.sources.items()}
    checked = {k: day for c in corpora.values() for k, day in c.checked.items()}
    chosen: list[Fact] = []
    pages: list[str] = []
    for fact_id, cite in topic.bullets:
        fact = facts[fact_id]
        if fact_id not in current:
            continue  # replaced, not in force yet, or the pages disagree about it
        if cite:
            fact = replace(
                fact, source_url=sources[cite].url, source_name=sources[cite].name,
                as_of=min(fact.as_of, checked[cite]),
            )  # fmt: skip
        if fact.source_url not in pages:
            if len(pages) == PAGES:
                continue
            pages.append(fact.source_url)
        chosen.append(fact)
    if not chosen:
        raise NoExplainer("no official source")
    if len(pages) < PAGES:
        raise NoExplainer(f"only one official page ({chosen[0].source_name}); two are needed")
    if chosen[0].id != topic.short_answer:
        raise NoExplainer("the fact behind the short answer can't be used now")
    return Explainer(topic, tuple(chosen), chosen[0], min(f.as_of for f in chosen))


def check(made: Explainer, today: date) -> list[str]:
    """Problems that stop an explainer. Its facts are rechecked by hash when it is approved."""
    problems = []
    if not 1 <= len(made.bullets) <= MAX_BULLETS:
        problems.append(f"{len(made.bullets)} bullets")
    if len(made.pages) != PAGES:
        problems.append(f"{len(made.pages)} source pages")
    problems += [f"{f.id} was last checked over 30 days ago" for f in made.bullets
                 if f.is_old(today)]  # fmt: skip
    found = reviewer.review(made.short_answer, made.short_fact, today=today)
    problems += [f"short answer: {b}" for b in found.blocks]
    texts = [f.text for f in made.bullets]
    if guard.personal_data(made.doc_text(), facts=texts, links=made.pages):
        problems.append("personal data")
    if guard.advice_or_returns(made.topic.title) or any(map(guard.advice_or_returns, texts)):
        problems.append("advice or returns")
    if len(split_sentences(made.short_fact.text)) > 3:
        problems.append("the short answer has more than 3 sentences")
    return problems
