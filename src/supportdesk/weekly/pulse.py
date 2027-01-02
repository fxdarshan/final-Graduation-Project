"""The weekly pulse (architecture 11.2, WL-4): 250 words at most, as plain text for the Doc.

Code writes every heading, count, rating, window and quote. The language model writes only the
theme summaries and action ideas, through Pulse's own prompt and checks. With the model off,
config/theme_points.yaml supplies that wording from counted reviews.
"""

from __future__ import annotations

import asyncio
import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from supportdesk import guard
from supportdesk.llm.gateway import MODEL, Gateway, Task
from supportdesk.ported.pulse.analyze.corpus import word_count
from supportdesk.ported.pulse.analyze.rank import Ranking
from supportdesk.ported.pulse.compose.note import compose_note
from supportdesk.ported.pulse.compose.quotes import (
    _SPECIFIC,
    Candidate,
    CandidateSet,
    QuoteError,
    select_candidates,
)
from supportdesk.ported.pulse.compose.render import Note, clean_model_text, date_range
from supportdesk.ported.pulse.compose.validate import (
    EXCERPT_WORDS,
    DraftAction,
    DraftQuote,
    DraftTheme,
    NoteDraft,
    check_draft,
)
from supportdesk.ported.pulse.config import AnalysisSettings
from supportdesk.ported.pulse.llm.client import (
    InvalidReply,
    LimitReached,
    LLMError,
    Refused,
    Truncated,
)

MAX_WORDS = 250
REF_WORDS = 2  # the gate adds "Ref: SD-..." to the Doc entry
CANDIDATES = 5  # per theme, as Pulse sends to Groq
SECONDS = 900  # a weekly call may wait for the per-minute limit
ANALYSIS = AnalysisSettings()


class PulseFailed(Exception):
    """The pulse can't be written honestly. Messages never include review text."""


class ModelRejected(PulseFailed):
    """The model answered, but its text kept failing the checks. Fixed wording is used instead."""


class Wait(Exception):
    """Not a failure: the run continues later from the same stage."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# --- the language model ----------------------------------------------------------------------


class WeeklyModel:
    """Pulse's LLM client interface, on top of the gateway with its guard and budget."""

    model = MODEL
    supports_batches = False

    def __init__(self, gateway: Gateway, name: str) -> None:
        self.gateway, self.name = gateway, name

    def call(
        self, *, system: str, user: str, schema: Any, effort: str, max_tokens: int = 8_000
    ) -> Any:
        task = Task(
            self.name, "weekly", system, SECONDS, max_tokens=max_tokens, quotes=True, effort=effort
        )
        reply, reason = asyncio.run(self.gateway.ask(task, guard.redact(user), schema))
        if reply is not None:
            return reply
        if reason in ("our_budget", "daily_limit", "no_api_key", "llm_off"):
            raise LimitReached(reason)
        if reason.startswith("reply_") or reason == "Refused":
            raise Refused(reason)  # Pulse asks again, for product feedback only
        if reason in ("InvalidReply", "Truncated"):
            raise {"InvalidReply": InvalidReply, "Truncated": Truncated}[reason](reason)
        raise LLMError(reason)


def model_is_off(gateway: Gateway | None) -> bool:
    """Off by setting, or never given a key. A spent budget is not off: the run waits for it."""
    return gateway is None or gateway.waiting_for() in ("llm_off", "no_api_key")


# --- quotes ----------------------------------------------------------------------------------


def candidates(db: sqlite3.Connection, ranking: Ranking) -> CandidateSet:
    """Pulse's quote candidates, without any that mention returns or give advice (SC-3, P5.7)."""
    try:
        found = select_candidates(db, ranking, ANALYSIS, per_theme=CANDIDATES * 3)
    except QuoteError as exc:
        raise PulseFailed(str(exc)) from None
    kept: list[Candidate] = []
    for stat in ranking.top:
        good = [
            c
            for c in found.candidates
            if c.theme_id == stat.theme_id
            and not guard.advice_or_returns(c.text, quote=True)
            and not guard.find(c.text)
        ]
        kept += good[:CANDIDATES]
    if len(kept) < 3:
        raise PulseFailed("fewer than 3 reviews can be quoted")
    return CandidateSet(
        [replace(c, short_id=f"q{i}") for i, c in enumerate(kept, 1)], found.relaxed, found.samples
    )


