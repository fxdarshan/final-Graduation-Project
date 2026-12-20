"""Phase 0 trials. Temporary: removed once Phase 5 and Phase 2 have the real readers.

    python -m supportdesk.trials pages     V3: can the official pages be read here?
    python -m supportdesk.trials reviews   V2: can the public review listing be read here?

Both report counts only. No review text is stored, returned or printed.
"""

from __future__ import annotations

import html
import json
import re
import shutil
import ssl
import subprocess
import sys
import urllib.request
from typing import Any

PACKAGE = "com.nextbillion.groww"
HELP = "https://groww.in/help/stocks,-f&o,-ipo-&-mtf"

# Each page with (label, figure) pairs that must appear close together (GAP-13).
PAGES: dict[str, list[tuple[str, str]]] = {
    "https://groww.in/pricing": [("DP charges", "₹16.5"), ("GST", "18%")],
    "https://groww.in/pricing/futures-and-options": [("Brokerage", "₹20 per executed order")],
    "https://groww.in/pricing/mutual-funds": [("Groww", "₹0")],
    f"{HELP}/searchable/are-dp-charges-per-stock-or-per-order": [
        ("DP charges", "per sell order, not per stock")
    ],
    f"{HELP}/sx-demat-account/how-much-does-groww-charge-for-stocks-1": [
        ("Depository", "₹16.50"),
        ("brokerage fee", "₹20"),
    ],
}
NEAR = 200  # characters between a label and its figure


def visible_text(page: str) -> str:
    page = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S | re.I)
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())
    return re.sub(r"₹\s+", "₹", text)


def near(text: str, label: str, figure: str) -> bool:
    """True if the exact figure appears within NEAR characters after its label."""
    # "₹20" must not match "₹200" or "₹20.5".
    exact = re.compile(re.escape(figure) + r"(?![\d,]|\.\d)")
    starts = [m.end() for m in re.finditer(re.escape(label), text)]
    return any(exact.search(text[s : s + NEAR]) for s in starts)


def fetch(url: str) -> str:
    """Groww refuses Python's own client but accepts curl, as BoloSIP's refresh found."""
    curl = shutil.which("curl")
    if curl is None:
        raise RuntimeError("curl isn't installed")
    command = [curl, "-sSL", "--fail", "--max-time", "30", "-A", "Mozilla/5.0", url]
    result = subprocess.run(command, capture_output=True, check=True)
    return result.stdout.decode("utf-8", errors="replace")


def pages() -> dict[str, Any]:
    report = {}
    for url, pairs in PAGES.items():
        try:
            text = visible_text(fetch(url))
        except (RuntimeError, subprocess.CalledProcessError) as exc:
            code = getattr(exc, "returncode", "")
            report[url] = {"ok": False, "detail": f"{type(exc).__name__} {code}".strip()}
            continue
        missing = [f"{label}: {figure}" for label, figure in pairs if not near(text, label, figure)]
        report[url] = {"ok": not missing, "characters": len(text), "missing": missing}
    return {"ok": all(r["ok"] for r in report.values()), "pages": report}


def count_reviews(body: str) -> int:
    """How many reviews a listing response holds."""
    from google_play_scraper.constants.regex import Regex

    envelope = json.loads(Regex.REVIEWS.findall(body)[0])
    return len(json.loads(envelope[0][2])[0])


def reviews() -> dict[str, Any]:
    """Read one page of the public listing and report only how many reviews it held."""
    saved = ssl._create_default_https_context
    try:  # this library turns off certificate checks when imported (GP:SEC-04)
        from google_play_scraper.constants.google_play import Sort
        from google_play_scraper.constants.request import Formats
    finally:
        ssl._create_default_https_context = saved
    body = Formats.Reviews.build_body(PACKAGE, Sort.NEWEST.value, 20, "null", "null", None)
    request = urllib.request.Request(
        Formats.Reviews.build(lang="en", country="in"),
        data=body,
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    try:
        context = ssl.create_default_context()
        with urllib.request.urlopen(request, context=context, timeout=30) as response:
            count = count_reviews(response.read().decode("utf-8"))
    except Exception as exc:  # report the kind only: a response body could hold review text
        return {"ok": False, "detail": type(exc).__name__}
    return {"ok": count > 0, "reviews_on_page": count}


if __name__ == "__main__":
    trial = {"pages": pages, "reviews": reviews}.get(sys.argv[1] if len(sys.argv) > 1 else "")
    if trial is None:
        sys.exit("usage: python -m supportdesk.trials pages|reviews")
    outcome = trial()
    print(json.dumps(outcome, indent=2))
    sys.exit(0 if outcome["ok"] else 1)
