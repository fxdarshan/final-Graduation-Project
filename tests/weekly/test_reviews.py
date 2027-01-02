"""Phase 5: getting reviews in, once each and without personal data."""

import json
import sqlite3
from datetime import date

import pytest

from supportdesk.ported.pulse.ingest.base import IngestError
from supportdesk.ported.pulse.ingest.play_public import PLAY_COLUMNS
from supportdesk.ported.pulse.store.models import RawReview
from supportdesk.store.db import open_database, transaction
from supportdesk.store.erase import erase
from supportdesk.weekly import confusion, reviews
from supportdesk.weekly.reviews import ImportRefused, add_raw, import_file
from tests.weekly.helpers import database

SALT, TODAY = "a-test-salt-of-20-chars", date(2027, 1, 12)
HEAD = "review_id,rating,text,date,app_version\n"


@pytest.fixture
def db(tmp_path):
    made = open_database(tmp_path)
    yield made
    made.close()


def csv(db, body, head=HEAD, name="reviews.csv", salt=SALT):
    return import_file(db, name, (head + body).encode(), salt=salt, today=TODAY)


def play(rows):
    """Rows as the Play Store reader gives them: (id, rating, text, date)."""
    return [
        RawReview(source_file="play", row=i, fields={
            "review_id": r[0], "rating": str(r[1]), "text": r[2], "date": r[3], "app_version": "1",
        })
        for i, r in enumerate(rows, 1)
    ]  # fmt: skip


def count(db):
    return db.execute("SELECT count(*) FROM reviews").fetchone()[0]


def test_WL_1_counts_and_redaction(db):
    found = csv(
        db,
        "a,5,Good app and quick support,2026-12-08,9\n"
        "b,1,Call me on 9876543210 about my order,2026-12-08,9\n"
        "c,9,Bad rating row,2026-12-08,9\n"
        "d,3,,2026-12-08,9\n"
        "e,3,From the future,2027-06-01,9\n",
    )
    assert (found["read"], found["added"], found["kept"], found["redacted"]) == (5, 2, 2, 1)
    assert found["skipped"] == {"bad_rating": 1, "empty_text": 1, "future_date": 1}
    texts = [r[0] for r in db.execute("SELECT text FROM reviews")]
    assert not any("9876543210" in t for t in texts)
    keys = [r[0] for r in db.execute("SELECT review_key FROM reviews")]
    assert all(len(k) == 64 for k in keys)  # the store's own id is never kept


def test_GAP_12_rows_pair_one_to_one_across_the_two_routes(db):
    same = [(f"p{i}", 5, "Good app", "2026-12-08") for i in range(3)]
    add_raw(db, play(same), PLAY_COLUMNS, "play", salt=SALT, today=TODAY)
    assert count(db) == 3  # the store's ids tell them apart
    rows = "".join(f"c{i},5,Good app,2026-12-08,\n" for i in range(4))
    found = csv(db, rows)
    assert (found["paired"], found["added"], count(db)) == (3, 1, 4)
    again = csv(db, rows + "\n")  # another file with the same rows
    assert (again["added"], count(db)) == (0, 4)


def test_REV_01_the_play_store_after_a_file_adds_nothing_twice(db):
    csv(db, "c1,5,Good app,2026-12-08,\n")
    found = add_raw(db, play([("p1", 5, "Good app", "2026-12-08")]), PLAY_COLUMNS, "play",
                    salt=SALT, today=TODAY)  # fmt: skip
    assert (found.paired, count(db)) == (1, 1)


def test_a_file_without_ids_is_accepted_with_a_warning(db):
    found = csv(db, "5,Good app,2026-12-08\n5,Good app,2026-12-08\n4,Nice,2026-12-08\n",
                head="rating,text,date\n")  # fmt: skip
    assert (found["added"], found["merged"]) == (2, 1)
    assert found["warnings"] == ["3 rows have no review id. 1 identical rows were merged."]


