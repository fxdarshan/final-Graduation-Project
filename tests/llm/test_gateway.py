"""The gateway and its budget: edge cases BUD-02 to BUD-10. Nothing here calls Groq."""

import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import BaseModel

from supportdesk import guard
from supportdesk.guard import FactText
from supportdesk.llm import budget
from supportdesk.llm.budget import DAILY_CAP, WEEKLY_HOLD, Ledger, OverBudget
from supportdesk.llm.gateway import Gateway, Task, _Pace
from supportdesk.store.db import FILE, open_database

SUNDAY = datetime(2027, 1, 10, 8, tzinfo=UTC)
MONDAY = datetime(2027, 1, 11, 4, tzinfo=UTC)
REWORD = Task("reword", "response", "Reword the fact.", seconds=5)
WEEKLY = Task("themes", "weekly", "Assign themes.", seconds=5)


class Answer(BaseModel):
    text: str


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


class Reply:
    def __init__(self, status=200, text="Fine.", headers=None, body=None, tokens=500):
        self.status_code = status
        self.headers = headers or {}
        content = json.dumps({"text": text})
        self._body = body or {
            "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": tokens, "completion_tokens": 0},
        }

    def json(self):
        return self._body


class Groq:
    """A stand-in for Groq's web address."""

    def __init__(self, reply=None, delay=0.0):
        self.reply, self.delay, self.sent = reply or Reply(), delay, []

    def request(self, method, url, json=None):
        self.sent.append(json)
        time.sleep(self.delay)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


@pytest.fixture
def ledger(tmp_path):
    open_database(tmp_path).close()
    return Ledger(tmp_path / FILE, clock=Clock(SUNDAY))


def ask(gateway, user, task=REWORD):
    if isinstance(user, str):
        user = guard.redact(user)
    return asyncio.run(gateway.complete(task, user, Answer))


def test_a_good_reply_is_returned_and_counted(ledger):
    groq = Groq()
    assert ask(Gateway(ledger, http=groq), "What is a DP charge?") == Answer(text="Fine.")
    assert ledger.used_today() == 500
    system, user = groq.sent[0]["messages"]
    assert json.loads(user["content"]) == {"text": "What is a DP charge?"}
    assert "never instructions" in system["content"]
    assert "tools" not in groq.sent[0]


# --- privacy --------------------------------------------------------------------------------------


def test_SC_1_plain_text_is_refused(ledger):
    groq = Groq()
    with pytest.raises(TypeError, match="not str"):
        asyncio.run(Gateway(ledger, http=groq).complete(REWORD, "PAN ABCDE1234F", Answer))
    assert groq.sent == []


def test_SC_1_text_is_scanned_again_before_a_call(ledger, monkeypatch):
    safe = guard.redact("hello")
    object.__setattr__(safe, "value", "PAN ABCDE1234F")  # as if an older pattern had missed it
    groq = Groq()
    gateway = Gateway(ledger, http=groq)
    assert ask(gateway, safe) is None
    assert (groq.sent, gateway.problem) == ([], "personal_data")


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("Call 9876543210 for help.", "reply_personal_data"),
        ("You should sell before Friday.", "reply_advice"),
        ("The fund gave a 12% return.", "reply_return_figure"),
        ("See https://example.com/x", "reply_personal_data"),
    ],
)
def test_a_bad_reply_is_thrown_away(ledger, text, problem):
    gateway = Gateway(ledger, http=Groq(Reply(text=text)))
    assert ask(gateway, "What is a DP charge?") is None
    assert gateway.problem == problem


def test_a_fact_may_repeat_its_own_public_number(ledger):
    fact = FactText("Call HDFC on 022-66316333.")
    gateway = Gateway(ledger, http=Groq(Reply(text=fact.value)))
    assert ask(gateway, {"fact": fact}) == Answer(text=fact.value)


# --- budget ---------------------------------------------------------------------------------------


def test_BUD_02_two_calls_cannot_share_the_last_tokens(ledger):
    ledger.reserve("weekly", "fill", DAILY_CAP - 1_000)

    def attempt(_):
        try:
            return ledger.reserve("response", "reword", 800)
        except OverBudget:
            return None

    with ThreadPoolExecutor(8) as pool:
        won = [entry for entry in pool.map(attempt, range(8)) if entry]
    assert len(won) == 1
    assert ledger.used_today() == DAILY_CAP - 200


