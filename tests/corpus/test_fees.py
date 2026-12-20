"""Fee facts, the checks on official pages, conflicts and search: edge cases SRC-01 to SRC-18."""

import copy
import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from supportdesk.corpus import fees, sources
from supportdesk.corpus.search import Ask, Found, Miss, search

ROOT = Path(__file__).parents[2]
TODAY = date(2026, 12, 20)
RAW = yaml.safe_load((ROOT / "data" / "fees.yaml").read_text("utf-8"))
CORPUS = fees.build(RAW)


def rows(name):
    path = ROOT / "evals" / "datasets" / f"{name}.jsonl"
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line]


def ask(question, corpus=CORPUS, today=TODAY):
    return search(corpus, question, config=ROOT / "config", today=today)


def changed(edit):
    raw = copy.deepcopy(RAW)
    edit({f["id"]: f for f in raw["facts"]}, raw)
    return raw


def page_for(key, corpus=CORPUS):
    """A made-up page that shows everything the facts expect from this source."""
    parts = [" ".join(row) for c in corpus.checks if c.source == key for row in c.show]
    return "<p>" + "</p><p>".join(p + " " + "x " * sources.NEAR for p in parts) + "</p>"


# --- the facts ------------------------------------------------------------------------------------


def test_SC_5_every_fact_has_a_link_a_date_and_a_set():
    for fact in CORPUS.facts:
        assert fees.is_official(fact.source_url)
        assert fact.as_of and fact.source_name
        assert fact.set in fees.SETS


def test_the_real_file_is_valid_and_every_figure_is_proved():
    assert len(CORPUS.facts) == len({f.id for f in CORPUS.facts}) >= 30
    proved = {c.owner for c in CORPUS.checks}
    assert {f.id.split(":")[1] for f in CORPUS.facts} <= proved


def test_every_amount_in_a_fact_is_checked_on_a_page():
    """A typing mistake in the text must not survive: each figure is in one of its checks."""
    import re

    for fact in CORPUS.facts:
        own = fact.id.split(":")[1]
        shown = " ".join(
            sources.normalise(" ".join(row))
            for c in CORPUS.checks
            if c.owner == own
            for row in c.show
        )
        for figure in re.findall(r"₹[\d,.]*\d|\d[\d.]*%", sources.normalise(fact.text)):
            assert figure in shown, (fact.id, figure)


@pytest.mark.parametrize(
    "url",
    [
        "https://groww.in.example.com/pricing",
        "https://groww.in@example.com/pricing",
        "http://groww.in/pricing",
        "https://example.com/groww.in",
        "https://user@groww.in/pricing",
        "https://groww.in:8443/pricing",
    ],
)
def test_SRC_14_lookalike_links_are_rejected(url):
    assert not fees.is_official(url)
    with pytest.raises(fees.CorpusError, match="not allowed"):
        fees.build(changed(lambda f, raw: raw["sources"]["pricing"].update(url=url)))
    with pytest.raises(ValueError):
        sources.fetch(url, frozenset({url}))


def test_a_watched_page_is_never_cited():
    with pytest.raises(fees.CorpusError, match="only watched"):
        fees.build(changed(lambda f, raw: f["ddpi"].update(source="calculator")))


def test_a_fact_with_advice_in_it_is_rejected():
    with pytest.raises(fees.CorpusError, match="advice"):
        fees.build(
            changed(lambda f, raw: f["ddpi"].update(text="You should sell your shares now."))
        )


def test_SRC_08_only_the_last_checked_date_is_left_out_of_the_hash():
    def hash_of(edit):
        return {f.id: f.fact_hash for f in fees.build(changed(edit)).facts}["groww:ddpi"]

    same = hash_of(lambda f, raw: None)
    assert hash_of(lambda f, raw: raw.update(checked_on=date(2027, 1, 5))) == same
    assert hash_of(lambda f, raw: f["ddpi"].update(valid_from=date(2027, 1, 1))) != same
    assert hash_of(lambda f, raw: f["ddpi"].update(text="DDPI costs ₹150 plus GST.")) != same


