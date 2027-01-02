"""Move Pulse's reviews across, once (P5.2). The old database is opened read-only.

    python -m supportdesk.weekly export "<path to pulse.db>"    writes the file below
    python -m supportdesk.weekly load data/imports/pulse-export.jsonl

data/imports/ is git-ignored: the file holds real reviews and must never be committed. PULSE_SALT
must be the salt Pulse used. On the host, upload the same file to /api/reviews/import.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

from supportdesk.config import load
from supportdesk.response.knowledge import today_in_india
from supportdesk.store.db import open_database
from supportdesk.weekly import reviews

OUT = Path("data/imports/pulse-export.jsonl")


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("export", "load"):
        print(__doc__)
        return 2
    path = Path(argv[1])
    if argv[0] == "export":
        old = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            lines = list(reviews.export_lines(old))
        finally:
            old.close()
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        print(f"{len(lines) - 1} reviews written to {OUT}")
        return 0
    settings = load()
    db = open_database(settings.data_dir)
    try:
        found = reviews.import_file(
            db, path.name, path.read_bytes(), salt=settings.review_salt, today=today_in_india()
        )
    except reviews.ImportRefused as refused:
        print(f"Not imported: {refused}")
        return 1
    finally:
        db.close()
    print({k: v for k, v in found.items() if v})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