# --- wording without the model ---------------------------------------------------------------


@cache
def _points(path: Path) -> dict[str, list[dict[str, str]]]:
    return yaml.safe_load(path.read_text("utf-8"))


def _sentence(text: str) -> str | None:
    """A whole sentence short enough to quote, one that names something specific if possible."""
    fine = [
        part
        for part in map(str.strip, re.split(r"(?<=[.!?])\s+|\n+", text))
        if EXCERPT_WORDS[0] <= word_count(part) <= EXCERPT_WORDS[1] and guard.REDACTED not in part
    ]
    return next((p for p in fine if _SPECIFIC.search(p)), fine[0] if fine else None)


def _rule_quotes(cset: CandidateSet, top: Iterable[str]) -> list[list[DraftQuote]]:
    """Possible choices of 3 quotes, one per theme first."""
    usable = [(c, s) for c in cset.candidates if (s := _sentence(c.text))]
    by_theme = [[DraftQuote(id=c.short_id, excerpt=s) for c, s in usable if c.theme_id == t]
                for t in top]  # fmt: skip
    choices = []
    for shift in range(CANDIDATES):
        pick = [q[shift % len(q)] for q in by_theme if q]
        for quotes in by_theme:
            pick += [q for q in quotes if q not in pick]
        if len(pick) >= 3:
            choices.append(pick[:3])
    return choices


def rules_note(
    db: sqlite3.Connection, ranking: Ranking, cset: CandidateSet, members: dict[str, list[str]],
    config: Path, today: date,
) -> Note:  # fmt: skip
    """Summaries and actions from counted points, checked by Pulse's own draft checks."""
    themes, acts = [], []
    for stat in ranking.top:
        texts = [
            db.execute("SELECT text FROM reviews WHERE review_key = ?", (k,)).fetchone()[0]
            for k in members[stat.theme_id]
        ]
        counted = []
        for order, p in enumerate(_points(config / "theme_points.yaml").get(stat.theme_id, [])):
            n = sum(1 for t in texts if re.search(p["match"], t, re.IGNORECASE))
            if n >= 2:
                counted.append((-n, order, p))
        counted.sort(key=lambda x: x[:2])
        names = [p["point"] for *_, p in counted[:2]]
        summary = f"Reviewers mostly mention {', then '.join(names)}." if names else (
            "No single point stands out in this theme."
        )  # fmt: skip
        themes.append(DraftTheme(theme_id=stat.theme_id, summary=summary))
        first = counted[0][2] if counted else None
        acts.append(
            DraftAction(
                title=first["action"] if first else f"Read the reviews about {stat.name}",
                rationale=first["why"] if first else "no single point leads this theme",
                theme_id=stat.theme_id,
            )
        )
    errors = ["no whole sentence is short enough to quote"]
    plain = CandidateSet(cset.candidates, cset.relaxed)  # no samples: the points are counted here
    for quotes in _rule_quotes(cset, [s.theme_id for s in ranking.top]):
        done = check_draft(
            NoteDraft(themes=themes, quotes=quotes, actions=acts), ranking, plain, today
        )
        if done.note:
            return done.note
        errors = done.errors
    raise PulseFailed("; ".join(errors[:3]))


def model_note(gateway: Gateway, ranking: Ranking, cset: CandidateSet, today: date) -> Note:
    try:
        made = compose_note(WeeklyModel(gateway, "pulse"), ranking, cset, generated=today)  # type: ignore[arg-type]
    except LimitReached as exc:
        raise Wait(str(exc)) from None
    except LLMError as exc:
        raise Wait(f"model: {exc}") from None
    if made.note is None or made.status != "validated":
        raise ModelRejected("; ".join(made.errors[:3]) or "the model's text failed its checks")
    return made.note


# --- the page --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Asked:
    """One repeated question (CN-1)."""

    key: str
    wording: str | None
    asked: int
    samples: int

    def line(self) -> str:
        said = f'"{self.wording}"' if self.wording else "A question with no standard wording"
        mark = (
            f" ({self.samples} sample question{'s' * (self.samples > 1)})" if self.samples else ""
        )
        return f"- {said}: asked {self.asked} times{mark}"


