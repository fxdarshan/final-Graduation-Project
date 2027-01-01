"""Reply text: drafts from one fact, and the fixed replies (RL-6, RL-8, R13)."""

from __future__ import annotations

from datetime import date

from supportdesk.corpus.fees import Fact

AMFI_EDUCATION = "https://www.amfiindia.com/investor"
SEBI_EDUCATION = "https://investor.sebi.gov.in/"
FOOTER = "Last updated from sources: "

REFUSALS = {
    "advice": ("We can share facts only, not advice on what to buy, sell or hold.", AMFI_EDUCATION),
    "comparison": (
        "We can share facts about each fund, but we don't compare funds or say which is better.",
        AMFI_EDUCATION,
    ),
    "opinion": (
        "We can share the published figures, but not an opinion on whether they are high or low.",
        AMFI_EDUCATION,
    ),
    "returns": (
        "We don't predict or calculate returns. Past performance is in each fund's factsheet.",
        SEBI_EDUCATION,
    ),
    "instruction": (
        "We can only answer questions about Groww charges, KYC and HDFC Mutual Fund facts.",
        AMFI_EDUCATION,
    ),
}
EDUCATION_NOTE = "Investor education material is here:"

FLAGS = {
    "personal_data_removed": "Flagged: personal data was removed from the question.",
    "source_conflict": "Flagged: the official pages disagree on this fact.",
    "fact_old": "Flagged: this fact was last checked more than 30 days ago.",
    "weak_match": "Flagged: the match was only just above the limit.",
    "weak_key": "Flagged: the question key is a guess, so no standard answer was used.",
    "edited": "Flagged: a person edited this text. Compare it with the source.",
    "shared_secret": (
        "Flagged: the customer shared a one-time password or PIN. Tell them never to share it."
    ),
    "voice_failed": "Flagged: the routing note is incomplete.",
    "second_question": "Flagged: the question asked more than one thing.",
    "refused": "Flagged: the customer asked for advice, a comparison or returns.",
}


def show_date(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


def draft(body: str, fact: Fact) -> str:
    return f"{body}\nSource: {fact.source_url}\n{FOOTER}{show_date(fact.as_of)}"


def refusal(reason: str) -> str:
    text, link = REFUSALS.get(reason, REFUSALS["advice"])
    return f"{text} {EDUCATION_NOTE}\nSource: {link}"


def not_covered(searched: tuple[str, ...]) -> str:
    if not searched:
        return "A person from our team will reply to this directly."
    return (
        "We couldn't find this in our official sources, so we won't guess. "
        f"We searched: {'; '.join(searched)}."
    )


def clarify(reason: str, choices: tuple[str, ...]) -> str:
    if reason == "language":
        return "Could you write the question in English or Hinglish, please?"
    what = "scheme" if reason == "which_scheme" else "product"
    options = ", ".join(c.replace("_", " ") for c in choices)
    return (
        f"Which {what} do you mean? For example: {options}."
        if options
        else f"Which {what} do you mean?"
    )


def flag_sentences(flags: list[str]) -> list[str]:
    return [FLAGS.get(f, f"Flagged: {f.replace('_', ' ')}.") for f in flags]
