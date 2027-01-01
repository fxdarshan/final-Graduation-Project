"""Redaction, advice and returns checks. The only place a SafeText is created.

This package imports nothing from the rest of the application.
"""

from supportdesk.guard.intent import Intent, check, urgent
from supportdesk.guard.output import advice_or_returns, personal_data, redact_output
from supportdesk.guard.pii import PATTERN_VERSION, REDACTED, Hit, find, find_likely_names, redact
from supportdesk.guard.safetext import FactText, SafeText

__all__ = [
    "FactText",
    "PATTERN_VERSION",
    "REDACTED",
    "Hit",
    "Intent",
    "SafeText",
    "advice_or_returns",
    "check",
    "find",
    "find_likely_names",
    "personal_data",
    "redact",
    "redact_output",
    "urgent",
]
