"""A real key in .env or the shell must never reach a test."""

import os

from supportdesk.ported.bolosip import config  # noqa: F401  (loads .env unless told not to)


def test_no_real_keys_reach_the_tests():
    for name in ("GROQ_API_KEY", "PULSE_MCP_TOKEN", "RUNNING_DOC_ID", "WEEKLY_RECIPIENT"):
        assert not os.environ.get(name)
