"""SC-1 and PRV-15: nothing personal reaches a log, and errors don't repeat their input."""

import logging
import subprocess
import sys

import pytest

from supportdesk import logs


@pytest.fixture
def guarded(monkeypatch):
    before = logging.getLogRecordFactory(), logging.raiseExceptions, sys.excepthook
    logs.install()
    logs.install()  # twice is the same as once
    yield
    logging.setLogRecordFactory(before[0])
    logging.raiseExceptions, sys.excepthook = before[1:]


def test_every_logger_is_scanned(guarded, caplog):
    with caplog.at_level("INFO"):
        logging.getLogger("uvicorn.error").info("user %s said %s", "9876543210", "ABCDE1234F")
        logging.getLogger("any.library").warning("mail a.b@example.com")
    assert caplog.text.count("[redacted]") == 3
    assert not [v for v in ("9876543210", "ABCDE1234F", "a.b@example.com") if v in caplog.text]


def test_PRV_15_an_error_leaves_its_message_out(guarded, caplog):
    try:
        int("Ranjana wrote a private sentence")
    except ValueError:
        logging.getLogger("x").exception("import failed at row %d", 7)
    assert "import failed at row 7" in caplog.text
    assert "ValueError" in caplog.text
    assert "Ranjana" not in caplog.text


def test_a_badly_formed_line_does_not_print_its_arguments(guarded, caplog):
    logging.getLogger("x").warning("%d", "private words")
    assert "private" not in caplog.text


def test_events_accept_only_codes_and_numbers(caplog):
    with caplog.at_level("INFO"):
        logs.event("saved", id="Q-12ab", count=3, note="a whole sentence", phone="9876543210")
    assert '{"event": "saved", "id": "Q-12ab", "count": 3, "note": "[removed]"' in caplog.text
    assert "9876543210" not in caplog.text


def test_PRV_15_an_uncaught_error_is_just_as_quiet():
    code = "from supportdesk import logs; logs.install(); raise ValueError('my PAN is ABCDE1234F')"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 1
    assert "ValueError" in done.stderr
    assert "PAN" not in done.stderr.replace(code, "")
