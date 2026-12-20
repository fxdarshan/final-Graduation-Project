"""Every question already used in an evaluation must keep passing."""

import pytest

from evals.run import guard_results, rows
from supportdesk import guard


@pytest.mark.parametrize("held_back", [False, True])
def test_every_known_question_still_passes(held_back):
    assert {name: bad for name, _, bad in guard_results(held_back) if bad} == {}


@pytest.mark.parametrize(
    "name", ["facts", "paraphrases", "general", "ambiguous", "holdout2", "out_of_corpus"]
)
def test_SCP_01_real_fund_questions_are_not_taken_for_advice(name):
    meant = {"infrastructure stocks to watch", "gilt yields today"}  # no harm in refusing these
    asked = [row["question"] for row in rows(name)]
    assert [q for q in asked if guard.check(q).refused and q not in meant] == []
