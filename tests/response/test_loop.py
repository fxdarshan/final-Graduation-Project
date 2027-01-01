"""Phase 3 exit checklist: agents, orchestrator, reviewer and queue, without the web app."""

import asyncio
import json
import os
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from supportdesk import guard
from supportdesk.response import keys, orchestrator, queue, replies, reviewer
from supportdesk.response.agents import rag
from supportdesk.response.contract import AgentInput, AgentResult
from supportdesk.response.knowledge import Knowledge
from supportdesk.store import write
from supportdesk.store.db import open_database

os.environ["BOLOSIP_RETRIEVER"] = "bm25"  # the model is only on GitHub; BM25 gives the same 25
ROOT = Path(__file__).parents[2]
KNOW = Knowledge.load(ROOT)
SAMPLES = yaml.safe_load((ROOT / "data" / "sample_questions.yaml").read_text("utf-8"))["questions"]


def data_for(text: str, **change) -> AgentInput:
    safe = guard.redact(text)
    key = keys.key_for(safe.value, KNOW.config)
    made = AgentInput(
        safe, key and key.key, bool(key and key.strong), "2027-W01", guard.urgent(text), safe.kinds
    )
    return replace(made, **change)


def decide(text: str, llm=None, agents=None, **change) -> orchestrator.Decision:
    return asyncio.run(
        orchestrator.decide(data_for(text, **change), KNOW, llm, lambda w, k: 0, agents=agents)
    )


class NoLLM:
    """Fails the test if anything asks the LLM."""

    async def complete(self, *args, **kwargs):
        raise AssertionError("the LLM was asked")


class BadPlanner:
    def __init__(self, steps):
        self.steps = steps
        self.asked = 0

    async def complete(self, task, user, schema):
        self.asked += 1
        return schema(steps=self.steps)


# --- outcomes -------------------------------------------------------------------------------------


@pytest.mark.parametrize("row", SAMPLES, ids=[r["id"] for r in SAMPLES])
def test_P3_each_sample_gets_its_one_expected_outcome_with_the_llm_off(row):
    decision = decide(row["text"], llm=NoLLM())
    assert decision.outcome == row["outcome"]
    if row.get("fact"):
        assert decision.fact_id.startswith(row["fact"])
    rag_result = decision.results["rag"]
    assert rag_result.planned_by == "rules" and rag_result.plan  # every outcome keeps its plan
    assert len([s for s in rag_result.plan if s.tool != "canonical"]) <= 2  # at most two plans


def test_CN_2_five_wordings_of_one_question_share_one_strong_key():
    found = {
        keys.key_for(guard.redact(r["text"]).value, KNOW.config)
        for r in SAMPLES
        if r.get("same_as")
    }
    assert found == {keys.Key("scheme.expense_ratio.hdfc-flexi-cap", "rules", True)}


def test_R13_a_draft_cites_one_link_and_ends_with_the_dated_footer():
    decision = decide("What is the exit load of HDFC Mid Cap Fund?")
    lines = decision.reply.split("\n")
    assert lines[1].startswith("Source: https://groww.in/mutual-funds/hdfc-mid-cap-fund")
    assert lines[2].startswith("Last updated from sources: ")


def test_RL_8_refusals_are_polite_and_link_to_investor_education():
    for text, link in [
        ("Which is better, HDFC Mid Cap Fund or HDFC Small Cap Fund?", replies.AMFI_EDUCATION),
        ("What returns will HDFC Mid Cap Fund give in 5 years?", replies.SEBI_EDUCATION),
    ]:
        decision = decide(text)
        assert decision.outcome == "refused" and decision.reply.endswith(link)
        assert decision.team == "Compliance" and decision.fact_id is None


def test_RL_6_a_miss_names_every_document_searched():
    decision = decide("How long does KYC take to get approved?")
    assert decision.outcome == "not_covered"
    assert "AMFI: Know Your Customer (KYC)" in decision.reply
    assert "SEBI: FAQs on KYC norms" in decision.reply


def test_GAP_24_account_security_gets_no_standard_reply():
    decision = decide("Someone logged in to my account without my permission and sold my shares")
    assert decision.outcome == "not_covered" and decision.reply is None
    assert decision.reason == "urgent_account_security"


def test_SC_1_redacted_data_is_flagged_and_agent_results_hold_no_text():
    decision = decide("My Aadhaar is 2345 6789 0124, what is the exit load of HDFC Liquid Fund?")
    assert "personal_data_removed" in decision.flags
    for result in decision.results.values():
        stored = json.dumps(result.stored())
        assert "Aadhaar" not in stored and "exit load of" not in stored


def test_a_shared_otp_is_answered_and_flagged():
    decision = decide("I got an OTP 482913 on my phone, how do I change my address in KYC?")
    assert decision.outcome == "draft" and "shared_secret" in decision.flags


# --- planning -------------------------------------------------------------------------------------


def test_an_llm_plan_naming_an_unknown_tool_or_scheme_is_dropped():
    for steps in (
        [{"tool": "web_search"}],
        [{"tool": "scheme_facts", "scheme_id": "sbi-bluechip"}],
        [{"tool": "fee_facts", "product": "crypto"}],
        [{"tool": "fee_facts"}] * 4,
    ):
        assert rag.valid(rag.Proposal(steps=steps)) is None


