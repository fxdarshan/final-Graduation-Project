import json
from datetime import date
from pathlib import Path

import pytest

from supportdesk.corpus import fees, schemes

DATA = Path(__file__).parents[2] / "data"


def test_SC_5_every_scheme_fact_has_a_link_a_date_and_a_set():
    facts = schemes.load(DATA)
    assert len(facts) == len(json.loads((DATA / "corpus.json").read_text("utf-8"))["chunks"])
    for fact in facts:
        assert fact.set == "scheme" and fact.source_name
        assert fact.source_url.startswith("https://") and isinstance(fact.as_of, date)


def test_scheme_fee_and_kyc_facts_never_share_an_id_or_a_key():
    both = [*schemes.load(DATA), *fees.load(DATA).facts, *fees.load(DATA, "kyc").facts]
    assert len({f.id for f in both}) == len({f.fact_key for f in both}) == len(both)


def write(tmp_path, **change):
    chunk = json.loads((DATA / "corpus.json").read_text("utf-8"))["chunks"][0] | change
    (tmp_path / "corpus.json").write_text(json.dumps({"chunks": [chunk]}), "utf-8")
    return schemes.load(tmp_path)[0]


def test_SRC_08_a_new_check_date_keeps_the_hash(tmp_path):
    first = write(tmp_path).fact_hash
    assert write(tmp_path, as_of="01 Jan 2027").fact_hash == first
    assert write(tmp_path, text="Something else.").fact_hash != first


@pytest.mark.parametrize("url", ["http://groww.in/x", "https://groww.in.example.com/x"])
def test_SRC_14_lookalike_links_are_rejected(tmp_path, url):
    with pytest.raises(fees.CorpusError, match="not allowed"):
        write(tmp_path, source_url=url)
