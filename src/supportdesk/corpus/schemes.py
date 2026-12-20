"""BoloSIP's scheme facts in the same format as the fee facts (architecture section 8.1).

`data/corpus.json` stays as the daily refresh writes it. This only reads it.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from supportdesk.corpus.fees import CorpusError, Fact

# Who may be cited, and how far to trust them. Lower is better.
AUTHORITY = {
    "investor.sebi.gov.in": 1,
    "www.amfiindia.com": 2,
    "www.hdfcfund.com": 2,
    "www.camsonline.com": 2,
    "groww.in": 2,
}


def load(data: Path) -> tuple[Fact, ...]:
    chunks = json.loads((data / "corpus.json").read_text("utf-8"))["chunks"]
    facts = tuple(_fact(c) for c in chunks)
    if len({f.id for f in facts}) != len(facts):
        raise CorpusError("two scheme facts have the same id")
    return facts


def _fact(chunk: dict) -> Fact:
    link = urlsplit(chunk["source_url"])
    if link.scheme != "https" or link.netloc not in AUTHORITY:
        raise CorpusError(f"{chunk['id']}: {chunk['source_url']} is not allowed")
    return Fact(
        id=f"scheme:{chunk['id']}",
        set="scheme",
        topic=chunk["topic"],
        products=("mutual_fund",),
        text=chunk["text"],
        fact_key=f"scheme.{chunk['id']}",
        fact_value=chunk["text"],
        authority=AUTHORITY[link.netloc],
        source_url=chunk["source_url"],
        source_name=chunk["source_name"],
        valid_from=None,
        as_of=datetime.strptime(chunk["as_of"], "%d %b %Y").date(),
    )
