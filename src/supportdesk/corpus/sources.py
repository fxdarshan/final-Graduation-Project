"""The daily check that official pages still say what our facts say (architecture 8.3).

Checks every fact file: data/fees.yaml and data/kyc.yaml.

    python -m supportdesk.corpus.sources            check, and update the "last checked" dates
    python -m supportdesk.corpus.sources --no-write check only

Exit code 0: all pages agree. 1: a page could not be read, its old date stays.
3: a page no longer shows a figure. A person must look. Nothing is written.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from supportdesk.corpus.fees import Check, FeeCorpus, is_official, load

NEAR = 160  # characters between one label or figure and the next
_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"


class Unreadable(Exception):
    """The page could not be fetched."""


def normalise(text: str) -> str:
    """One way to write amounts, so "Rs. 16.50" equals "₹16.5" (SRC-06)."""
    text = " ".join(html.unescape(text).split()).lower()
    text = re.sub(r"(?:\brs\.?|\binr|₹)\s*(?=\d)", "₹", text)
    text = re.sub(r"(?<=\d)\s*(?:per\s?cent\b|%)", "%", text)
    text = re.sub(r"(\d\.\d*?[1-9])0+(?!\d)", r"\1", text)  # 16.50 to 16.5
    text = re.sub(r"(\d)\.0+(?![\d.])", r"\1", text)  # 18.00 to 18
    text = re.sub(r"\s+([.,:;)])", r"\1", text)
    return text


def page_text(page: str) -> str:
    page = re.sub(r"<!--.*?-->", " ", page, flags=re.S)
    page = re.sub(r"<(script|style|noscript)\b.*?</\1\s*>", " ", page, flags=re.S | re.I)
    return normalise(re.sub(r"<[^>]+>", " ", page))


def _exact(wanted: str) -> re.Pattern[str]:
    """Matches the text, but not as part of a longer number: ₹20 is not in ₹200 or 0.₹20."""
    text = re.escape(normalise(wanted))
    before = r"(?<![\d.,])" if text[:1].isdigit() else ""
    after = r"(?![\d%]|[.,]\d)" if text[-1:].isdigit() else ""
    return re.compile(before + text + after)


def shows(text: str, row: tuple[str, ...]) -> bool:
    """True if the label and its figures appear in order, each close to the one before."""
    first, *rest = [_exact(part) for part in row]

    def follow(position: int, parts: list[re.Pattern[str]]) -> bool:
        if not parts:
            return True
        # Only the nearest match counts: a later one belongs to something else.
        match = parts[0].search(text, position, position + NEAR)
        return bool(match) and follow(match.end(), parts[1:])

    return any(follow(m.end(), rest) for m in first.finditer(text))


def fetch(url: str, allowed: frozenset[str]) -> str:
    """Read one page. A redirect counts only if it ends at an allowed address (SRC-13)."""
    if url not in allowed or not is_official(url):
        raise ValueError(f"not an allowed address: {url}")
    curl = shutil.which("curl")  # Groww refuses Python's own client
    if curl is None:
        raise Unreadable("curl isn't installed")
    command = [
        curl, "-sSL", "--fail", "--max-time", "30", "--max-redirs", "3", "--proto", "=https",
        "--proto-redir", "=https", "-A", _AGENT, "-w", "\n%{url_effective}", url,
    ]  # fmt: skip
    done = subprocess.run(command, capture_output=True)
    if done.returncode:
        raise Unreadable(f"curl error {done.returncode}")
    page, _, end = done.stdout.decode("utf-8", errors="replace").rpartition("\n")
    if end.strip() not in allowed:
        raise Unreadable("it redirects to an address that isn't allowed")
    return page


FILES = {"fees": "Fee pages", "kyc": "KYC pages"}


@dataclass
class Report:
    name: str = "fees"  # which fact file
    passed: list[str] = field(default_factory=list)  # source keys
    unread: dict[str, str] = field(default_factory=dict)  # source key: why
    missing: list[tuple[str, str, str]] = field(default_factory=list)  # source, fact, expected

    @property
    def code(self) -> int:
        return 3 if self.missing else 1 if self.unread else 0

    def markdown(self, corpus: FeeCorpus) -> str:
        verdict = {0: "all pages agree", 1: "some pages could not be read", 3: "BLOCKED"}
        lines = [f"## {FILES[self.name]}: {verdict[self.code]}", ""]
        if self.missing:
            lines += [
                "These pages no longer show a figure that a fact depends on. Open the page. If "
                f"the fact changed, correct `data/{self.name}.yaml`. If only the layout changed, correct "
                "the fact's `show` lines.",
                "",
                "| Fact | Our text | Not found on the page | Page |",
                "|---|---|---|---|",
            ]
            text = {f.id.split(":")[1]: f.text for f in corpus.facts}
            for source, owner, wanted in self.missing:
                url = corpus.sources[source].url
                lines.append(f"| `{owner}` | {text.get(owner, '')} | {wanted} | <{url}> |")
            lines.append("")
        for key, why in self.unread.items():
            lines.append(f"- Not read: {corpus.sources[key].name} ({why}). Its old date stays.")
        lines.append(f"- Agree: {len(self.passed)} pages.")
        return "\n".join(lines) + "\n"


def check(corpus: FeeCorpus, read: Callable[[str], str], name: str = "fees") -> Report:
    report = Report(name)
    by_source: dict[str, list[Check]] = {}
    for item in corpus.checks:
        if not corpus.sources[item.source].static:
            by_source.setdefault(item.source, []).append(item)

    def get(key: str) -> str | Unreadable:
        try:
            return page_text(read(corpus.sources[key].url))
        except Unreadable as exc:
            return exc

    with ThreadPoolExecutor(4) as pool:
        pages = dict(zip(by_source, pool.map(get, by_source), strict=True))
    for key, items in by_source.items():
        page = pages[key]
        if isinstance(page, Unreadable):
            report.unread[key] = str(page)
            continue
        bad = [(key, c.owner, " … ".join(r)) for c in items for r in c.show if not shows(page, r)]
        report.missing += bad
        if not bad:
            report.passed.append(key)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "")
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--no-write", action="store_true")
    parser.add_argument("--summary", type=Path, help="append the report to this file")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    code = 0
    for name in FILES:
        if not (args.data / f"{name}.yaml").exists():
            continue
        corpus = load(args.data, name)
        allowed = frozenset(s.url for s in corpus.sources.values())
        report = check(corpus, lambda url, allowed=allowed: fetch(url, allowed), name)
        text = report.markdown(corpus)
        print(text)
        if args.summary:
            with args.summary.open("a", encoding="utf-8") as file:
                file.write(text)
        if report.code != 3 and not args.no_write:
            path = args.data / f"{name}_checked.json"
            seen = json.loads(path.read_text("utf-8")) if path.exists() else {}
            today: date = datetime.now(UTC).date()
            seen |= {key: today.isoformat() for key in report.passed}
            text = json.dumps(seen, indent=2, sort_keys=True) + "\n"
            path.write_text(text, "utf-8", newline="\n")
        code = max(code, report.code)
    return code


if __name__ == "__main__":
    sys.exit(main())
