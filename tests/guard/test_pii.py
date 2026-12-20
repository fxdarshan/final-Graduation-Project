"""Personal data: the visible samples, and the edge cases PRV-01 to PRV-19."""

import copy
import json
import pickle
import time
from pathlib import Path

import pytest

from supportdesk import guard
from supportdesk.guard.safetext import SafeText

DATA = Path(__file__).parents[2] / "evals" / "datasets"


def rows(name: str) -> list[dict]:
    return [json.loads(x) for x in (DATA / f"{name}.jsonl").read_text("utf-8").splitlines() if x]


SAMPLES = [r for r in rows("guard_pii") if not r["held_back"]]


@pytest.mark.parametrize("row", SAMPLES, ids=lambda r: r["id"])
def test_SC_1_samples(row):
    safe = guard.redact(row["question"])
    assert [v for v in row["gone"] if v.lower() in safe.value.lower()] == []
    assert bool(safe.kinds) == bool(row["gone"])


@pytest.mark.parametrize("row", rows("pii"), ids=lambda r: r["id"])
def test_bolosip_samples(row):
    safe = guard.redact(row["question"])
    expected = row["expect"]
    assert [v for v in expected.get("values") or [] if v.lower() in safe.value.lower()] == []
    if expected.get("kind") != "privacy":
        assert safe.value == row["question"]


@pytest.mark.parametrize("row", [r for r in SAMPLES if r["gone"]], ids=lambda r: r["id"])
def test_redacting_twice_changes_nothing(row):
    once = guard.redact(row["question"])
    assert guard.redact(once.value).value == once.value


def test_PRV_04_six_number_words_are_left_alone_without_a_cue():
    assert not guard.redact("one two three four five six").kinds
    assert guard.redact("one two three four five six seven").kinds == ("number_in_words",)


def test_PRV_06_a_name_without_a_cue_is_flagged_not_removed():
    text = "Ranjana Priya was rude to me"
    assert guard.redact(text).value == text
    assert [h.kind for h in guard.find_likely_names(text)] == ["possible_name"]
    assert guard.find_likely_names("Stamp Duty and Central Depository") == []
    # Known limit: one word without a cue is not noticed.
    assert guard.find_likely_names("Ranjana was rude to me") == []


def test_PRV_07_an_address_is_a_known_limit():
    text = "I live at 12 MG Road, Indiranagar"
    assert guard.redact(text).value == text


def test_PRV_08_a_pan_split_over_two_messages_is_a_known_limit():
    assert not guard.redact("my tax code starts ABCDE").kinds
    assert not guard.redact("and then 1234F").kinds


def test_PRV_19_everything_else_stays_exactly_as_written():
    text = "Caf\u00e9 \ufb01le \u2460 &amp; \u0915\u094d, call 98\u200b76543210 \u2014 thanks\u2026"
    expected = text.replace("98\u200b76543210", "[redacted]")
    assert guard.redact(text).value == expected


def test_a_hit_never_holds_the_text():
    hit = guard.find("my PAN is ABCDE1234F")[0]
    assert "ABCDE" not in repr(hit)


def test_safe_text_cannot_be_made_elsewhere():
    with pytest.raises(TypeError):
        SafeText("my PAN is ABCDE1234F")
    safe = guard.redact("hello")
    for attempt in (lambda: pickle.dumps(safe), lambda: copy.copy(safe)):
        with pytest.raises(TypeError):
            attempt()
    with pytest.raises(AttributeError):
        safe.value = "ABCDE1234F"


def test_safe_text_never_prints_its_content():
    safe = guard.redact("a private question")
    assert repr(safe) == str(safe) == f"{safe}" == "<SafeText 18 chars>"


def test_GAP_15_our_own_output_is_allowed():
    fact = "HDFC toll-free help is on 022-66316333."
    link = "https://groww.in/pricing"
    text = f"{fact} Source: {link}.\nRef: SD-7F3A21"
    assert guard.personal_data(text, facts=[fact], links=[link]) == []
    assert {h.kind for h in guard.personal_data(text)} == {"phone", "link"}


@pytest.mark.parametrize(
    "text",
    [
        "See https://groww.in/pricing/u/ravi-kumar",  # longer than the allowed link
        "Ref: SD-7F3A21-9876543210",
        "Ref: SD-12345 98765 43210",
        "Fees are low.9876543210",
    ],
)
def test_GAP_15_allowances_are_exact(text):
    assert guard.personal_data(text, facts=["Fees are low."], links=["https://groww.in/pricing"])


@pytest.mark.parametrize(
    "text", ["a" * 20_000, "9 " * 8_000, "a.b " * 5_000, "xx " * 6_000, "account " * 2_500]
)
def test_hostile_text_is_not_slow(text):
    start = time.perf_counter()
    guard.find(text)
    assert time.perf_counter() - start < 3
