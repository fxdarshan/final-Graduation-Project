"""How often the confusion rules agree with the hand labels (P5.3). Needs the real reviews.

    python -m evals.fee_confusion [dataset] [database]

The label files hold the start of each review's id, never its text.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

from supportdesk.weekly.confusion import FEE_THEME, PROCESS, tag

SETS = Path(__file__).parent / "datasets"


def measure(db: sqlite3.Connection, dataset: str) -> dict:
    rows = [json.loads(x) for x in (SETS / f"{dataset}.jsonl").read_text("utf-8").splitlines()]
    wrong, topic_right, both = [], 0, 0
    for row in rows:
        text, rating, theme = db.execute(
            "SELECT r.text, r.rating, a.theme_id FROM reviews r LEFT JOIN assignments a"
            " USING (review_key) WHERE r.review_key LIKE ?", (row["review"] + "%",)
        ).fetchone()  # fmt: skip
        tags = [
            t for t in tag(text, rating, fee_theme=theme == FEE_THEME) if t.topic not in PROCESS
        ]
        said = any(t.confused for t in tags)
        if said != row["confusion"]:
            wrong.append((row["review"], "missed" if row["confusion"] else "extra"))
        elif said:
            both += 1
            topic_right += row["topic"] in [t.topic for t in tags]
    right = len(rows) - len(wrong)
    return {
        "labelled": len(rows), "agree": right, "share": round(right / len(rows), 3),
        "confused_in_labels": sum(r["confusion"] for r in rows),
        "missed": sum(w == "missed" for _, w in wrong),
        "extra": sum(w == "extra" for _, w in wrong),
        "topic_right": f"{topic_right} of {both}", "disagree": wrong,
    }  # fmt: skip


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "fee_confusion"
    path = Path(sys.argv[2] if len(sys.argv) > 2 else "data/local/supportdesk.db")
    print(json.dumps(measure(sqlite3.connect(path), name), indent=1))
