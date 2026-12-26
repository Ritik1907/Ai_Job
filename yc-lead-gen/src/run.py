"""Ktrix Lead Generation

Generic lead collection: ingest a list of target companies (JSON/CSV file or a
configurable source URL), filter, analyze pain points, draft a personalized
outreach email for each, and export a CSV + report for review.

The company list is generic — any collection of {name, website, one_liner, ...}
objects works. Lead quality is driven later by need-screening each target's own
site (src.run_agents), not by an accelerator/batch.

Usage:
    python3 -m src.run [--refresh] [--companies-file data/companies_all.json]
                       [--include "ai,saas"] [--status Active] [--max 40]
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from companies import filter_companies, load_companies, source_label  # noqa: E402
from pain_points import analyze  # noqa: E402
from mail_gen import draft_for_company  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("run")


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "company"


def main() -> int:
    parser = argparse.ArgumentParser(description="Ktrix lead generation")
    parser.add_argument("--refresh", action="store_true",
                        help="Re-download the company list from source.list_url")
    parser.add_argument("--companies-file", default=None,
                        help="Path to a generic JSON/CSV list of companies")
    parser.add_argument("--include", default=None,
                        help="Comma-separated keywords a company must match")
    parser.add_argument("--status", default=None,
                        help="Comma-separated status filter (empty = all)")
    parser.add_argument("--max", type=int, default=None,
                        help="Max companies to process")
    args = parser.parse_args()

    cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
    target = cfg["targeting"]
    company_cfg = cfg["company"]
    src = cfg.get("source", {})

    cache_file = os.path.join(ROOT, src.get("cache_file", "data/companies_all.json"))
    list_url = src.get("list_url", "")
    companies = load_companies(cache_path=cache_file, force=args.refresh,
                               list_url=list_url, file_path=args.companies_file)

    statuses = (args.status.split(",") if args.status
                else [s for s in target.get("statuses", []) if s])
    include = (args.include.split(",") if args.include
               else list(target.get("include", [])))
    max_count = args.max if args.max is not None else target.get("max_companies")

    filtered = filter_companies(companies, statuses=statuses, include=include,
                                max_count=max_count)
    src_name = source_label(cache_file, list_url, args.companies_file)
    log.info("Selected %d companies to process (source: %s)",
             len(filtered), src_name)

    out_dir = os.path.join(ROOT, "output")
    mails_dir = os.path.join(out_dir, "mails")
    if os.path.isdir(mails_dir):
        shutil.rmtree(mails_dir)
    os.makedirs(mails_dir, exist_ok=True)

    leads = []
    for idx, comp in enumerate(filtered, 1):
        name = comp.get("name", "?")
        log.info("[%d/%d] %s", idx, len(filtered), name)
        pain = analyze(comp, company_cfg["services"])
        mail = draft_for_company(comp, cfg)

        slug = slugify(name)
        mpath = os.path.join(mails_dir, f"{idx:03d}_{slug}.txt")
        with open(mpath, "w", encoding="utf-8") as fh:
            fh.write(mail)

        leads.append({
            "name": name,
            "source": src_name,
            "status": comp.get("status"),
            "website": comp.get("website") or "",
            "one_liner": comp.get("one_liner") or "",
            "industries": "; ".join(comp.get("industries") or []),
            "region": "; ".join(comp.get("regions") or []),
            "team_size": comp.get("team_size") or "",
            "isHiring": comp.get("isHiring"),
            "top_pain": pain[0]["pain"] if pain else "",
            "confidence": pain[0]["confidence"] if pain else "",
            "services_to_pitch": "; ".join(pain[0].get("services", [])) if pain else "",
            "mail_file": os.path.relpath(mpath, ROOT),
        })
        time.sleep(0.05)

    csv_path = os.path.join(out_dir, "leads.csv")
    with open(csv_path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(leads[0].keys()) if leads else [])
        if leads:
            writer.writeheader()
            writer.writerows(leads)
    log.info("Wrote %d leads to %s", len(leads), os.path.relpath(csv_path, ROOT))

    report_path = os.path.join(out_dir, "report.md")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write(f"# Ktrix Lead Generation Report ({len(leads)} companies)\n\n")
        fh.write(f"Run: {time.strftime('%Y-%m-%d %H:%M:%S')}  ·  Source: {src_name}\n\n")
        for i, lead in enumerate(leads, 1):
            fh.write(f"## {i}. {lead['name']}\n\n")
            fh.write(f"- Website: {lead['website']}\n")
            fh.write(f"- One-liner: {lead['one_liner']}\n")
            fh.write(f"- Industries: {lead['industries']}\n")
            fh.write(f"- Team size: {lead['team_size']}\n")
            if lead["top_pain"]:
                fh.write(f"- Likely pain: {lead['top_pain']} (confidence {lead['confidence']})\n")
                fh.write(f"- Services to pitch: {lead['services_to_pitch']}\n")
            fh.write(f"- Mail draft: {lead['mail_file']}\n\n")
    log.info("Wrote report to %s", os.path.relpath(report_path, ROOT))

    print(f"\nDone. {len(leads)} leads -> output/leads.csv, output/report.md, output/mails/")
    print("Next: python3 -m src.run_agents  (scrape C-suite emails, verify, score need)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())