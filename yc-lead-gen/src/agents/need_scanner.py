"""Need Scanner Agent

Qualifies a lead by looking for *real, stated* demand for the services Ktrix
offers. It crawls the target's own site (careers/jobs/hiring pages plus
about/product pages) and records evidence that the company:

- is hiring engineers / AI-ML / automation roles (they need dev capacity), or
- explicitly talks about building, scaling, shipping, automating or reducing
  the engineering burden, or
- mentions phrase-level signals that overlap the services sold.

This is the lead-*quality* gate: a lead is only "qualified" when the target
itself signals a need somewhere — we never assume it. Decisions:

- `qualified`: need_score >= min_need_score (config.json -> targeting)
- `review`:    some signal found, but below the threshold (human check)
- `reject`:    no need signal found anywhere on the site
"""

from __future__ import annotations

import logging
import re
import time
import urllib.parse
from typing import Any

from ._fetch import fetch

log = logging.getLogger("need_scanner")

# Overall wall-clock budget (seconds) per company before giving up.
NEED_DEADLINE_SECS = 60

DEFAULT_PAGES = ["", "about", "product", "features", "careers", "jobs",
                 "hiring", "company", "team", "leadership"]

HIRING_RE = re.compile(
    r"(we are hiring|we're hiring|we are looking for|we're looking for|"
    r"open roles|open positions|join our team|join us|careers|job opening|"
    r"we are building|we're building|we scale|as we scale|growing team)",
    re.I,
)

# Signals tied directly to the kinds of work Ktrix does (used on top of the
# configurable `targeting.need_signals` list, derived from the service names).
_SERVICE_KEYWORDS = [
    "software engineer", "full-stack", "backend", "frontend", "developer",
    "development", "ai engineer", "machine learning", "ml", "llm", "agent",
    "artificial intelligence", "automation", "automate", "workflow", "rag",
    "devops", "infrastructure", "platform", "saas", "api", "integration",
]


def _norm_sig(sig: str) -> str:
    return sig.strip().lower()


def _page_base(site: str) -> str:
    parser = urllib.parse.urlparse(site if "//" in site else "//" + site)
    if not parser.scheme:
        parser = urllib.parse.urlparse("https://" + site)
    return f"{parser.scheme}://{parser.netloc}"


def _evidence_sentence(text: str, signal: str) -> str | None:
    for sent in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text)):
        low = sent.lower()
        if signal in low:
            return sent.strip()[:220]
    return None


def scan_need(company: dict[str, Any], signals: list[str],
              pages: list[str] | None = None,
              min_score: float = 0.5) -> dict[str, Any]:
    """Return {need_score, need_evidence, hiring_signal, decision, pages_scanned}.

    `signals` are the phrase-level need signals (from config targeting +
    service words). Scoring is deliberately transparent:

      base     0.40  once any signal is found at all
      +0.10    per distinct signal matched (at most 4 -> 0.40)
      +0.20    if an engineering-hiring signal was found
      capped   1.00

    A single explicit signal (e.g. "we build automation workflows") lands at 0.5
    and therefore qualifies by default (`min_need_score` = 0.5).
    """
    res = {"need_score": 0.0, "need_evidence": [], "hiring_signal": False,
           "decision": "reject", "pages_scanned": 0}

    site = company.get("website")
    if not site:
        return res
    base = _page_base(site)
    sigs = [s for s in (_norm_sig(x) for x in signals) if s]
    seen: dict[str, set] = {}   # signal -> set of urls
    evidence: dict[str, dict] = {}  # signal -> {sentence, url}
    hiring = False
    scanned = 0
    deadline = time.monotonic() + NEED_DEADLINE_SECS

    for path in (pages or DEFAULT_PAGES):
        if time.monotonic() > deadline:
            break
        url = f"{base.rstrip('/')}/{path}".rstrip("/")
        allow_retry = path in ("", "about")
        text = fetch(url, allow_browser_retry=allow_retry)
        if not text:
            continue
        scanned += 1
        low = text.lower()

        if path in ("careers", "jobs", "hiring") and HIRING_RE.search(text):
            hiring = True

        for sig in sigs:
            if sig in low:
                seen.setdefault(sig, set()).add(url)
                if sig not in evidence:
                    sent = _evidence_sentence(text, sig)
                    if sent:
                        evidence[sig] = {"sentence": sent, "url": url}

    distinct = len(seen)

    score = 0.0
    if distinct or hiring:
        score = min(1.0, 0.4 + min(distinct, 4) * 0.10 + (0.20 if hiring else 0.0))

    res["need_score"] = round(score, 2)
    res["hiring_signal"] = hiring
    res["pages_scanned"] = scanned
    res["need_evidence"] = [
        {"sentence": v["sentence"], "url": v["url"]} for v in evidence.values()
    ][:8]

    if score >= min_score or hiring:
        res["decision"] = "qualified"
    elif score > 0:
        res["decision"] = "review"
    else:
        res["decision"] = "reject"
    return res


def format_evidence(evidence: list[dict]) -> str:
    return " || ".join(f"{e['sentence']} ({e['url']})" for e in evidence)


if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(level=logging.INFO)
    r = scan_need({"name": "Example", "website": "https://example.com"},
                  signals=["software engineer", "we are hiring", "ai"])
    print(r["need_score"], r["decision"], r["hiring_signal"])
    print(format_evidence(r["need_evidence"]))