def test_SRC_07_an_announced_fee_waits_for_its_start_date():
    def announce(f, raw):
        new = {**f["ddpi"], "id": "ddpi_2027", "text": "Groww's DDPI charge is ₹150 plus GST.",
               "value": "150 INR + GST", "valid_from": date(2027, 1, 1)}  # fmt: skip
        raw["facts"].append(new)

    corpus = fees.build(changed(announce))
    assert "₹100" in ask("What is the DDPI fee?", corpus, date(2026, 12, 31)).fact.text
    assert "₹150" in ask("What is the DDPI fee?", corpus, date(2027, 1, 1)).fact.text
    assert not [c for c in corpus.conflicts(date(2027, 1, 1)) if c.fact_key == "groww.ddpi"]


def test_SRC_16_facts_over_30_days_old_are_marked():
    fact = CORPUS.facts[0]
    assert not fact.is_old(date(2027, 1, 19))
    assert fact.is_old(date(2027, 1, 20))


# --- conflicts ------------------------------------------------------------------------------------


def test_SRC_09_the_two_known_conflicts_are_reported_and_the_trusted_page_is_used():
    found = {c.fact_key: c for c in CORPUS.conflicts(TODAY)}
    assert set(found) == {"exchange.transaction.nse.equity", "groww.dp_charge.delivery"}
    assert found["exchange.transaction.nse.equity"].used == "0.00307%"
    assert "18.25 INR + GST" in {v for v, _ in found["groww.dp_charge.delivery"].values}
    assert "₹20" in ask("What are DP charges?").fact.text


def test_SRC_10_equally_trusted_pages_that_disagree_give_no_answer():
    def disagree(f, raw):
        raw["statements"].append({"key": "groww.ddpi", "value": "150 INR", "source": "pricing_fno"})

    corpus = fees.build(changed(disagree))
    conflict = {c.fact_key: c for c in corpus.conflicts(TODAY)}["groww.ddpi"]
    assert conflict.used is None
    assert isinstance(ask("What is the DDPI fee?", corpus), Miss)


def test_SRC_11_different_products_are_not_a_conflict():
    assert not [c for c in CORPUS.conflicts(TODAY) if ".stt." in c.fact_key]


# --- the pages ------------------------------------------------------------------------------------


def read_all(url, edit=lambda key, page: page):
    key = next(k for k, s in CORPUS.sources.items() if s.url == url)
    return edit(key, page_for(key))


def test_pages_that_still_agree_pass():
    report = sources.check(CORPUS, read_all)
    assert (report.code, report.missing, report.unread) == (0, [], {})


def test_removing_a_required_figure_blocks():
    """Exit checklist: for every check of every page."""
    for item in CORPUS.checks:
        if CORPUS.sources[item.source].static:
            continue
        for row in item.show:
            text = sources.page_text(page_for(item.source))
            assert sources.shows(text, row)
            assert not sources.shows(text.replace(sources.normalise(row[-1]), "?"), row)


def test_SRC_01_an_unreachable_page_is_not_a_changed_fee():
    def read(url):
        if "pricing" in url:
            raise sources.Unreadable("curl error 28")
        return read_all(url)

    report = sources.check(CORPUS, read)
    assert report.code == 1
    assert set(report.unread) == {"pricing", "pricing_fno", "pricing_mf"}


def test_SRC_02_a_login_page_counts_as_a_failed_check():
    report = sources.check(CORPUS, lambda url: "<h1>Please log in</h1>")
    assert report.code == 3
    assert report.passed == []
    assert "BLOCKED" in report.markdown(CORPUS)


