"""SAF-09: no secret, database or review export may be committed."""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
KEYS = re.compile(
    r"gsk_[A-Za-z0-9]{20,}"  # Groq
    r"|AIza[A-Za-z0-9_-]{30,}|GOCSPX-[A-Za-z0-9_-]{20,}|ya29\.[A-Za-z0-9_-]{20,}"  # Google
    r"|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"  # GitHub
    r"|sk-[A-Za-z0-9_-]{30,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|docs\.google\.com/document/d/[A-Za-z0-9_-]{25,}"  # the private Doc
)
FILLED = re.compile(
    r"^\s*(?:APPROVER_PASSCODE_HASH|SESSION_SECRET|PULSE_SALT|GROQ_API_KEY|PULSE_MCP_TOKEN"
    r"|RUNNING_DOC_ID|WEEKLY_RECIPIENT)[ \t]*=[ \t]*[\"']?[^\s\"'#]",
    re.M,
)
SYNTHETIC = {
    "tests/ported/pulse/fixtures/play_reviews_synthetic.csv",
    "tests/ported/pulse/eval/classify_labeled.csv",
}
BLOCKED = re.compile(r"(^|/)\.env(?!\.example$)|\.(db|sqlite3?)(-\w+)?$|\.csv$|\.jsonl$", re.I)
ALLOWED = re.compile(r"^(samples/[^/]+\.csv|evals/datasets/[^/]+\.jsonl)$")


def tracked() -> list[str]:
    command = ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    output = subprocess.run(command, cwd=ROOT, capture_output=True, check=True).stdout
    return [name for name in output.decode().split("\0") if name and (ROOT / name).is_file()]


def problem(name: str, text: str) -> str | None:
    invented = name in SYNTHETIC and text.startswith("# SYNTHETIC")
    if BLOCKED.search(name) and not ALLOWED.match(name) and not invented:
        return "blocked file type"
    return "looks like a secret" if KEYS.search(text) or FILLED.search(text) else None


def test_SAF_09_nothing_private_is_tracked():
    files = tracked()
    assert files
    bad = {n: problem(n, (ROOT / n).read_text("utf-8", errors="ignore")) for n in files}
    assert {n: p for n, p in bad.items() if p} == {}


@pytest.mark.parametrize(
    ("name", "text"),
    [
        (".env", ""),
        (".env.local", ""),
        ("data/pulse.db", ""),
        ("data/reviews.csv", ""),
        ("tests/ported/pulse/eval/classify_labeled.csv", "review_id,text"),
        ("notes.md", "gsk_" + "a" * 40),
        ("notes.md", "PULSE_SALT=" + "abc"),
    ],
)
def test_SAF_09_the_check_catches_mistakes(name, text):
    assert problem(name, text)


def test_example_and_sample_files_are_allowed():
    assert problem(".env.example", "GROQ_API_KEY=\nPULSE_SALT=\n") is None
    assert problem("samples/reviews.csv", "id,rating") is None
