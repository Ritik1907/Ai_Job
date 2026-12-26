"""Email-finder API integration (Hunter.io v2) for decision-maker emails.

Complements on-site scraping in run_agents. Hunter returns emails that already
exist in its database and links each one to the page(s) where it was found —
we never synthesise addresses (no guessing / no first-name+domain patterns).
Only *personal* (non-generic) emails whose position matches the configured
decision-maker roles are accepted, so the result stays C-suite / founder-only.

Deliverability is still gated by the free MX (dig) check in email_verifier;
Hunter's verifier endpoint can be enabled optionally (verify_with_hunter) but
uses API credits.

No-API fallback (Agent-Reach / Jina Reader):
  When no API key is available, `find_decision_emails` falls back on the
  Agent-Reach zero-config channel: Jina Reader (https://r.jina.ai/<url>) reads
  the company's own team/leadership/contact pages with JS rendering, and the
  same role-attribution rules (title context + role-local-part hints) extract
  published decision-maker emails. Free, no key required.

API key resolution order:
  1. env var HUNTER_API_KEY
  2. config.json  ->  email_finder.api_key
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from src.agents._fetch import emails_in_text  # noqa: E402
import src.agents.email_verifier as _ev  # noqa: E402

log = logging.getLogger("email_finder")

HUNTER_API = "https://api.hunter.io/v2"
JINA_READER = "https://r.jina.ai/"
AR_FALLBACK_PAGES = ["", "contact", "team", "about", "about-us", "company",
                     "leadership", "founders", "meet-the-team"]
DEFAULT_TIMEOUT = 20
DEFAULT_SLEEP = 1.0  # Hunter free tier: ~2 req/s
AR_SLEEP = 2.0       # Jina Reader free tier: ~20 req/min
AR_MAX_PAGES = 2     # keep the free fallback fast
AR_BUDGET_SECS = 45  # per-domain hard stop


def _http_get(url: str, timeout: int) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "lead-gen/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8", "replace"))


def resolve_key(api_key: str | None = None) -> str:
    return (api_key or os.environ.get("HUNTER_API_KEY") or "").strip()


def _norm_pos(position: str) -> str:
    return (position or "").lower().strip()


def matches_decision_role(position: str, roles: list[str]) -> bool:
    """True if a Hunter position string contains one of the decision roles."""
    pos = _norm_pos(position)
    if not pos:
        return False
    for role in (roles or []):
        if role and role.lower().strip() in pos:
            return True
    return False


def hunter_domain_search(
    domain: str,
    api_key: str,
    roles: list[str] | None = None,
    timeout: int = DEFAULT_TIMEOUT,
    sleep: float = DEFAULT_SLEEP,
) -> list[dict] | None:
    """Return decision-maker records for a domain via Hunter domain-search.

    Record shape matches email_verifier.people entries:
        {"email", "title", "name", "source", "sources"}

    Returns None on a transport/could-not-search error so callers can treat it
    as "no data" and keep the on-site results.
    """
    if not api_key:
        return []
    qs = urllib.parse.urlencode({"domain": domain, "api_key": api_key})
    url = f"{HUNTER_API}/domain-search?{qs}"
    try:
        data = _http_get(url, timeout)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:200]
        log.warning("hunter domain-search %s -> HTTP %s: %s", domain,
                    exc.code, body)
        return None
    except Exception as exc:  # noqa: BLE001
        log.warning("hunter domain-search %s -> %s", domain, exc)
        return None

    try:
        emails = (data.get("data") or {}).get("emails") or []
    except AttributeError:
        emails = []

    found: list[dict] = []
    for em in emails:
        if (em.get("type") or "").lower() != "personal":
            continue
        pos = em.get("position") or ""
        if not matches_decision_role(pos, roles):
            continue
        email = (em.get("value") or "").strip().lower()
        if not email or "@" not in email:
            continue
        srcs = [s.get("uri") for s in (em.get("sources") or [])
                if isinstance(s, dict) and s.get("uri")]
        found.append({
            "email": email,
            "title": pos or "Decision-maker",
            "name": " ".join(x for x in
                             [(em.get("first_name") or ""), (em.get("last_name") or "")]
                             if x),
            "source": srcs[0] if srcs else "hunter.io",
            "sources": srcs,
        })

    # De-dup by email, prefer the entry with a fuller name/title.
    best: dict[str, dict] = {}
    for rec in found:
        prev = best.get(rec["email"])
        if prev is None or len((rec["name"] or "").split()) > len(
                (prev["name"] or "").split()):
            best[rec["email"]] = rec
    result = list(best.values())
    log.info("hunter: %s -> %d decision-maker email(s)", domain, len(result))
    if sleep:
        time.sleep(sleep)
    return result


def hunter_verify(email: str, api_key: str,
                  timeout: int = DEFAULT_TIMEOUT) -> str | None:
    """Optional Hunter deliverability check. Returns status like
    'deliverable' / 'undeliverable' / 'unknown', or None on search failure."""
    if not api_key or "@" not in email:
        return None
    qs = urllib.parse.urlencode({"email": email, "api_key": api_key})
    url = f"{HUNTER_API}/email-verifier?{qs}"
    try:
        data = _http_get(url, timeout)
    except Exception as exc:  # noqa: BLE001
        log.warning("hunter email-verifier %s -> %s", email, exc)
        return None
    return (data.get("data") or {}).get("status")


def _jina_read(url: str, timeout: int = DEFAULT_TIMEOUT) -> str | None:
    """Read a page via Jina Reader (Agent-Reach's free web channel)."""
    try:
        req = urllib.request.Request(
            JINA_READER + url,
            headers={"User-Agent": "lead-gen/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return resp.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001
        log.debug("jina %s -> %s", url, exc)
        return None


def agent_reach_search(
    domain: str,
    website: str,
    roles: list[str] | None = None,
    timeout: int = DEFAULT_TIMEOUT,
    sleep: float = AR_SLEEP,
    max_pages: int = AR_MAX_PAGES,
    budget: float = AR_BUDGET_SECS,
) -> list[dict] | None:
    """Decision-maker emails via Agent-Reach / Jina Reader (no API key).

    Reads the company's own team/leadership/contact pages through the Jina
    Reader proxy (renders JS that plain requests can't), then reuses the
    email-verifier's role attribution (title in page context, else the
    role-local-part hint) to decide who is a decision-maker.

    Returns records shaped like Hunter's ({email, title, name, source,
    sources}) or [] when nothing usable is found.
    """
    if not website:
        return []
    base = website.strip()
    if "//" not in base:
        base = "https://" + base
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme not in ("http", "https"):
        return []
    root = f"{parsed.scheme}://{parsed.netloc}"
    roles = [r for r in (roles or _ev.DEFAULT_ROLES) if r.strip()]

    found: dict[str, dict] = {}
    start = time.monotonic()
    for path in AR_FALLBACK_PAGES[:max_pages]:
        if time.monotonic() - start > budget:
            log.debug("agent-reach budget exhausted for %s", domain)
            break
        url = root + ("" if not path else "/" + path.lstrip("/"))
        text = _jina_read(url, timeout)
        if text:
            lines = text.splitlines()
            for addr in emails_in_text(text):
                addr = addr.lower().rstrip(".")
                if any(nd in addr for nd in _ev.NONDISPOSABLE):
                    continue
                if "@" not in addr:
                    continue
                dom_part = addr.split("@")[1]
                if dom_part != domain and domain.split(".")[0] not in dom_part:
                    continue
                line_idx = next(
                    (li for li, ln in enumerate(lines) if addr in ln.lower()), None)
                title = None
                name = None
                if line_idx is not None:
                    title, name = _ev._attach_context(lines, line_idx, addr, roles)  # noqa: SLF001
                if not title:
                    title = _ev._role_hint(addr)  # noqa: SLF001
                local = addr.split("@")[0]
                if not (title or _ev._local_hint_is_dm(local)):  # noqa: SLF001
                    continue
                prev = found.get(addr)
                if prev is None:
                    found[addr] = {
                        "email": addr,
                        "title": title or "Decision-maker",
                        "name": name or "",
                        "source": f"jina://{url}",
                        "sources": [url],
                    }
            if found:
                break  # enough — stop spending the free rate limit
        if sleep:
            time.sleep(sleep)

    result = list(found.values())
    if result:
        log.info("agent-reach(jina): %s -> %d decision-maker email(s)",
                 domain, len(result))
    return result


def find_decision_emails(
    domain: str,
    website: str,
    roles: list[str] | None = None,
    api_key: str | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> tuple[list[dict], str]:
    """Dispatch to the best available email finder.

    Hunter.io when an API key is present, otherwise the Agent-Reach / Jina
    Reader fallback (free, no key). Returns (records, provider_name).
    """
    key = resolve_key(api_key)
    if key:
        return hunter_domain_search(domain, key, roles, timeout=timeout,
                                    sleep=DEFAULT_SLEEP), "hunter"
    return (agent_reach_search(domain, website, roles=roles, timeout=timeout)
            or []), "agent-reach"


if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(level=logging.INFO)
    if len(sys.argv) < 2:
        print("usage: python3 -m src.agents.email_finder <domain> [website] "
              "[role1,role2]")
        sys.exit(2)
    dom = sys.argv[1]
    site = sys.argv[2] if len(sys.argv) > 2 else ""
    roles = [r for r in (sys.argv[3].split(",") if len(sys.argv) > 3 else
                         ["ceo", "cfo", "cto", "coo", "founder"]) if r]
    for rec, prov in (find_decision_emails(dom, site, roles),):
        print(f"provider: {prov}")
        for r in rec:
            print(f"{r['email']}  {r['title']}  {r['name']}")