@pytest.mark.parametrize(
    ("body", "head", "name", "problem"),
    [
        ("5,Good,2026-12-08\n", "stars,text,date\n", "r.csv", "no 'rating' column"),
        ("x", HEAD, "r.xlsx", "use a .csv"),
        ("", HEAD, "r.csv", "no reviews"),
    ],
)
def test_a_file_that_cannot_be_read_stores_nothing(db, body, head, name, problem):
    with pytest.raises(ImportRefused, match=problem):
        csv(db, body, head=head, name=name)
    assert count(db) == 0


def test_the_same_file_and_another_salt_are_refused(db):
    csv(db, "a,5,Good app,2026-12-08,\n")
    with pytest.raises(ImportRefused, match="already imported"):
        csv(db, "a,5,Good app,2026-12-08,\n")
    with pytest.raises(ImportRefused, match="doesn't match the salt"):
        csv(db, "b,5,Nice,2026-12-08,\n", salt="another-salt-of-20-chars")
    with pytest.raises(ImportRefused, match="isn't set"):
        csv(db, "b,5,Nicer,2026-12-08,\n", salt="")
    assert count(db) == 1


def test_an_edited_review_is_updated_and_read_again(db):
    add_raw(db, play([("p1", 5, "Good app", "2026-12-08")]), PLAY_COLUMNS, "play",
            salt=SALT, today=TODAY)  # fmt: skip
    key = db.execute("SELECT review_key FROM reviews").fetchone()[0]
    db.execute("INSERT INTO assignments VALUES (?, 1, NULL, NULL, NULL, 'm', 'p')", (key,))
    found = add_raw(db, play([("p1", 1, "Now it crashes", "2026-12-09")]), PLAY_COLUMNS, "play",
                    salt=SALT, today=TODAY)  # fmt: skip
    assert (found.updated, count(db)) == (1, 1)
    assert db.execute("SELECT text, rating FROM reviews").fetchone()[:] == ("Now it crashes", 1)
    assert db.execute("SELECT count(*) FROM assignments").fetchone()[0] == 0


def test_an_erased_review_never_comes_back(db):
    rows = play([("p1", 5, "Good app from a person", "2026-12-08")])
    add_raw(db, rows, PLAY_COLUMNS, "play", salt=SALT, today=TODAY)
    key = db.execute("SELECT review_key FROM reviews").fetchone()[0]
    erase(db, "review", key, kind="name", approver="t")
    found = add_raw(db, rows, PLAY_COLUMNS, "play", salt=SALT, today=TODAY)
    assert found.skipped["erased"] == 1
    assert db.execute("SELECT text FROM reviews").fetchone()[0] == "[erased]"


# --- the weekly reading ---------------------------------------------------------------------------


class Adapter:
    columns = PLAY_COLUMNS

    def __init__(self, rows=(), error=None):
        self.rows, self.error, self.asked = rows, error, []

    def __call__(self):
        return self

    def fetch(self, since, until):
        self.asked.append((since, until))
        if self.error:
            raise self.error
        yield from play(self.rows)


def read(db, adapter):
    return reviews.read_week(
        db, date(2026, 12, 7), date(2026, 12, 13), salt=SALT, today=TODAY, adapter=adapter
    )


def test_a_stored_week_is_not_read_again(tmp_path):
    adapter = Adapter()
    assert read(database(tmp_path), adapter) == {"read": 0, "already_stored": True}
    assert adapter.asked == []


def test_a_new_week_is_read_from_the_newest_stored_review(db):
    add_raw(db, play([("old", 4, "Nice app", "2026-12-04")]), PLAY_COLUMNS, "play",
            salt=SALT, today=TODAY)  # fmt: skip
    adapter = Adapter([("new", 4, "Nice app again", "2026-12-13")])
    assert read(db, adapter)["added"] == 1
    assert adapter.asked == [(date(2026, 12, 4), date(2026, 12, 13))]


def test_a_failed_reading_stores_nothing(db):
    with pytest.raises(IngestError):
        read(db, Adapter(error=IngestError("the listing changed")))
    assert count(db) == 0