def test_SRC_05_the_dp_charge_changes_while_20_rupees_stays_elsewhere():
    page = "Brokerage ₹20 DP charges (per sell transaction) Groww: ₹{} Pledge ₹20"
    row = ("DP charges (per sell transaction)", "Groww: ₹16.5")
    assert sources.shows(sources.page_text(page.format("16.5")), row)
    assert not sources.shows(sources.page_text(page.format("18.5")), row)


@pytest.mark.parametrize("same", ["₹ 16.50", "Rs 16.5", "Rs. 16.50", "INR 16.5", "₹16.5"])
def test_SRC_06_amounts_written_differently_are_equal(same):
    assert sources.normalise(f"Groww: {same}") == "groww: ₹16.5"


@pytest.mark.parametrize("other", ["₹200", "₹20.5", "₹20,000", "₹120", "₹2"])
def test_SRC_06_other_amounts_are_not(other):
    assert not sources.shows(sources.normalise(f"Brokerage {other}"), ("Brokerage", "₹20"))


def test_the_nearest_figure_counts_not_a_later_one():
    text = sources.normalise("STT intraday 0.05% SELL " + "word " * 60 + "0.025%")
    assert not sources.shows(text, ("STT", "0.025%"))


def test_SRC_13_a_redirect_to_another_address_is_refused(monkeypatch):
    url = CORPUS.sources["pricing"].url

    class Done:
        returncode = 0
        stdout = b"<p>page</p>\nhttps://groww.in/new-pricing"

    monkeypatch.setattr(sources.subprocess, "run", lambda *a, **k: Done)
    with pytest.raises(sources.Unreadable, match="redirects"):
        sources.fetch(url, frozenset({url}))


def test_the_dates_move_only_for_pages_that_agree(tmp_path, monkeypatch, capsys):
    (tmp_path / "fees.yaml").write_text((ROOT / "data" / "fees.yaml").read_text("utf-8"), "utf-8")

    def fetch(url, allowed):
        if url.endswith("/pricing"):
            raise sources.Unreadable("curl error 28")
        return read_all(url)

    monkeypatch.setattr(sources, "fetch", fetch)
    assert sources.main(["--data", str(tmp_path)]) == 1
    seen = json.loads((tmp_path / "fees_checked.json").read_text())
    assert "pricing" not in seen and "pricing_fno" in seen
    monkeypatch.setattr(sources, "fetch", lambda url, allowed: "changed")
    (tmp_path / "fees_checked.json").unlink()
    assert sources.main(["--data", str(tmp_path)]) == 3
    assert not (tmp_path / "fees_checked.json").exists()


# --- search ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["fees", "fees_holdout", "fees_fresh"])
def test_every_known_fee_question(name):
    wrong = []
    for row in rows(name):
        result = ask(row["question"])
        got = {Ask: "clarify", Miss: "not_covered"}.get(type(result))
        got = got or result.fact.id.split(":")[1]
        if got not in row["expect"]:
            wrong.append((row["id"], got))
    assert wrong == []


@pytest.mark.parametrize(
    "name",
    ["facts", "paraphrases", "general", "ambiguous", "holdout", "holdout2", "variants"],
)
def test_FND_10_fund_questions_never_get_a_groww_fee(name):
    hits = [r["question"] for r in rows(name) if not isinstance(ask(r["question"]), Miss)]
    assert hits == []


def test_GAP_03_the_product_is_asked_for_when_the_fee_depends_on_it():
    assert ask("What is the STT?") == Ask("stt", ("delivery", "intraday", "futures", "options"))
    assert isinstance(ask("Is there a pledge charge?"), Found)


def test_RL_6_a_miss_names_what_was_searched():
    assert ask("Is there a fee to withdraw money to my bank?").searched == ("platform", "regulator")
    assert ask("What is Zerodha's DP charge?").reason == "other_provider"


def test_the_to_show_question():
    found = ask("Why was I charged when I sold shares?")
    assert "₹16.5" in found.fact.text
    assert found.fact.source_url.startswith("https://groww.in/help/")