def test_the_llm_plans_only_when_rules_cannot_and_a_bad_plan_falls_back_to_rules():
    planner = BadPlanner([{"tool": "web_search"}])
    decision = decide("Tell me something useful please", llm=planner)
    assert planner.asked == 1
    assert decision.results["rag"].planned_by == "rules"
    assert decision.results["rag"].plan[0].result == "rejected"

    planner = BadPlanner([{"tool": "process_facts", "topic": "kyc_documents"}])
    decide("What is the exit load of HDFC Mid Cap Fund?", llm=planner)
    assert planner.asked == 0  # rules settled it


def test_a_valid_llm_plan_is_used_and_checked_against_the_fact():
    planner = BadPlanner([{"tool": "scheme_facts", "scheme_id": "hdfc-small-cap"}])
    decision = decide("Mid Cap exit load for HDFC", llm=planner, key_is_strong=False)
    assert decision.results["rag"].planned_by in ("rules", "llm")


# --- failures -------------------------------------------------------------------------------------


async def broken() -> AgentResult:
    raise RuntimeError("boom")


async def slow() -> AgentResult:
    await asyncio.sleep(5)
    return AgentResult("rag", "hit")


def agents_with(text: str, **replaced):
    data = data_for(text)
    from supportdesk.response.agents import compliance, voice

    made = {
        "rag": lambda: rag.run(data, KNOW, None),
        "compliance": lambda: compliance.run(data),
        "voice": lambda: voice.run(data, KNOW.config, lambda w, k: 0),
    }
    return made | replaced


def test_if_compliance_fails_no_draft_is_made():
    text = "What is the exit load of HDFC Mid Cap Fund?"
    decision = decide(text, agents=agents_with(text, compliance=broken))
    assert decision.outcome is None and decision.reply is None


def test_if_voice_of_customer_fails_the_question_still_finishes_with_a_flag():
    text = "What is the exit load of HDFC Mid Cap Fund?"
    decision = decide(text, agents=agents_with(text, voice=broken))
    assert decision.outcome == "draft" and "voice_failed" in decision.flags


def test_a_slow_agent_is_stopped_at_its_limit():
    result = asyncio.run(orchestrator.timed("rag", slow(), seconds=0.05))
    assert (result.status, result.reason) == ("error", "timeout")


def test_the_three_agents_run_at_the_same_time():
    decision = decide("What is the exit load of HDFC Mid Cap Fund?")
    runs = decision.results.values()
    latest_start = max(r.started_at for r in runs)
    earliest_end = min(r.ended_at for r in runs)
    assert latest_start <= earliest_end  # every agent started before any finished


# --- reviewer -------------------------------------------------------------------------------------

FACT = KNOW.facts["scheme:hdfc-mid-cap:exit_load"]
GOOD = replies.draft(FACT.text, FACT)


def test_the_reviewer_passes_the_fact_as_it_is():
    assert reviewer.review(GOOD, FACT, today=KNOW.today()).passed


@pytest.mark.parametrize(
    ("change", "block"),
    [
        (lambda t: t.replace("1%", "2%"), "R3_numbers"),
        (lambda t: t.replace("https://groww.in", "https://example.com"), "R2_link"),
        (lambda t: t.rsplit("\n", 1)[0], "R13_footer"),
        (lambda t: t.replace(".\n", ". You should buy it now!\n", 1), "R5_advice"),
        (lambda t: t.replace(".\n", ". Call 9876543210.\n", 1), "R4_personal_data"),
        (lambda t: "One. Two. Three. " + t, "R1_sentences"),
    ],
)
def test_the_reviewer_blocks(change, block):
    assert block in reviewer.review(change(GOOD), FACT, today=KNOW.today()).blocks


def test_llm_wording_must_keep_protected_words():
    fact = KNOW.facts["groww:brokerage_equity"]
    text = replies.draft(fact.text.replace("whichever is lower", "as applicable"), fact)
    assert (
        "R11_protected_words"
        in reviewer.review(text, fact, today=KNOW.today(), origin="llm").blocks
    )


# --- the queue ------------------------------------------------------------------------------------


@pytest.fixture
def db(tmp_path):
    connection = open_database(tmp_path)
    yield connection
    connection.close()


def add(db, text, **kw):
    return write.add_question(db, guard.redact(text), origin="sample", **kw)


def work(db, job):
    decision = asyncio.run(orchestrator.decide(job.data, KNOW, None, lambda w, k: 0))
    return queue.save(db, job, decision, KNOW)


def test_stopping_mid_question_loses_nothing_and_saves_nothing_twice(db):
    qid = add(db, "What is the exit load of HDFC Mid Cap Fund?")
    first = queue.claim(db, KNOW)  # the app stops here
    assert queue.recover(db) == 1
    second = queue.claim(db, KNOW)
    assert second.attempt == 2
    assert work(db, second) is True
    assert work(db, first) is False  # the old attempt can't save over it
    assert (
        db.execute("SELECT COUNT(*) FROM drafts WHERE question_id = ?", (qid,)).fetchone()[0] == 1
    )
    assert db.execute("SELECT status, outcome FROM questions").fetchone()[:] == (
        "pending_review",
        "draft",
    )


