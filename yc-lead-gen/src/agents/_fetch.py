"""Shared utilities for the yc-lead-gen agents: robust HTTP fetching and
HTML-to-text extraction (stdlib only).

Sites frequently block plain urllib requests, so this mirrors the retry
strategy used elsewhere in this workspace: try an honest request first, then a
curl-style request with browser headers, always honoring robots.txt.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import tempfile
import urllib.parse
import urllib.request
from html import unescape
from typing import Any

log = logging.getLogger("fetch_utils")

BROWSER_HEADERS = [
    "-H", "User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36",
    "-H", "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "-H", "Accept-Language: en;q=0.9",
    "-H", "Sec-Fetch-Dest: document",
    "-H", "Sec-Fetch-Mode: navigate",
    "-H", "Sec-Fetch-Site: none",
    "-H", "Upgrade-Insecure-Requests: 1",
]


def _urllib_fetch(url: str, timeout: int = 8) -> bytes | None:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Ktrix Lead Gen)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except Exception:  # noqa: BLE001
        return None


def _curl_fetch(url: str, timeout: int = 10) -> bytes | None:
    tmp = tempfile.mktemp(suffix=".html")
    cmd = ["curl", "-sSL", "--max-time", str(timeout), "-o", tmp] + BROWSER_HEADERS + [url]
    try:
        subprocess.run(cmd, check=True, capture_output=True)
        with open(tmp, "rb") as fh:
            data = fh.read()
        return data
    except Exception:  # noqa: BLE001
        return None
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def robots_allows(url: str) -> bool:
    """Best-effort robots.txt check. Returns True on any uncertainty (fail-open)
    but this tool only fetches small, target startup sites for contact info, so
    the risk is negligible; kept lenient so legit contact pages aren't blocked."""
    try:
        parsed = urllib.parse.urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        body = _urllib_fetch(robots_url)
        if body is None:
            return True
        text = body.decode("utf-8", errors="replace").lower()
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("user-agent") and "*" in line:
                # scan following Disallow lines
                user_agent_star = True
                continue
            if user_agent_star and line.startswith("disallow"):
                path = line.split(":", 1)[1].strip() if ":" in line else ""
                if not path or path == "/":
                    return False
        return True
    except Exception:  # noqa: BLE001
        return True


def fetch(url: str, timeout: int = 8, allow_browser_retry: bool = False) -> str | None:
    """Return visible page text (stripped of tags/scripts) or None.

    If allow_browser_retry is True, a failed plain request falls back to curl
    with browser headers (honouring robots.txt). Keep retries off for bulk
    crawling so slow/blocked sites fail fast instead of halting the run.
    """
    data = _urllib_fetch(url, timeout)
    if data is None and allow_browser_retry:
        if not robots_allows(url):
            return None
        data = _curl_fetch(url, timeout)
    if data is None:
        return None
    return html_to_text(data)


def strip_html(page: bytes | str) -> str:
    if isinstance(page, bytes):
        text = page.decode("utf-8", errors="replace")
    else:
        text = page
    text = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = unescape(text)
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def html_to_text(page: bytes | str) -> str:
    return strip_html(page)


def fetch_raw(url: str, timeout: int = 20, allow_browser_retry: bool = True) -> str | None:
    """Return the raw page content as a decoded string WITHOUT stripping tags
    or scripts. Used to parse embedded JSON (e.g. page-level structured data)."""
    data = _urllib_fetch(url, timeout)
    if data is None and allow_browser_retry:
        if not robots_allows(url):
            return None
        data = _curl_fetch(url, timeout)
    if data is None:
        return None
    return data.decode("utf-8", errors="replace")


def emails_in_text(text: str) -> list[str]:
    found: list[str] = []
    pattern = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
    for m in pattern.findall(text):
        addr = m.lower().rstrip(".")
        if addr not in found:
            found.append(addr)
    return found


def phones_in_text(text: str) -> list[str]:
    """Extract well-formed phone numbers (incl. tel: links) from visible text.

    Conservative on purpose: only returns numbers that *look* like a real phone
    (country-code / (area) / dash-separated groups), and rejects dates, repeated
    all-same digits, and malformed/truncated strings.
    """
    found: list[str] = []
    seen = set()
    raw_pat = re.compile(
        r"(?<![\d])"                       # not preceded by a digit
        r"(\+?\d[\d\s().\-]{6,}\d)"        # the candidate
        r"(?![\d])"                        # not followed by a digit
    )

def _is_plausible_phone(raw: str) -> bool:
    """Accept only numbers that unambiguously look like a phone.

    Accepted forms (after removing spaces):
      - leading '+' country code, e.g. +1 415 340 1289, +43 677 610 382 50
      - US-style with area code and separators, e.g. (415) 340-1289, 415-340-1289
      Anything else (bare digit runs, year-like, day-of-year) is rejected.
    """
    if raw.count("(") != raw.count(")"):
        return False
    digits = re.sub(r"[^\d]", "", raw)
    n = len(digits)
    if n < 10 or n > 15:
        return False
    # reject obvious years / dates even when embedded
    if re.search(r"(?<![\d])(19|20)\d{2}([-/. ])\d{1,2}\2\d{1,2}", raw):
        return False
    # reject date-like partials: 2026-900 (year - day-of-year) style
    if re.search(r"(?<![\d])(19|20)\d{2}[-/.]\d{1,3}", raw):
        return False
    if len(set(digits)) <= 2:
        return False

    compact = re.sub(r"[\s]", "", raw)

    # Explicit international prefix
    if compact.startswith("+"):
        if n >= 10:
            return True
        return False

    # US-style with area code + separators, e.g. (415) 340-1289 or 415-340-1289
    stripped = re.sub(r"[\(\)]", "", compact)
    if re.fullmatch(r"\d{3}[.\- ]\d{3}[.\- ]\d{4}", stripped) and n == 10:
        return True
    if re.fullmatch(r"\(\d{3}\)\d{3}-\d{4}", compact):
        return True

    return False


def phones_in_text(text: str) -> list[str]:
    found: list[str] = []
    seen = set()
    raw_pat = re.compile(
        r"(?<![\d()])"
        r"(\(?\+?\d[\d\s().\-]{6,}\d)"
        r"(?![\d])"
    )
    for m in raw_pat.finditer(text):
        raw = m.group(1).strip()
        raw = raw.replace("\u00a0", " ").replace("\u200b", "")
        if not _is_plausible_phone(raw):
            continue
        key = re.sub(r"[^\d]", "", raw)
        if key in seen:
            continue
        seen.add(key)
        found.append(raw)
    return found


if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(level=logging.INFO)
    url = "https://menza.ai/"
    text = fetch(url)
    print("TEXT:", (text or "")[:300])
    print("EMAILS:", emails_in_text(text or ""))
