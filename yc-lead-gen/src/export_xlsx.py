"""Export scored, verified leads to a formatted Excel workbook.

Reads output/leads.csv (enriched by run_agents) and writes a .workbook with:
  - a "Leads" sheet, one row per target, with REAL scraped emails/phones only
  - decision-makers (name | title | email) attributed from the site
  - a "Contact Status" column (Found / Partial / Not found) + MX verification
  - lead quality (qualified / review / reject) driven by on-site need signals
  - missing/absent contacts shown as "Not found on site" (never invented)
  - a "Coverage" summary sheet and a per-row "Notes" column

No contacts are fabricated. If a lead has no verified contact, its email/phone
cells say "Not found on site - verify manually".

Usage:
    python3 -m src.export_xlsx [--input output/leads.csv] [--output output/leads.xlsx]
"""

from __future__ import annotations

import argparse
import csv
import logging
import os
import sys

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
except ImportError:  # pragma: no cover
    sys.exit("openpyxl is required. Install with: pip install openpyxl")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

MISSING = "Not found on site - verify manually"

STATUS_LABEL = {
    "found": "Found",
    "partial": "Partial - enrich manually",
    "not_found": "Not found",
}

HEADER = ["Company", "Source", "Website",
          "Decision Makers (name | title | email)",
          "Contact Email (scraped & verified)", "Phone (scraped)",
          "Email Source", "Contact Status", "MX Verified",
          "Need Score", "Lead Quality", "Need Evidence",
          "Team Size", "Region", "One-Liner", "Top Pain",
          "Services to Pitch", "Manual verification checklist", "Mail File"]


def _fmt(cell: str) -> str:
    cell = (cell or "").strip()
    return cell if cell else MISSING


def _sources(cell: str) -> str:
    cell = (cell or "").strip()
    return cell if cell else "-"


def _mx_label(row: dict) -> str:
    mv = (row.get("mx_ok") or "").strip()
    if mv:
        return "Check failed (see note)"
    ev = (row.get("email_verified") or "").strip()
    if ev == "yes":
        return "Yes"
    if ev == "no":
        return "No"
    return "Unknown"


def export(input_csv: str, output_xlsx: str) -> str:
    if not os.path.exists(input_csv):
        raise FileNotFoundError(f"{input_csv} not found")

    with open(input_csv, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    wb = Workbook()
    ws = wb.active
    ws.title = "Leads"
    ws.append(HEADER)

    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(bold=True, color="FFFFFF")
    for c in range(1, len(HEADER) + 1):
        cell = ws.cell(row=1, column=c)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    status_fill = {
        "Found": PatternFill("solid", fgColor="C6EFCE"),
        "Partial - enrich manually": PatternFill("solid", fgColor="FFEB9C"),
        "Not found": PatternFill("solid", fgColor="FFC7CE"),
    }
    quality_fill = {
        "qualified": PatternFill("solid", fgColor="C6EFCE"),
        "review": PatternFill("solid", fgColor="FFEB9C"),
        "reject": PatternFill("solid", fgColor="FFC7CE"),
    }

    def rc(row, col):
        return ws.cell(row=row, column=col)

    for i, r in enumerate(rows, start=2):
        status = STATUS_LABEL.get((r.get("contact_status") or "").strip(), "Not found")
        quality = (r.get("lead_quality") or "").strip().lower()
        ws.append([
            r.get("name", ""),
            r.get("source", ""),
            r.get("website", ""),
            r.get("decision_makers") or "Not found",
            _fmt(r.get("dmaker_emails") or r.get("found_emails")),
            _fmt(r.get("found_phones")),
            _sources(r.get("dmaker_sources") or r.get("email_sources")),
            status,
            _mx_label(r),
            r.get("need_score", ""),
            (r.get("lead_quality") or "Not scored").title(),
            r.get("need_evidence", "")[:350],
            r.get("team_size", ""),
            r.get("region", ""),
            (r.get("one_liner") or "")[:220],
            r.get("top_pain", ""),
            r.get("services_to_pitch", ""),
            r.get("manual_checklist") or "",
            r.get("mail_file") or "",
        ])
        # Style status cell (col 8) and quality cell (col 11)
        stat = rc(i, 8)
        if status in status_fill:
            stat.fill = status_fill[status]
            stat.font = Font(bold=True)
        qual = rc(i, 11)
        if quality in quality_fill:
            qual.fill = quality_fill[quality]
            qual.font = Font(bold=True)
        # wrap long cells
        for col in (4, 5, 7, 9, 12, 15, 16, 18):
            rc(i, col).alignment = Alignment(wrap_text=True, vertical="top")

    # Column widths
    widths = [22, 14, 32, 46, 28, 20, 28, 20, 14, 10, 14, 60, 10, 22, 40, 44,
              32, 52, 30]
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w
    ws.freeze_panes = "A2"

    # Summary sheet
    ws2 = wb.create_sheet("Coverage")
    total = len(rows)
    found = sum(1 for r in rows if (r.get("contact_status") or "").strip() == "found")
    partial = sum(1 for r in rows if (r.get("contact_status") or "").strip() == "partial")
    notfound = total - found - partial
    qualified = sum(1 for r in rows
                    if (r.get("lead_quality") or "").strip().lower() == "qualified")
    review = sum(1 for r in rows
                 if (r.get("lead_quality") or "").strip().lower() == "review")
    reject = sum(1 for r in rows
                 if (r.get("lead_quality") or "").strip().lower() == "reject")

    ws2.append(["Metric", "Value"])
    ws2.append(["Total leads", total])
    ws2.append(["Decision-maker email found on site (Found)", found])
    ws2.append(["Partial contact (generic email / enrich manually)", partial])
    ws2.append(["No contact found on site (verify manually)", notfound])
    ws2.append([])
    ws2.append(["Qualified (need signal found)", qualified])
    ws2.append(["Review (weak need signal)", review])
    ws2.append(["Reject (no need signal)", reject])
    ws2.append([])
    ws2.append(["Note", "Only emails/phones scraped from each company's own website are listed."])
    ws2.append(["Note", "Decision-maker emails are those published next to a CEO/CTO/CFO/COO/founder-style title on the site."])
    ws2.append(["Note", "A lead is qualified when the target itself states a need for the services (hiring, building, scaling, automating)."])
    ws2.append(["Note", "Cells showing 'Not found on site - verify manually' need a human check (LinkedIn, site /contact, etc.) - nothing is invented."])
    ws2.column_dimensions["A"].width = 62
    ws2.column_dimensions["B"].width = 32
    for cell in (ws2["A1"], ws2["B1"]):
        cell.fill = header_fill
        cell.font = header_font

    os.makedirs(os.path.dirname(output_xlsx) or ".", exist_ok=True)
    wb.save(output_xlsx)
    return output_xlsx


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=os.path.join(ROOT, "output", "leads.csv"))
    parser.add_argument("--output", default=os.path.join(ROOT, "output", "leads.xlsx"))
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    out = export(args.input, args.output)
    # Quick coverage summary
    with open(args.input, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    found = sum(1 for r in rows if (r.get("contact_status") or "").strip() == "found")
    partial = sum(1 for r in rows if (r.get("contact_status") or "").strip() == "partial")
    qualified = sum(1 for r in rows
                    if (r.get("lead_quality") or "").strip().lower() == "qualified")
    print(f"Wrote {out} ({len(rows)} leads; {found} found, {partial} partial, "
          f"{len(rows)-found-partial} not found; {qualified} qualified)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())