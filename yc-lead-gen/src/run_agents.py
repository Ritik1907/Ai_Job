"""Run automation agents over existing leads.

Reads output/leads.csv (produced by `python3 -m src.run`), then for each lead:

  1. Email verifier   - crawls the target's own site for REAL, published contact
                        emails, focusing on decision-makers (CEO / CTO / CFO /
                        COO / founders / VP-engineering and similar), attributes
                        each email to a role + person from page context, and
                        runs an MX deliverability check. Nothing is generated.
  2. Need scanner     - scores how clearly the target itself signals a need for
                        the services (careers pages, about/product text) and
                        labels the lead qualified / review / reject.
  3. Personalizer     - enriches the mail draft with concrete, on-site research
                        and addresses a known decision-maker by name.

Writes updated output/leads.csv and rewrites the per-company mail drafts.

Usage:
    python3 -m src.run_agents            # emails + need + content
    python3 -m src.run_agents --emails   # email/phone verification only
    python3 -m src.run_agents --need     # need-screening only
    python3 -m src.run_agents --content  # mail personalization only
    python3 -m src.run_agents --limit 5  # first N leads
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.agents.email_verifier import (  # noqa: E402
    format_people, mx_has_records, verify_contacts,
)
from src.agents.email_finder import (  # noqa: E402
    find_decision_emails, resolve_key,
)
from src.agents.need_scanner import (  # noqa: E402
    format_evidence, scan_need,
)
from src.agents.personalizer import research, personalize_mail  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("agents")

CSV_PATH = os.path.join(ROOT, "output", "leads.csv")


def _yes_no(value: bool | None) -> str:
    if value is None:
        return "unknown (no MX data)"
    return "yes" if value else "no"


def _first_person_from_csv(cell: str) -> dict | None:
    """Recover the first {name, title, email} from a saved decision_makers cell."""
    if not cell:
        return None
    first = (cell or "").split(" || ")[0]
    parts = [p.strip() for p in first.split(" | ")]
    if len(parts) < 3 or "@" not in parts[2]:
        return None
    return {"name": parts[0], "title": parts[1], "email": parts[2]}


def _merge_finder(ver: dict, finder: list[dict]) -> None:
    """Merge email-finder decision-makers into a verified-contacts result.

    Only adds emails we don't already have from on-site scraping, MX-checks the
    new ones, and re-derives status / dmaker_emails / email_verified.
    """
    for rec in (finder or []):
        if "@" not in (rec.get("email") or ""):
            continue
        if any(p["email"] == rec["email"] for p in ver["decision_makers"]):
            continue
        ver["decision_makers"].append(rec)
        if rec["email"] not in ver["emails"]:
            ver["emails"].append(rec["email"])
            ver["sources"]["emails"].append(rec.get("source") or "hunter.io")

    if ver["decision_makers"]:
        ver["dmaker_emails"] = list(dict.fromkeys(
            p["email"] for p in ver["decision_makers"]))
        ver["status"] = "found"

    for e in ver["dmaker_emails"]:
        if e not in ver["mx"]:
            ver["mx"][e] = mx_has_records(e.split("@")[1])
    ver["email_verified"] = any(ok is True for ok in ver["mx"].values())


def checklist_for(row: dict) -> str:
    checks = []
    dm_emails = row.get("dmaker_emails") or ""
    emails = row.get("found_emails") or ""
    need = (row.get("lead_quality") or "").strip()
    if dm_emails:
        checks.append("Decision-maker email found & published on site — verify the "
                      "person before sending")
    elif emails:
        checks.append("Only generic emails found — find the CEO/CTO/CFO via "
                      "LinkedIn or the site's team page")
    else:
        checks.append("No public email — find a decision-maker via LinkedIn / "
                      "site contact form")
    if need:
        checks.append(f"Need signal: {need}")
    return " | ".join(checks)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run lead-gen agents")
    parser.add_argument("--emails", action="store_true",
                        help="run email verifier (C-suite focus) only")
    parser.add_argument("--need", action="store_true",
                        help="run need scanner only")
    parser.add_argument("--content", action="store_true",
                        help="run personalizer only")
    parser.add_argument("--limit", type=int, default=None,
                        help="max leads to process")
    parser.add_argument("--only-no-email", action="store_true",
                        help="only process leads whose dmaker_emails is empty "
                             "(re-scrape missing contacts)")
    parser.add_argument("--require-dm-email", action="store_true",
                        help="after processing, DROP leads that have no "
                             "decision-maker email published on their site "
                             "(and delete their mail drafts)")
    parser.add_argument("--email-finder", action="store_true",
                        help="force on the email-finder API even if your "
                             "config disables it (needs HUNTER_API_KEY)")
    parser.add_argument("--no-email-finder", action="store_true",
                        help="force off the email-finder API")
    args = parser.parse_args()

    any_flag = args.emails or args.need or args.content
    do_emails = args.emails or not any_flag
    do_need = args.need or not any_flag
    do_content = args.content or not any_flag

    if not os.path.exists(CSV_PATH):
        log.error("No leads.csv found. Run `python3 -m src.run` first.")
        return 1
    with open(CSV_PATH, encoding="utf-8", newline="") as fh:
        all_rows = list(csv.DictReader(fh))
    if not all_rows:
        log.error("leads.csv is empty.")
        return 1
    fieldnames = list(all_rows[0].keys())

    cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
    target = cfg["targeting"]
    services = cfg["company"]["services"]
    decision_roles = target.get("decision_roles", [])
    need_signals = list(target.get("need_signals", []))
    for svc in services:
        for kw in ("full-stack", "ai", "ml", "automation", "software",
                   "development", "agents"):
            need_signals.append(kw)
    min_need = float(target.get("min_need_score", 0.5))
    need_pages = target.get("need_pages")

    finder_cfg = cfg.get("email_finder") or {}
    finder_key = resolve_key(finder_cfg.get("api_key"))
    max_searches = int(finder_cfg.get("max_searches", 0) or 0)  # 0 = unlimited
    use_finder = bool(do_emails and not args.no_email_finder and (
        args.email_finder or finder_cfg.get("enabled", True)))
    if use_finder:
        if finder_key:
            log.info("email-finder ON: provider=hunter (max_searches=%s)",
                     max_searches or "unlimited")
        else:
            log.info("email-finder ON: no API key -> provider=agent-reach "
                     "(Jina Reader fallback, free; max_searches=%s)",
                     max_searches or "unlimited")

    rows = all_rows
    if args.only_no_email:
        rows = [r for r in all_rows
                if not (r.get("dmaker_emails") or "").strip()]
        log.info("Filtered to %d leads with no decision-maker email", len(rows))

    for col in ("contact_status", "found_emails", "found_phones", "email_sources",
                "phone_sources", "decision_makers", "dmaker_emails",
                "dmaker_sources", "email_verified", "mx_ok",
                "need_score", "need_evidence", "hiring_signal", "lead_quality",
                "personalized_by", "personalization_note", "manual_checklist"):
        if col not in fieldnames:
            fieldnames.append(col)

    limit = args.limit if args.limit else len(rows)
    log.info("Processing %d/%d leads (emails=%s need=%s content=%s)",
             limit, len(rows), do_emails, do_need, do_content)

    searches_used = 0
    finder_warned = False

    for i, row in enumerate(rows[:limit], 1):
        name = row["name"]
        log.info("[%d/%d] %s", i, limit, name)
        company = {
            "name": name,
            "website": row.get("website") or "",
            "one_liner": row.get("one_liner") or "",
        }

        if do_emails:
            ver = verify_contacts(company, decision_roles=decision_roles)
            if use_finder and ver.get("dmaker_emails"):
                log.info("  finder skipped (site already yielded decision-maker "
                         "email(s))")
            elif use_finder:
                if max_searches and searches_used >= max_searches:
                    if not finder_warned:
                        log.warning("email-finder search cap reached "
                                    "(%s); skipping the rest", max_searches)
                        finder_warned = True
                else:
                    domain = (company.get("website") or "").split("//")[-1]
                    domain = domain.split("/")[0]
                    finder_dms, finder_prov = find_decision_emails(
                        domain, company.get("website") or "",
                        roles=decision_roles, api_key=finder_key)
                    searches_used += 1
                    _merge_finder(ver, finder_dms)
                    if finder_dms:
                        log.info("  finder(%s) added %d decision-maker email(s)",
                                 finder_prov, len(finder_dms))
            row["contact_status"] = ver["status"]
            row["found_emails"] = "; ".join(ver["emails"])
            row["found_phones"] = "; ".join(ver["phones"])
            row["email_sources"] = "; ".join(dict.fromkeys(ver["sources"]["emails"]))
            row["phone_sources"] = "; ".join(dict.fromkeys(ver["sources"]["phones"]))
            row["decision_makers"] = format_people(ver["decision_makers"])
            row["dmaker_emails"] = "; ".join(ver["dmaker_emails"])
            row["dmaker_sources"] = "; ".join(
                dict.fromkeys(p["source"] for p in ver["decision_makers"]))
            row["email_verified"] = _yes_no(ver["email_verified"])
            row["mx_ok"] = "; ".join(
                f"{e}:{_yes_no(ok)}" for e, ok in ver["mx"].items() if not ok)
            log.info("  contacts: status=%s decision_makers=%d emails=%s",
                     ver["status"], len(ver["decision_makers"]),
                     ver["dmaker_emails"] or ver["emails"] or "-")
            time.sleep(0.1)

        if do_need:
            scan = scan_need(company, signals=need_signals, pages=need_pages,
                             min_score=min_need)
            row["need_score"] = scan["need_score"]
            row["need_evidence"] = format_evidence(scan["need_evidence"])
            row["hiring_signal"] = "yes" if scan["hiring_signal"] else "no"
            row["lead_quality"] = scan["decision"]
            log.info("  need: score=%s decision=%s hiring=%s (%d pages)",
                     scan["need_score"], scan["decision"],
                     scan["hiring_signal"], scan["pages_scanned"])
            time.sleep(0.1)

        if do_content:
            mail_path = os.path.join(ROOT, row["mail_file"])
            if os.path.exists(mail_path):
                with open(mail_path, encoding="utf-8") as fh:
                    mail = fh.read()
                res = research(company)
                person = None
                if do_emails:
                    for p in (ver.get("decision_makers") or []):
                        if p.get("name") and p.get("email"):
                            person = p
                            break
                if not person:
                    person = _first_person_from_csv(row.get("decision_makers"))
                new_mail, note = personalize_mail(mail, company, res, person=person)
                with open(mail_path, "w", encoding="utf-8") as fh:
                    fh.write(new_mail)
                row["personalized_by"] = "personalizer_agent"
                row["personalization_note"] = note
                log.info("  %s", note)
                time.sleep(0.1)

        row["manual_checklist"] = checklist_for(row)

    # Sort so qualified, contact-ready leads float to the top of the sheet.
    order = {"qualified": 0, "review": 1, "reject": 2, "": 2}
    all_rows.sort(key=lambda r: (order.get((r.get("lead_quality") or "").strip(), 2),
                                 0 if (r.get("dmaker_emails") or "").strip() else 1))

    if args.require_dm_email:
        kept, dropped = [], []
        for r in all_rows:
            if (r.get("dmaker_emails") or "").strip():
                kept.append(r)
            else:
                dropped.append(r)
                mail_path = os.path.join(ROOT, (r.get("mail_file") or "").strip() or "")
                if mail_path and os.path.exists(mail_path):
                    os.remove(mail_path)
        all_rows = kept
        log.info("--require-dm-email: kept %d leads with a decision-maker email, "
                 "dropped %d without one (mail drafts removed).",
                 len(kept), len(dropped))

    with open(CSV_PATH, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_rows)

    qualified = sum(1 for r in all_rows
                    if (r.get("lead_quality") or "").strip() == "qualified")
    log.info("Updated %s (%d rows; %d qualified). "
             "Now run `python3 -m src.export_xlsx` to build the workbook.",
             CSV_PATH, len(all_rows), qualified)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())