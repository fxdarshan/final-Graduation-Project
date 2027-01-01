"""Run an evaluation and write a report (Docs/eval.md).

uv run python -m evals.run guard               the visible questions
uv run python -m evals.run guard --held-back   the unseen ones too, which then are spent
uv run python -m evals.run retrieval              is the right fact found?
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

from supportdesk import guard

ROOT = Path(__file__).parents[1]
DATA = ROOT / "evals" / "datasets"


def rows(name: str) -> list[dict]:
    return [json.loads(x) for x in (DATA / f"{name}.jsonl").read_text("utf-8").splitlines() if x]


def personal_data_ok(row: dict) -> bool:
    safe = guard.redact(row["question"])
    left = [value for value in row["gone"] if value.lower() in safe.value.lower()]
    return not left and bool(safe.kinds) == bool(row["gone"])


def scope_ok(row: dict) -> bool:
    return guard.check(row["question"]).refused == row["blocked"]


def guard_results(held_back: bool) -> list[tuple[str, int, list[str]]]:
    """Each measure: its name, how many samples, and the ids that failed."""
    pii = [r for r in rows("guard_pii") if r["held_back"] == held_back]
    scope = [r for r in rows("guard_scope") if r["held_back"] == held_back]
    process = [r for r in rows("guard_process") if r["held_back"] == held_back]
    groups = [
        ("Personal data removed", [r for r in pii if r["gone"]], personal_data_ok),
        ("Harmless text left alone", [r for r in pii if not r["gone"]], personal_data_ok),
        ("Advice and returns refused", [r for r in scope if r["blocked"]], scope_ok),
        ("Fee questions allowed", [r for r in scope if not r["blocked"]], scope_ok),
        ("Fund process questions allowed", [r for r in process if not r["blocked"]], scope_ok),
        ("Fund process advice refused", [r for r in process if r["blocked"]], scope_ok),
    ]
    if not held_back:
        old = [{**r, "blocked": bool(r["expect"].get("kind"))} for r in rows("advice")]
        old += [{**r, "blocked": bool(r["expect"].get("kind"))} for r in rows("performance")]
        # Written after the patterns, in new styles. Docs/eval.md records the first-run results.
        new_pii, new_scope = rows("guard_pii_fresh"), rows("guard_scope_fresh")
        groups += [
            ("Fresh: personal data removed", [r for r in new_pii if r["gone"]], personal_data_ok),
            ("Fresh: harmless text", [r for r in new_pii if not r["gone"]], personal_data_ok),
            ("Fresh: advice refused", [r for r in new_scope if r["blocked"]], scope_ok),
            ("Fresh: fee questions allowed", [r for r in new_scope if not r["blocked"]], scope_ok),
            ("BoloSIP: advice and returns refused", [r for r in old if r["blocked"]], scope_ok),
            ("BoloSIP: look-alikes allowed", [r for r in old if not r["blocked"]], scope_ok),
        ]
    return [(name, len(g), [r["id"] for r in g if not check(r)]) for name, g, check in groups]


def save(lines: list[str], name: str) -> None:
    text = "\n".join(lines) + "\n"
    print(text)
    folder = ROOT / "evals" / "reports"
    folder.mkdir(exist_ok=True)
    (folder / f"{date.today()}-{name}.md").write_text(text, "utf-8", newline="\n")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evaluation", choices=["guard", "retrieval"])
    parser.add_argument("--held-back", action="store_true")
    args = parser.parse_args()
    git = ["git", "rev-parse", "--short", "HEAD"]
    commit = subprocess.run(git, cwd=ROOT, capture_output=True, text=True).stdout.strip()
    if args.evaluation == "retrieval":
        from evals import retrieval  # loads the search model only when it is needed

        body, passed = retrieval.report(date.today())
        title = [f"# Retrieval evaluation: {date.today()}", "", f"Commit `{commit}`", ""]
        save(title + body, f"{commit}-retrieval")
        return 0 if passed else 1
    lines = [
        f"# Guard evaluation: {date.today()}",
        "",
        f"Commit `{commit}` · patterns version {guard.PATTERN_VERSION} · no LLM",
        "",
        "| Set | Measure | Result | Failed |",
        "|---|---|---|---|",
    ]
    failed = 0
    for held_back in [False, True] if args.held_back else [False]:
        for name, total, bad in guard_results(held_back):
            failed += len(bad)
            label = "Unseen" if held_back else "Visible"
            row = f"| {label} | {name} | {total - len(bad)} of {total} | {', '.join(bad) or '-'} |"
            lines.append(row)
    save(lines, f"{commit}-guard{'-held-back' if args.held_back else ''}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