# --- the reviews Pulse already has (P5.2) ---------------------------------------------------------


def old_pulse(path):
    from supportdesk.ported.pulse.store.db import connect, migrate

    old = connect(path)
    migrate(old, path.parent / "backups")
    with old:
        old.execute("INSERT INTO meta VALUES ('salt_fingerprint', 'f' || 'abc')")
        old.execute("INSERT INTO themes (theme_id, name, description, taxonomy_ver, active,"
                    " inclusion_rules) VALUES ('charges_fees', 'Charges', 'd', 1, 1, '[]')"
                    )  # fmt: skip
        for i in range(3):  # the same words, rating and day: three reviews, not one
            old.execute(
                "INSERT INTO reviews VALUES (?, 'play', 5, NULL, ?, 'h', '2026-12-08', '9', 'en',"
                " 0, '2026-12-09')",
                (str(i) * 64, "Good app" if i else "Write to me at someone@example.com"),
            )
        old.execute("INSERT INTO assignments VALUES (?, 1, 'charges_fees', NULL, NULL, 'm', 'p')",
                    ("1" * 64,))  # fmt: skip
    return old


def test_REV_02_an_export_keeps_every_id_theme_and_review(tmp_path, db):
    old = old_pulse(tmp_path / "pulse.db")
    data = "\n".join(reviews.export_lines(old)).encode()
    assert b"someone@example.com" not in data
    found = import_file(db, "export.jsonl", data, salt="", today=TODAY)
    assert (found["read"], found["added"]) == (3, 3)
    assert [r[0][0] for r in db.execute("SELECT review_key FROM reviews ORDER BY 1")] == list("012")
    assert db.execute("SELECT theme_id FROM assignments").fetchone()[0] == "charges_fees"
    # From now on only Pulse's own salt is accepted, so ids stay the same.
    with pytest.raises(ImportRefused, match="doesn't match the salt"):
        csv(db, "b,5,Nice,2026-12-08,\n")


def test_the_old_database_is_only_read(tmp_path):
    old_pulse(tmp_path / "pulse.db").close()
    before = (tmp_path / "pulse.db").read_bytes()
    conn = sqlite3.connect(f"{(tmp_path / 'pulse.db').as_uri()}?mode=ro", uri=True)
    assert json.loads(next(iter(reviews.export_lines(conn))))["kind"] == reviews.EXPORT
    conn.close()
    assert (tmp_path / "pulse.db").read_bytes() == before


# --- confusion tags -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "rating", "topic", "confused"),
    [
        ("I don't understand what these DP charges are for.", 3, "dp_charge", True),
        ("GST was deducted and nobody explained why.", 2, "statutory", True),
        ("Too many hidden charges in this app.", 1, "unexplained", True),
        ("They took brokerage without any notice.", 1, "brokerage", True),
        ("Brokerage is very high compared with others.", 1, "brokerage", False),
        ("No hidden charges, I recommend it.", 5, "unexplained", False),
        ("F&O brokerage should be lower.", 3, "fno", False),
        ("Delayed payment charge is too much.", 2, "penalty", False),
        ("My KYC is on hold since Monday.", 1, "kyc", True),
        ("KYC was quick and easy.", 5, "kyc", False),
        ("My withdrawal has not arrived yet.", 1, "withdrawal", True),
    ],
)
def test_P5_3_confusion_is_not_the_same_as_calling_a_fee_high(text, rating, topic, confused):
    assert confusion.Tag(topic, confused) in confusion.tag(text, rating)


def test_a_broker_is_not_brokerage():
    assert confusion.tag("The best broker in India for booking profits.", 5) == []


def test_tagging_again_replaces_old_tags(tmp_path):
    db = database(tmp_path)
    window = (date(2026, 11, 16), date(2026, 12, 13))
    for _ in range(2):
        with transaction(db):
            tagged = confusion.tag_reviews(db, *window)
    stored = db.execute("SELECT count(DISTINCT review_key) FROM review_fee_tags").fetchone()[0]
    assert tagged == stored > 0
