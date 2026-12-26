"""Contact Verifier Agent

For each lead, crawl the target's own website (homepage + likely
contact/about/team/leadership/founders pages) and extract REAL, published
contact details — with an emphasis on decision-makers (CEO / CTO / CFO / COO /
founders and similar C-suite roles):

- emails: addresses scraped from the site (mailto: links and visible text),
          filtered to the company's own domain, nondisposable
- people: {name, title, email} triples inferred from the surrounding text
          (e.g. "Jane Doe — CEO — jane@corp.com")
- decision-makers: people whose title matches a configured C-suite / founder
          role set; their emails are the primary outreach targets
- phones: phone numbers published on the site

Per the project rule, this agent NEVER fabricates contacts — including name /
title / email combinations. Every email is scraped from a page, and its role /
person attribution comes only from text on that same page. If nothing real is
found, the lead is marked "not_found" and fields are left empty for manual
enrichment.

Verification: each email domain is checked for MX records (via `dig`) so we can
mark whether the address points at a domain that actually receives mail. This
is a deliverability check on real, published addresses — nothing is generated.

status values:
- "found"       a decision-maker email was scraped from the company's domain
- "partial"     only generic/public emails (e.g. hello@) or phones were found
- "not_found"   nothing usable on the site (or site unreachable)
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import time
import urllib.parse
from typing import Any

from ._fetch import emails_in_text, fetch, phones_in_text

log = logging.getLogger("contact_verifier")

PAGES = ["", "about", "team", "leadership", "founders", "contact", "contact-us"]
NONDISPOSABLE = ("mailto", "sentry.io", "example.com", "yourdomain", "domain.com",
                 "yourname", "name@", "email@", "you@", "support@example")

# Email local-parts that strongly imply a decision-maker even without a visible
# title next to the address on the page.
DM_LOCAL_PARTS = (
    "ceo", "cto", "cfo", "coo", "cmo", "ciso", "cpo", "cro", "founder",
    "founders", "cofounder", "leadership", "executive", "executives",
    "management", "board", "president", "chairman", "chairwoman", "owner",
)

# Title words treated as strong decision-maker signals when a role is visible.
DM_TITLE_WORDS = (
    "CEO", "Chief Executive Officer", "CTO", "Chief Technology Officer",
    "CFO", "Chief Financial Officer", "COO", "Chief Operating Officer",
    "CMO", "Chief Marketing Officer", "CISO", "Chief Information Security Officer",
    "CPO", "Chief Product Officer", "CRO", "Chief Revenue Officer",
    "Chief", "President", "Chairman", "Chairwoman", "Founder",
    "Co-Founder", "Co-founder", "Cofounder", "Managing Director",
    "Head of Engineering", "Director of Engineering", "VP Engineering",
    "VP of Engineering", "Vice President of Engineering", "Head of Product",
    "Head of Technology", "CTO", "Leadership", "Executive",
)

# Default role names used when the caller doesn't pass a configured list.
DEFAULT_ROLES = DM_TITLE_WORDS

# Words that make a capitalized phrase look like a role (never a person name).
_ROLE_WORDS = {
    "chief", "executive", "officer", "technology", "financial", "operating",
    "marketing", "information", "security", "product", "revenue", "founder",
    "co-founder", "cofounder", "president", "chairman", "chairwoman",
    "ceo", "cto", "cfo", "coo", "cmo", "ciso", "cpo", "cro",
    "head", "director", "vice", "managing", "engineering", "leadership", "vp",
}

# Overall wall-clock budget (seconds) per company before giving up.
DEADLINE_SECS = 40

_NAME_RE = re.compile(r"(?<![A-Za-z])[A-Z][a-zA-Z]{2,}(?:[ '-][A-Z][a-zA-Z]{1,}){1,2}")
_NAME_STOP = {
    "About", "Contact", "Privacy", "Terms", "Cookie", "Policy", "Services",
    "Products", "Features", "Careers", "Jobs", "Team", "Leadership", "Home",
    "Pricing", "Company", "Support", "Help", "Press", "Blog", "Newsletter",
    "Subscribe", "Sign", "Login", "Engineering", "Marketing", "Sales",
    "Copyright", "Reserved", "Our", "For", "And", "The", "Read", "Learn",
    "More", "View", "Latest", "Open", "Search", "Menu", "Share", "Follow",
    "Update", "Solutions", "Software", "Platform", "Customer", "Founders",
    "Founder", "CEO", "CTO", "CFO", "COO", "All",
}


def _candidate_urls(base: str) -> list[str]:
    return [f"{base.rstrip('/')}/{p}".rstrip("/") for p in PAGES]


def _domain_of(base: str) -> str:
    host = urllib.parse.urlparse(base).netloc.lower()
    return host.removeprefix("www.")


def _role_hint(email: str) -> str | None:
    """Map a role-like local part (foo@ceo.example.com, founder@...) to a title."""
    local = email.split("@")[0].lower().replace("-", "").replace(".", "")
    for part in DM_LOCAL_PARTS:
        if local == part.replace("-", ""):
            return part.upper()
    return None


def _title_in_text(text: str, roles: list[str]) -> str | None:
    """Return the longest configured role title found in `text` (word-boundary,
    case-insensitive, so 'MD' doesn't match inside 'email' or 'medical')."""
    best = None
    for role in roles:
        pat = r"(?<![A-Za-z0-9])" + re.escape(role) + r"(?![A-Za-z0-9])"
        if re.search(pat, text, re.I):
            if best is None or len(role) > len(best):
                best = role
    return best


def _first_name_candidate(text: str) -> str | None:
    """Best-effort person-name extraction from a short context window.

    Rejects capitalized phrases that are actually role titles
    ('Chief Executive Officer', 'Co-Founder', ...).
    """
    window = re.split(r"[,\n|]", text)
    for chunk in window:
        chunk = chunk.strip(" :()[]")
        m = _NAME_RE.search(chunk)
        if not m:
            continue
        cand = m.group(0).strip()
        words = [w for w in cand.split() if w not in _NAME_STOP]
        if len(words) < 2 or len(words) > 3:
            continue
        if any(w in _NAME_STOP for w in words):
            continue
        if all(w.lower() in _ROLE_WORDS for w in cand.split()):
            continue
        if len(cand) > 32:
            continue
        return cand
    return None


def mx_has_records(domain: str) -> bool | None:
    """Check the domain has MX records (receives mail). Returns None if `dig`
    is unavailable or the lookup failed."""
    if "@" in domain:
        domain = domain.split("@")[-1]
    if not shutil.which("dig"):
        return None
    try:
        out = subprocess.run(
            ["dig", "+short", "MX", domain],
            capture_output=True, text=True, timeout=12,
        ).stdout.strip()
    except Exception:  # noqa: BLE001
        return None
    lines = [ln for ln in out.splitlines() if ln.strip()]
    if not lines:
        return False
    return any(re.search(r"\d+\s+\S+\.", ln) for ln in lines)


def _local_hint_is_dm(local: str) -> bool:
    key = local.lower().replace("-", "").replace(".", "")
    return any(key == p.replace("-", "") for p in DM_LOCAL_PARTS)


def _attach_context(lines: list[str], email_idx: int, email: str,
                    roles: list[str]) -> tuple[str | None, str | None]:
    """Look at the lines around an email occurrence and try to attribute a
    decision-maker title and a person name to it. Returns (title, name)."""
    start = max(0, email_idx - 3)
    end = min(len(lines), email_idx + 2)
    window = "\n".join(lines[start:end])

    title = _title_in_text(window, roles)
    name = None
    if title:
        # prefer a name candidate that sits on a line carrying the title or email
        for ln in lines[max(0, email_idx - 1):email_idx + 1]:
            cand = _first_name_candidate(ln)
            if cand:
                name = cand
                break
        if not name:
            name = _first_name_candidate(window)
    return title, name


def verify_contacts(company: dict[str, Any], decision_roles: list[str] | None = None) -> dict[str, Any]:
    """Return a contact record for one company.

    Keys:
      emails / phones / sources     all real published values (kept for CLI compat)
      people                        [{name, title, email, source}]
      decision_makers               people whose role is a configured C-suite/founder role
      dmaker_emails                 distinct emails attributed to a decision-maker
      email_verified                bool | None — any email domain passed MX?
      mx                             {email: bool|None}
      verify_note                   short explanation string
      status                        found / partial / not_found
    """
    result = {"emails": [], "phones": [], "status": "not_found",
              "sources": {"emails": [], "phones": []},
              "people": [], "decision_makers": [], "dmaker_emails": [],
              "email_verified": None, "mx": {}, "verify_note": ""}

    site = company.get("website")
    if not site:
        return result

    parser = urllib.parse.urlparse(site if "//" in site else "//" + site)
    if not parser.scheme:
        parser = urllib.parse.urlparse("https://" + site)
    base = f"{parser.scheme}://{parser.netloc}"
    domain = _domain_of(base)
    roles = [r for r in (decision_roles or DEFAULT_ROLES) if r.strip()]

    real_emails: list[str] = []
    real_phones: list[str] = []
    email_urls: list[str] = []
    phone_urls: list[str] = []
    people: list[dict] = []

    deadline = time.monotonic() + DEADLINE_SECS
    for idx, url in enumerate(_candidate_urls(base)):
        if time.monotonic() > deadline:
            break
        allow_retry = (idx == 0)
        text = fetch(url, allow_browser_retry=allow_retry)
        if not text:
            continue
        page_emails = emails_in_text(text)
        page_phones = phones_in_text(text)
        lines = text.splitlines()

        for addr in page_emails:
            addr = addr.lower().rstrip(".")
            if any(nd in addr for nd in NONDISPOSABLE):
                continue
            if "@" not in addr:
                continue
            domain_part = addr.split("@")[1]
            if domain_part != domain and domain.split(".")[0] not in domain_part:
                continue
            if addr in real_emails:
                continue
            real_emails.append(addr)
            email_urls.append(url)

            # Attribute a role + name from the page context around this email.
            line_idx = next((li for li, ln in enumerate(lines) if addr in ln.lower()), None)
            title = None
            name = None
            if line_idx is not None:
                title, name = _attach_context(lines, line_idx, addr, roles)
            if not title:
                title = _role_hint(addr)
            people.append({
                "email": addr,
                "title": title or "",
                "name": name or "",
                "source": url,
            })

        for num in page_phones:
            if num not in real_phones:
                real_phones.append(num)
                phone_urls.append(url)
        if real_emails and real_phones:
            break

    # De-dup sources alongside emails
    unique_emails, email_src = [], []
    for e, u in zip(real_emails, email_urls):
        if e not in unique_emails:
            unique_emails.append(e)
            email_src.append(u)

    # Build the decision-maker list: a person is a decision-maker if their
    # attributed title is a configured role, OR their local part implies one.
    seen_people: dict[tuple, dict] = {}
    for p in people:
        key = (p["email"], (p["title"] or "").lower(), (p["name"] or "").lower())
        seen_people.setdefault(key, p)
    people = list(seen_people.values())

    dm = []
    for p in people:
        title = (p["title"] or "").strip()
        local = p["email"].split("@")[0]
        is_dm = bool(title) or _local_hint_is_dm(local)
        if is_dm:
            dm.append(p)
    dm = sorted(dm, key=lambda p: 0 if p["title"] else 1)

    dmaker_emails = list(dict.fromkeys(p["email"] for p in dm))

    # MX verification of every unique email domain.
    mx: dict[str, bool | None] = {}
    for e in unique_emails:
        d = e.split("@")[1]
        if d not in mx:
            mx[d] = mx_has_records(d)
        result["mx"][e] = mx[d]
    verified_domains = [ok for ok in mx.values() if ok is True]
    result["email_verified"] = bool(verified_domains)
    if dmaker_emails:
        result["verify_note"] = ("Email(s) scraped from the site; MX check "
                                 "{} on the domain.".format(
                                     "passed" if verified_domains else "not passed / inconclusive"))
    else:
        result["verify_note"] = "No decision-maker email published on the site."

    result["emails"] = unique_emails
    result["phones"] = real_phones
    result["sources"] = {"emails": email_src, "phones": phone_urls}
    result["people"] = people
    result["decision_makers"] = dm
    result["dmaker_emails"] = dmaker_emails

    if dmaker_emails:
        result["status"] = "found"
    elif unique_emails or real_phones:
        result["status"] = "partial"
    else:
        result["status"] = "not_found"
    return result


def format_people(people: list[dict]) -> str:
    """Render people as 'name | title | email || ...' for CSV/Excel."""
    rows = []
    for p in people:
        parts = [p.get("name") or "", p.get("title") or "", p.get("email") or ""]
        rows.append(" | ".join(x for x in parts if x))
    return " || ".join(rows)


if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(level=logging.INFO)
    import sys
    sample = {"name": "Example", "website": sys.argv[1] if len(sys.argv) > 1
              else "https://example.com"}
    res = verify_contacts(sample)
    print(format_people(res["decision_makers"]))
    print(res["verify_note"])