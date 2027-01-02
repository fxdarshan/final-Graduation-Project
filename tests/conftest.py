"""Tests never use the developer's own keys, Doc or settings from .env or the shell."""

import os

os.environ["BOLOSIP_SKIP_DOTENV"] = "1"  # read when supportdesk is first imported
for name in (
    "GROQ_API_KEY",
    "PULSE_MCP_TOKEN",
    "PULSE_SALT",
    "APPROVER_PASSCODE_HASH",
    "RUNNING_DOC_ID",
    "WEEKLY_RECIPIENT",
    "PUBLISH_MODE",
    "DATA_DIR",
):
    os.environ.pop(name, None)