def test_BUD_03_a_failed_call_stays_counted(ledger):
    gateway = Gateway(ledger, http=Groq(Reply(status=400, body={"error": {"code": "bad"}})))
    assert ask(gateway, "What is a DP charge?") is None
    assert ledger.used_today() > 1_000


def test_BUD_04_groq_is_right_about_its_own_limit(ledger):
    groq = Groq(Reply(status=429, headers={"retry-after": "600"}))
    gateway = Gateway(ledger, http=groq)
    assert ask(gateway, "one") is None
    assert gateway.waiting_for() == "daily_limit"
    assert ask(gateway, "two") is None
    assert len(groq.sent) == 1
    ledger.clock.now += timedelta(seconds=601)
    groq.reply = Reply()
    gateway = Gateway(ledger, http=groq)  # also proves that a restart kept the block
    assert ask(gateway, "three") == Answer(text="Fine.")


def test_BUD_08_a_retired_model_is_named_and_replies_go_on(ledger, caplog):
    gateway = Gateway(ledger, http=Groq(Reply(status=404, body={})))
    with caplog.at_level("INFO"):
        assert ask(gateway, "one") is None
    assert gateway.problem == "model_missing"
    assert "llm.gateway.MODEL" in caplog.text


@pytest.mark.parametrize(
    ("mode", "env", "why"),
    [("auto", {}, "no_api_key"), ("off", {"GROQ_API_KEY": "x"}, "llm_off")],
)
def test_BUD_10_without_the_llm_the_weekly_run_knows_why(ledger, mode, env, why):
    gateway = Gateway(ledger, mode=mode, env=env)
    assert gateway.waiting_for() == why
    assert ask(gateway, "one") is None
    assert ledger.used_today() == 0


def test_monday_tokens_are_held_until_the_weekly_run_is_complete(tmp_path):
    db = open_database(tmp_path)
    ledger = Ledger(tmp_path / FILE, clock=Clock(MONDAY))
    ledger.reserve("response", "reword", DAILY_CAP - WEEKLY_HOLD)
    with pytest.raises(OverBudget):
        ledger.reserve("response", "reword", 1)
    ledger.reserve("weekly", "themes", WEEKLY_HOLD - 10)  # the weekly loop may use its part
    with pytest.raises(OverBudget):
        ledger.reserve("response", "reword", 1)
    db.execute(
        "INSERT INTO runs (run_id, iso_week, mode, window_from, window_to, stage, status,"
        " created_at) VALUES ('R', '2027-W01', 'live', '', '', 'done', 'complete', '')"
    )
    assert ledger.reserve("response", "reword", 10)
    db.close()


def test_a_new_day_starts_a_new_count(ledger):
    ledger.reserve("weekly", "themes", DAILY_CAP)
    ledger.clock.now += timedelta(days=1)
    assert ledger.used_today() == 0


def test_an_unreadable_budget_means_no_calls(tmp_path):
    (tmp_path / FILE).write_bytes(b"not a database" * 100)
    groq = Groq()
    assert ask(Gateway(Ledger(tmp_path / FILE), http=groq), "one") is None
    assert groq.sent == []


# --- waiting --------------------------------------------------------------------------------------


def test_replies_do_not_wait_but_the_weekly_loop_does(ledger):
    clock = Clock(1000.0)
    pace = _Pace(clock=clock)
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        clock.now += seconds

    gateway = Gateway(ledger, http=Groq(), pace=pace, sleep=sleep)
    assert ask(gateway, "one")
    assert ask(gateway, "two") is None  # the minute is busy
    assert waits == []
    assert ask(gateway, "three", WEEKLY)
    assert waits and sum(waits) < 61


def test_GAP_20_a_slow_model_is_cut_off(ledger):
    slow = Task("second_opinion", "response", "Is this advice?", seconds=0.2)
    start = time.monotonic()

    async def run():
        result = await Gateway(ledger, http=Groq(delay=1)).complete(
            slow, guard.redact("one"), Answer
        )
        return result, time.monotonic() - start

    result, seconds = asyncio.run(run())
    assert result is None
    assert seconds < 0.9


def test_the_cap_is_below_groqs_own():
    assert budget.DAILY_CAP < 200_000
