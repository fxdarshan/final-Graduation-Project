"""Logs hold ids, counts, outcomes and timings. Never text (architecture section 19).

Two layers: event() accepts only values that cannot hold a sentence, and every line from any
library is scanned before it is written. Error messages are left out, because they often
repeat the input that caused them (PRV-15).
"""

from __future__ import annotations

import json
import logging
import re
import sys
import traceback
from types import TracebackType
from typing import Any

from supportdesk import guard

log = logging.getLogger("supportdesk")
_CODE = re.compile(r"[\w.:/-]{1,80}")


def event(name: str, *, level: int = logging.INFO, **fields: Any) -> None:
    """One JSON line. A value that isn't a number, a flag or a short code is replaced."""
    safe = {}
    for key, value in fields.items():
        if value is None or isinstance(value, bool | int | float):
            safe[key] = value
        else:
            code = str(value)
            safe[key] = code if _CODE.fullmatch(code) and not guard.find(code) else "[removed]"
    log.log(level, "%s", json.dumps({"event": name, **safe}))


def describe(
    kind: type[BaseException], value: BaseException | None, trace: TracebackType | None
) -> str:
    """Where an error happened and its type, without its message."""
    frames = [f"  {f.filename}:{f.lineno} in {f.name}" for f in traceback.extract_tb(trace)[-12:]]
    return "\n".join([f"{kind.__name__} at", *frames]) if frames else kind.__name__


def install() -> None:
    """Scan every record, from any logger, before a handler sees it."""
    make = logging.getLogRecordFactory()
    if getattr(make, "guarded", False):
        return

    def guarded(*args: Any, **kwargs: Any) -> logging.LogRecord:
        record = make(*args, **kwargs)
        try:
            message = record.getMessage()
        except Exception:  # a badly formed call must not print its arguments
            message = "log line could not be formatted"
        record.msg, record.args = guard.redact(message).value, None
        if record.exc_info and record.exc_info[0]:
            record.exc_text = describe(*record.exc_info)
            record.exc_info = None
        return record

    guarded.guarded = True  # type: ignore[attr-defined]
    logging.setLogRecordFactory(guarded)
    logging.raiseExceptions = False  # otherwise a failing handler prints the raw arguments

    def uncaught(kind: Any, value: Any, trace: Any) -> None:
        print(describe(kind, value, trace), file=sys.stderr)

    sys.excepthook = uncaught
