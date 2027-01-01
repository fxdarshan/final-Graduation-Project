"""KYC facts (set D): the file, the page checks on real excerpts, and the search."""

import json
import re
from datetime import date
from pathlib import Path

import pytest
import yaml

from supportdesk import guard
from supportdesk.corpus import fees, kyc, sources
from supportdesk.corpus.search import Found, Miss

ROOT = Path(__file__).parents[2]
FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2027, 1, 1)
CORPUS = fees.load(ROOT / "data", "kyc")
PAGES = {
    "amfi_kyc": sources.page_text((FIXTURES / "amfi_kyc.html").read_text("utf-8")),
    "sebi_kyc_faq": sources.normalise((FIXTURES / "sebi_kyc_faq.txt").read_text("utf-8")),
}


def rows(name):
    path = ROOT / "evals" / "datasets" / f"{name}.jsonl"
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line]


def ask(question):
    return kyc.search(CORPUS, question, config=ROOT / "config", today=TODAY)


# --- the facts ------------------------------------------------------------------------------------


def test_SC_5_every_kyc_fact_has_an_official_link_a_date_and_the_process_set():
    assert len(CORPUS.facts) >= 15
    for fact in CORPUS.facts:
        assert fact.id.startswith("kyc:") and fact.set == "process"
        assert fees.is_official(fact.source_url)
        assert fact.source_url.startswith(
            ("https://www.amfiindia.com/", "https://www.sebi.gov.in/")
        )
        assert isinstance(fact.as_of, date) and fact.source_name


def test_SC_5_only_sources_the_brief_allows():
    """Brief v2: AMC, AMFI, SEBI or Groww. A KYC registration agency is none of these."""
    hosts = {fees.urlsplit(s.url).netloc for s in CORPUS.sources.values()}
    assert hosts <= {"www.amfiindia.com", "www.sebi.gov.in"}


def test_each_fact_is_at_most_three_sentences_and_gives_no_advice():
    for fact in CORPUS.facts:
        assert len(re.findall(r"[.!?](?:\s|$)", fact.text)) <= 3, fact.id
        assert not guard.advice_or_returns(fact.text), fact.id


def test_every_number_in_a_fact_is_checked_on_its_page():
    for fact in CORPUS.facts:
        own = fact.id.split(":")[1]
        shown = " ".join(
            sources.normalise(" ".join(row))
            for c in CORPUS.checks
            if c.owner == own
            for row in c.show
        )
        for number in re.findall(r"\d+", fact.text):
            assert number in shown, (fact.id, number)


def test_KYC_01_no_fact_claims_to_know_a_persons_own_record():
    for fact in CORPUS.facts:
        assert not re.search(r"\byour (?:kyc|status|record)\b", fact.text, re.I), fact.id


def test_the_checks_match_the_real_pages():
    """Excerpts of the pages read on 1 Jan 2027. A check that never matched would prove nothing."""
    for item in CORPUS.checks:
        for row in item.show:
            assert sources.shows(PAGES[item.source], row), (item.owner, row)


def test_removing_a_checked_phrase_blocks():
    for item in CORPUS.checks:
        for row in item.show:
            changed = PAGES[item.source].replace(sources.normalise(row[-1]), "?")
            assert not sources.shows(changed, row), (item.owner, row)


def test_the_daily_check_reads_the_amfi_page_and_keeps_the_sebi_pdf(monkeypatch):
    read = []

    def fetch(url):
        read.append(url)
        return (FIXTURES / "amfi_kyc.html").read_text("utf-8")

    report = sources.check(CORPUS, fetch, "kyc")
    assert (report.code, report.passed) == (0, ["amfi_kyc"])
    assert read == [CORPUS.sources["amfi_kyc"].url]  # the dated PDF isn't fetched daily
    assert "## KYC pages: all pages agree" in report.markdown(CORPUS)


def test_the_daily_check_covers_both_files(tmp_path, monkeypatch):
    for name in ("fees", "kyc"):
        (tmp_path / f"{name}.yaml").write_text((ROOT / "data" / f"{name}.yaml").read_text("utf-8"))
    monkeypatch.setattr(sources, "fetch", lambda url, allowed: "<p>a changed page</p>")
    assert sources.main(["--data", str(tmp_path)]) == 3
    assert not (tmp_path / "kyc_checked.json").exists()

    monkeypatch.setattr(
        sources, "fetch", lambda url, allowed: (FIXTURES / "amfi_kyc.html").read_text("utf-8")
    )
    (tmp_path / "fees.yaml").unlink()
    assert sources.main(["--data", str(tmp_path)]) == 0
    assert "amfi_kyc" in json.loads((tmp_path / "kyc_checked.json").read_text())


def test_an_unapproved_file_is_reported_as_unapproved():
    assert yaml.safe_load((ROOT / "data" / "kyc.yaml").read_text("utf-8"))["approved"] is False
    assert CORPUS.approved is False


# --- search ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["kyc", "kyc_holdout", "kyc_fresh"])
def test_every_known_kyc_question(name):
    wrong = []
    for row in rows(name):
        result = ask(row["question"])
        got = result.fact.topic if isinstance(result, Found) else "not_covered"
        if got not in row["expect"]:
            wrong.append((row["id"], got))
    assert wrong == []


@pytest.mark.parametrize(
    "name",
    ["facts", "paraphrases", "general", "holdout", "fees", "fees_holdout", "advice", "performance"],
)
def test_questions_without_kyc_never_get_a_kyc_fact(name):
    hits = [r["question"] for r in rows(name) if isinstance(ask(r["question"]), Found)]
    assert hits == []


@pytest.mark.parametrize(
    ("question", "reason"),
    [
        ("How do I update my KYC in the Groww app?", "platform_steps"),
        ("Is there a fee for KYC?", "no_fee_stated"),
        ("What is Zerodha's KYC process?", "other_provider"),
        ("How long does KYC take?", "no_topic"),
        ("What is the exit load of HDFC Mid Cap Fund?", "no_kyc_named"),
    ],
)
def test_RL_6_a_miss_gives_its_reason_and_names_the_documents_searched(question, reason):
    result = ask(question)
    assert isinstance(result, Miss) and result.reason == reason
    assert result.searched == (
        "AMFI: Know Your Customer (KYC)",
        "SEBI: FAQs on KYC norms for the securities market (May 2024)",
    )


def test_KYC_03_a_question_about_ones_own_status_points_to_where_it_can_be_checked():
    found = ask("Can you check my KYC status?")
    assert found.fact.id == "kyc:kyc_not_verified"
    assert "check their own status" in found.fact.text
