"""Personalizer Agent

Replaces generic pain-point framing with concrete, *factual* signals scraped
from the startup's own website. It extracts sentences that describe what the
company builds, its stated problem, or its engineering needs, then rewrites the
mail's opening and pain paragraph to reference those specifics.

Everything inserted is sourced from the company's own pages (homepage, about,
careers) so no assumptions are fabricated. If nothing usable is found, the
original honest-hypothesis draft is left unchanged and the lead is flagged
"low_signal".
"""

from __future__ import annotations

import logging
import re
import time
import urllib.parse
from typing import Any

from ._fetch import fetch, strip_html

log = logging.getLogger("personalizer")

SIGNAL_KEYWORDS = [
    "build", "develop", "engineer", "launch", "ship", "platform", "api",
    "integrat", "automation", "automate", "workflow", "scale", "data",
    "ai", "ml", "model", "agent", "infrastructure", "backend", "frontend",
    "we are building", "faster", "cost", "team", "hiring", "recruiting",
]


def research(company: dict[str, Any]) -> dict[str, Any]:
    """Return {snippets: [...], hiring_signal: bool, source_urls: [...]}."""
    site = company.get("website")
    res = {"snippets": [], "hiring_signal": False, "source_urls": []}
    if not site:
        return res

    parser = urllib.parse.urlparse(site if "//" in site else "//" + site)
    if not parser.scheme:
        parser = urllib.parse.urlparse("https://" + site)
    base = f"{parser.scheme}://{parser.netloc}"

    deadline = time.monotonic() + 40
    for path in ["", "about", "product", "features", "careers", "jobs", "hiring", "company"]:
        if time.monotonic() > deadline:
            break
        url = f"{base.rstrip('/')}/{path}".rstrip("/")
        text = fetch(url, allow_browser_retry=(path in ("", "about")))
        if not text:
            continue
        if path in ("careers", "jobs", "hiring") and re.search(
                r"(hiring|join our team|open roles|careers|we're hiring|we are hiring)",
                text, re.I):
            res["hiring_signal"] = True

        # Extract short sentences that carry concrete signal.
        for sent in _meaningful_sentences(text):
            res["snippets"].append(sent)
            res["source_urls"].append(url)
        if len(res["snippets"]) >= 6:
            break

    # Dedup, cap.
    seen = set()
    unique = []
    for s in res["snippets"]:
        if s not in seen:
            seen.add(s)
            unique.append(s)
    res["snippets"] = unique[:6]
    return res


def _meaningful_sentences(text: str, max_chars: int = 200) -> list[str]:
    """Split visible text into factual one-to-two sentence pieces about the product."""
    text = re.sub(r"\s+", " ", text)
    pieces = re.split(r"(?<=[.!?])\s+", text)
    out = []
    for piece in pieces:
        low = piece.lower()
        if len(piece) < 40 or len(piece) > max_chars:
            continue
        if not any(k in low for k in SIGNAL_KEYWORDS):
            continue
        # Skip boilerplate
        if re.search(r"(cookie|privacy policy|terms of service|subscribe|sign in|copyright|\.(png|jpg|svg)\b)", low):
            continue
        out.append(piece.strip())
        if len(out) >= 8:
            break
    return out


def personalize_mail(mail_text: str, company: dict[str, Any],
                     research: dict[str, Any],
                     person: dict[str, Any] | None = None) -> tuple[str, str]:
    """Return (new_mail, personalization_note).

    `person` (optional) is a scraped decision-maker {name, title, email}. When
    provided, the generic "team" greeting is replaced with their first name so
    the mail lands on a real, published contact.
    """
    notes = []
    name = company.get("name", "your company")

    # Address a known decision-maker by name when we have one.
    if person and (person.get("name") or "").strip():
        first = person["name"].strip().split()[0]
        greeting = f"Hi {first},"
        lines = mail_text.splitlines()
        for i, ln in enumerate(lines):
            if re.match(r"^Hi .* team,?$", ln):
                lines[i] = greeting
                break
        mail_text = "\n".join(lines)
        notes.append(
            f"addressed to {person['name']} ({person.get('title') or 'decision-maker'}) "
            f"at {person.get('email') or ''}"
        )

    if not research.get("snippets"):
        notes.append(f"low_signal: no usable on-site content for {name}; kept generic draft")
        return mail_text, "; ".join(notes)

    lines = mail_text.splitlines()

    # Rewrite the opening with a concrete, sourced description.
    concrete = research["snippets"]
    opening_line = concrete[0]
    if len(opening_line) > 160:
        opening_line = opening_line[:157].rstrip() + "..."

    # Build an enhanced opening paragraph.
    opener = f"I came across {name} — {opening_line.rstrip('.')} — and like what you're building."
    notes.append(f"personalized opening with on-site signal from {research['source_urls'][0]}")

    # Insert a concrete, factual line before the services list, replacing the
    # generic pain hypothesis if the site confirms technical signal.
    inserted = False
    out = []
    for ln in lines:
        if not inserted and ln.startswith("Building in this space"):
            # Replace the generic hypothesis with a grounded one plus specifics.
            grounded = (f"Given what's on your site (\"{opening_line.rstrip('.')}\"), "
                        f"the engineering lift behind this is likely a real focus right now.")
            out.append(grounded)
            notes.append("replaced generic pain hypothesis with grounded, sourced framing")
            inserted = True
            continue
        out.append(ln)

    # Update the greeting opening line if present.
    for i, ln in enumerate(out):
        if ln.startswith("I came across "):
            out[i] = opener
            break

    if research.get("hiring_signal"):
        notes.append("hiring signal detected on site; reinforces the talent/cost pitch")

    new_mail = "\n".join(out)
    return new_mail, "; ".join(notes)