@dataclass(frozen=True)
class Page:
    """Everything the pulse prints, with the parts that may be shortened."""

    note: Note
    confusion: str
    asked: tuple[Asked, ...]
    revised: bool = False
    drop_summaries: int = 0  # from the lowest theme up
    one_question: bool = False
    short_actions: bool = False

    @property
    def title(self) -> str:
        week = self.note.ranking.week
        start = "Revised: " if self.revised else ""
        return f"{start}Groww Review Pulse: {week.label} ({date_range(week.start, week.end)})"

    def text(self) -> str:
        r = self.note.ranking
        lines = [
            self.title,
            f"{r.total_reviews} Play Store reviews, average {_star(r.total_avg)}. "
            f"{r.corpus_reviews} detailed reviews, average {_star(r.corpus_avg)}.",
        ]
        if r.widened:
            lines.append(
                f"Too few for one week, so themes use {r.window.weeks} weeks "
                f"({date_range(r.window.start, r.window.end)}): {r.classified} detailed reviews."
            )
        lines += ["", "TOP THEMES (share of detailed reviews)"]
        for i, stat in enumerate(r.top, 1):
            spike = ", spike" if stat.spike else ""
            lines.append(
                f"{i}. {stat.name}: {round(stat.share * 100)}% ({stat.count} reviews, "
                f"{stat.change}), {_star(stat.avg_rating)}{spike}"
            )
            if i <= len(r.top) - self.drop_summaries:
                lines.append(f"   {clean_model_text(self.note.summaries[stat.theme_id])}")
        lines += ["", "WHAT USERS SAID"]
        for q in self.note.quotes:
            said = f"{'…' * q.cut_before}“{' '.join(q.span.split())}”{'…' * q.cut_after}"
            lines.append(f"- {said} (★{q.rating})")
        lines += ["", "ACTION IDEAS"]
        for i, a in enumerate(self.note.actions, 1):
            why = "" if self.short_actions else f": {clean_model_text(a.rationale).rstrip('.')}"
            lines.append(f"{i}. {clean_model_text(a.title).rstrip('.')}{why}")
        lines += ["", "PRODUCT OR FEE CONFUSION", self.confusion, "", "REPEATED QUESTIONS"]
        shown = self.asked[:1] if self.one_question else self.asked[:2]
        lines += [a.line() for a in shown] or ["None asked 5 times this week."]
        if more := len(self.asked) - len(shown):
            lines.append(f"{more} more in the app")
        return "\n".join(lines)


def _star(value: float | None) -> str:
    return f"★{value:.1f}" if value is not None else "no rating"


def words(text: str) -> int:
    """Every token with a letter or digit, title included."""
    return word_count(text)


def fit(page: Page) -> Page:
    """Shorten in the order of section 11.2: summaries, then the second question, then the
    reasons for the actions. Quotes are never cut."""
    steps = [
        page,
        *(replace(page, drop_summaries=n) for n in (1, 2, 3)),
        replace(page, drop_summaries=3, one_question=True),
        replace(page, drop_summaries=3, one_question=True, short_actions=True),
    ]
    for step in steps:
        if words(step.text()) <= MAX_WORDS - REF_WORDS:
            return step
    raise PulseFailed(f"{words(steps[-1].text())} words, even when shortened")


def problems(text: str, note_quotes: Iterable[tuple[str, str]]) -> list[str]:
    """The last check before approval, on the stored text. `note_quotes`: (quote, review text)."""
    found = []
    if (n := words(text)) > MAX_WORDS - REF_WORDS:
        found.append(f"{n} words")
    if kinds := sorted({h.kind for h in guard.personal_data(text)}):
        found.append(f"personal data: {', '.join(kinds)}")
    quotes = list(note_quotes)
    if len(quotes) != 3:
        found.append(f"{len(quotes)} quotes")
    own = text
    for quote, review in quotes:
        if not quote or quote not in " ".join(review.split()) or quote not in text:
            found.append("a quote is not word for word in its review")
        if guard.advice_or_returns(quote, quote=True):
            found.append("a quote gives advice or mentions returns")
        own = own.replace(quote, "")
    if any(p != "opinion" for p in guard.advice_or_returns(own)):
        found.append("advice or returns in our own text")
    return found