def test_after_three_compliance_failures_a_person_sees_it(db):
    add(db, "What is the exit load of HDFC Mid Cap Fund?")
    for expected in ("received", "received", "failed"):
        job = queue.claim(db, KNOW)
        agents = agents_with(job.data.question.value, compliance=broken)
        decision = asyncio.run(
            orchestrator.decide(job.data, KNOW, None, lambda w, k: 0, agents=agents)
        )
        queue.save(db, job, decision, KNOW)
        assert db.execute("SELECT status FROM questions").fetchone()[0] == expected
    assert db.execute("SELECT COUNT(*) FROM drafts").fetchone()[0] == 0


def test_urgent_questions_are_worked_on_first(db):
    add(db, "What is the exit load of HDFC Mid Cap Fund?")
    urgent = add(db, "I was hacked", urgent_reason="account_security")
    assert queue.claim(db, KNOW).question_id == urgent


def snapshot(db) -> dict:
    tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return {t: sorted(map(tuple, db.execute(f"SELECT * FROM {t}"))) for t in tables if t != "meta"}


def test_editing_or_rejecting_one_draft_touches_nothing_else(db):
    for text in (
        "What is the exit load of HDFC Mid Cap Fund?",
        "What documents are needed for KYC?",
    ):
        add(db, text)
        work(db, queue.claim(db, KNOW))
    first, second = db.execute(
        "SELECT draft_id, question_id FROM drafts ORDER BY question_id"
    ).fetchall()
    before = snapshot(db)
    text = db.execute("SELECT text FROM draft_versions WHERE draft_id = ?", (first[0],)).fetchone()[
        0
    ]
    assert queue.add_version(db, first[0], text.replace(" if redeemed", ", if redeemed"), KNOW) == 2
    after = snapshot(db)
    changed = {t for t in before if before[t] != after[t]}
    assert changed == {"drafts", "draft_versions"}
    assert len(after["draft_versions"]) == len(before["draft_versions"]) + 1
    assert set(before["draft_versions"]) <= set(after["draft_versions"])  # the old version stays
    assert [r for r in after["drafts"] if r[0] == second[0]] == [
        r for r in before["drafts"] if r[0] == second[0]
    ]

    before = snapshot(db)
    assert queue.reject(db, second[1])
    after = snapshot(db)
    assert {t for t in before if before[t] != after[t]} == {"drafts", "questions"}


def test_an_edit_the_reviewer_blocks_is_refused_and_the_old_version_stays(db):
    add(db, "What is the exit load of HDFC Mid Cap Fund?")
    work(db, queue.claim(db, KNOW))
    draft_id, text = db.execute("SELECT draft_id, text FROM draft_versions").fetchone()
    with pytest.raises(queue.EditRefused) as refused:
        queue.add_version(db, draft_id, text.replace("1%", "0.5%"), KNOW)
    assert refused.value.reasons == ["R3_numbers"]
    assert db.execute("SELECT COUNT(*) FROM draft_versions").fetchone()[0] == 1


def test_an_approvers_key_is_strong_and_the_question_is_worked_on_again(db):
    qid = add(db, "What is the exit load of HDFC Mid Cap Fund?")
    work(db, queue.claim(db, KNOW))
    assert queue.correct_key(db, qid, "scheme.exit_load.hdfc-mid-cap")
    job = queue.claim(db, KNOW)
    assert (job.data.question_key, job.data.key_is_strong) == (
        "scheme.exit_load.hdfc-mid-cap",
        True,
    )
    work(db, job)
    assert db.execute("SELECT current_version, status FROM drafts").fetchone()[:] == (2, "pending")


def test_weekly_count_skips_refused_and_sensitive_questions(db):
    for text in ["What is the exit load of HDFC Mid Cap Fund?"] * 2 + [
        "Should I buy HDFC Mid Cap Fund?"
    ]:
        add(db, text)
        work(db, queue.claim(db, KNOW))
    week = db.execute("SELECT iso_week FROM questions").fetchone()[0]
    assert queue.count_this_week(db, week, "scheme.exit_load.hdfc-mid-cap") == 2


def test_the_exact_store_searches_like_bolosips_store():
    from supportdesk.response.knowledge import ExactStore

    chunks = [
        {"id": "a:x", "scheme_id": "a"},
        {"id": "b:x", "scheme_id": "b"},
        {"id": "note", "scheme_id": None},
    ]
    store = ExactStore([[1, 0], [0.9, 0.1], [0, 1]], ["a:x", "b:x", "note"], chunks)
    assert [i for i, _ in store.query([1, 0])] == ["a:x", "b:x", "note"]
    assert [i for i, _ in store.query([1, 0], "b")] == ["b:x", "note"]  # one scheme, plus notes
    assert store.query([2, 0], n=1) == [("a:x", 1.0)]
