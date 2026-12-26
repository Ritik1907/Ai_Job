"""Basic lead-gen dashboard web UI (stdlib only).

Serves output/leads.csv + output/sent_log.csv + the mail drafts in
output/mails/ as a single-page dashboard, so you can:

  - review every scraped lead (decision-makers, verified emails, need score,
    lead quality) and
  - see exactly which mail was sent to which email address (and failures).

Data is re-read from the CSVs on every request, so the page reflects new runs
and sends without a restart. It refreshes itself every 30s.

Usage:
    python3 -m src.web                  # http://127.0.0.1:8000
    python3 -m src.web --port 8080      # custom port
    python3 -m src.web --host 0.0.0.0   # expose on the network
    python3 -m src.web --open           # open the browser automatically
"""

from __future__ import annotations

import argparse
import csv
import html
import os
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

LEADS_CSV = os.path.join(ROOT, "output", "leads.csv")
SENT_CSV = os.path.join(ROOT, "output", "sent_log.csv")
MAILS_DIR = os.path.join(ROOT, "output", "mails")

REFRESH_SECS = 30


def _read_csv(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _esc(v) -> str:
    return html.escape(str(v if v is not None else ""), quote=True)


def _mtime(path: str) -> str:
    if not os.path.exists(path):
        return "-"
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(path)))


def _quality_color(lq: str) -> str:
    return {
        "qualified": "#1e7e34",
        "review": "#b97a00",
        "reject": "#b02a37",
        "not scored": "#6c757d",
    }.get((lq or "not scored").strip().lower(), "#6c757d")


def _status_color(status: str) -> str:
    return {"sent": "#1e7e34", "failed": "#b02a37",
            "found": "#1e7e34", "partial": "#b97a00",
            "not_found": "#b02a37", "not found": "#b02a37"}.get(
        (status or "").strip().lower(), "#6c757d")


CSS = """
:root{--ink:#1a202c;--muted:#64748b;--line:#e2e8f0;--bg:#f1f5f9;--card:#fff}
*{box-sizing:border-box}
body{margin:0;font:14px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--ink)}
header{background:#0f172a;color:#e2e8f0;padding:16px 24px;display:flex;align-items:center;gap:16px;flex-wrap:wrap}
header h1{font-size:18px;margin:0;color:#fff} header .sub{color:#94a3b8;font-size:12px}
header .refresh{margin-left:auto;color:#94a3b8;font-size:12px}
header a{color:#7dd3fc}
main{padding:20px 24px;max-width:1400px;margin:0 auto}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:16px 0 22px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;box-shadow:0 1px 2px rgba(0,0,0,.04)}
.card .num{font-size:26px;font-weight:700}
.card .lbl{color:var(--muted);font-size:12px;margin-top:2px}
h2{font-size:16px;margin:26px 0 10px;display:flex;align-items:center;gap:10px}
h2 .count{color:var(--muted);font-weight:400;font-size:13px}
.tbl-wrap{background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:auto;box-shadow:0 1px 2px rgba(0,0,0,.04)}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:top;white-space:nowrap}
th{background:#f8fafc;color:#334155;font-size:11px;text-transform:uppercase;letter-spacing:.04em;position:sticky;top:0}
tr:last-child td{border-bottom:none}
tr:hover td{background:#f8fafc}
.badge{display:inline-block;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:600;color:#fff}
.wrap{white-space:normal;max-width:340px}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
.mail-view{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:20px}
.mail-view pre{white-space:pre-wrap;font-family:ui-monospace,Menlo,monospace;font-size:13px}
.a{color:#0b5cad;text-decoration:none}.a:hover{text-decoration:underline}
.grey{color:var(--muted)}
.empty{color:var(--muted);padding:14px 16px}
footer{color:var(--muted);font-size:12px;padding:14px 24px}
"""


def _summary(leads, sent) -> list[tuple[str, str]]:
    def q(level):
        return sum(1 for r in leads
                   if (r.get("lead_quality") or "").strip().lower() == level)

    dm = sum(1 for r in leads if (r.get("dmaker_emails") or "").strip())
    has_email = sum(1 for r in leads
                    if (r.get("dmaker_emails") or r.get("found_emails") or "").strip())
    sent_ok = sum(1 for r in sent if (r.get("status") or "").strip() == "sent")
    failed = sum(1 for r in sent if (r.get("status") or "").strip().lower().startswith("fail"))
    return [
        ("Leads", str(len(leads))),
        ("With C-suite email", str(dm)),
        ("With any scraped email", str(has_email)),
        ("Qualified", str(q("qualified"))),
        ("Review", str(q("review"))),
        ("Reject", str(q("reject"))),
        ("Emails sent", str(sent_ok)),
        ("Failed", str(failed)),
    ]


def _latest_send_by_mail(sent: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in sent:
        key = (r.get("mail_file") or "").strip()
        if not key:
            continue
        prev = out.get(key)
        if prev is None or (r.get("status") or "").strip() == "sent":
            out[key] = r
    return out


def page_index() -> bytes:
    leads = _read_csv(LEADS_CSV)
    sent = _read_csv(SENT_CSV)
    latest = _latest_send_by_mail(sent)

    cards = "".join(
        f'<div class="card"><div class="num">{_esc(n)}</div>'
        f'<div class="lbl">{_esc(l)}</div></div>'
        for l, n in _summary(leads, sent)
    )

    lead_rows = []
    for r in leads:
        name = _esc(r.get("name", ""))
        website = _esc(r.get("website", ""))
        site = (r.get("website") or "").strip()
        site_html = (f'<a class="a" href="{_esc(site)}" target="_blank">{_esc(website)}</a>'
                     if site else website)
        dmk = (r.get("decision_makers") or "").strip()
        dmk_html = _esc(dmk) if dmk else '<span class="grey">-</span>'
        email = (r.get("dmaker_emails") or r.get("found_emails") or "").strip()
        email_html = (f'<span class="mono">{_esc(email)}</span>'
                      if email else '<span class="grey">Not found</span>')
        verified = (r.get("email_verified") or "").strip()
        mx = (r.get("mx_ok") or "").strip()
        verified_txt = mx if mx else verified
        cstatus = (r.get("contact_status") or "not_found").strip()
        cstatus_badge = (f'<span class="badge" style="background:{_status_color(cstatus)}">'
                         f'{_esc(cstatus)}</span>')
        need = _esc(r.get("need_score", ""))
        lq = (r.get("lead_quality") or "Not scored").strip()
        lq_badge = (f'<span class="badge" style="background:{_quality_color(lq)}">'
                    f'{_esc(lq)}</span>')
        hiring = "Hiring" if (r.get("hiring_signal") or "").strip() == "yes" else "—"
        mf = (r.get("mail_file") or "").strip()
        mf_html = (f'<a class="a" href="/mail/{os.path.basename(mf)}">view</a>'
                   if mf else '<span class="grey">-</span>')

        # Sent status for this lead's mail draft
        rec = latest.get(mf)
        if rec:
            st = (rec.get("status") or "").strip()
            recips = (rec.get("recipients") or "").strip()
            sent_badge = (f'<span class="badge" style="background:{_status_color(st)}">'
                          f'{_esc(st)}</span>')
            sent_html = (f'{sent_badge}<div class="mono">{_esc(recips)}</div>'
                         f'<div class="grey">{_esc(rec.get("ts", ""))}</div>')
        else:
            sent_html = '<span class="grey">Not sent</span>'

        lead_rows.append(
            f"<tr><td>{name}<div class=\"grey\">{_esc(r.get('source', ''))}</div></td>"
            f"<td>{site_html}</td>"
            f"<td>{dmk_html}</td><td>{email_html}<div class=\"grey\">{_esc(verified_txt)}</div></td>"
            f"<td>{cstatus_badge}</td><td>{_esc(need)}</td><td>{lq_badge}</td>"
            f"<td>{hiring}</td><td>{mf_html}</td><td>{sent_html}</td></tr>"
        )
    leads_tbl = ("<table><tr><th>Company</th><th>Website</th>"
                 "<th>Decision makers</th><th>Email (scraped)</th><th>Contact</th>"
                 "<th>Need</th><th>Quality</th><th>Hiring</th><th>Mail</th><th>Send status</th></tr>"
                 + "".join(lead_rows)
                 + "</table>") if lead_rows else \
        '<div class="empty">No leads yet — run <code>python3 -m src.run</code> first.</div>'

    sent_rows = []
    for r in sent:
        st = (r.get("status") or "").strip()
        badge = (f'<span class="badge" style="background:{_status_color(st)}">'
                 f'{_esc(st)}</span>')
        mf = (r.get("mail_file") or "").strip()
        mf_html = (f'<a class="a" href="/mail/{os.path.basename(mf)}">view</a>'
                   if mf else '-')
        err = (r.get("error") or "").strip()
        err_html = f'<div class="wrap grey">{_esc(err)}</div>' if err else ''
        sent_rows.append(
            f"<tr><td class=\"mono\">{_esc(r.get('ts', ''))}</td>"
            f"<td>{_esc(r.get('company', ''))}</td>"
            f"<td class=\"mono wrap\">{_esc(r.get('recipients', ''))}</td>"
            f"<td>{mf_html}</td><td>{badge}{err_html}</td></tr>"
        )
    sent_tbl = ("<table><tr><th>Time</th><th>Company</th><th>Sent to (email)</th>"
                "<th>Mail</th><th>Status</th></tr>"
                + "".join(sent_rows)
                + "</table>") if sent_rows else \
        '<div class="empty">No sends recorded yet.</div>'

    body = f"""
<header>
  <h1>Ktrix Lead Dashboard</h1>
  <span class="sub">Scraped leads + send log</span>
  <span class="refresh">auto-refresh {REFRESH_SECS}s · <a href="/">refresh now</a></span>
</header>
<main>
  <div class="cards">{cards}</div>

  <h2>Leads <span class="count">({len(leads)}) · leads.csv updated {_esc(_mtime(LEADS_CSV))}</span></h2>
  <div class="tbl-wrap">{leads_tbl}</div>

  <h2>Sent log <span class="count">({len(sent)}) · sent_log.csv updated {_esc(_mtime(SENT_CSV))}</span></h2>
  <div class="tbl-wrap">{sent_tbl}</div>
</main>
<footer>Data read live from output/leads.csv and output/sent_log.csv.</footer>
<meta http-equiv="refresh" content="{REFRESH_SECS}">
"""
    doc = ("<!doctype html><html><head><meta charset='utf-8'>"
           "<title>Lead Dashboard</title><style>" + CSS + "</style></head>"
           + "<body>" + body + "</body></html>")
    return doc.encode("utf-8")


def page_mail(name: str) -> bytes:
    path = os.path.join(MAILS_DIR, os.path.basename(name))
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    body = f"""
<header><h1>Mail draft</h1><span class="refresh"><a href="/">← back to dashboard</a></span></header>
<main><div class="mail-view"><pre>{_esc(text)}</pre></div></main>"""
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>Mail: {_esc(name)}</title>"
            f"<style>{CSS}</style></head><body>{body}</body></html>").encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            payload, code = page_index(), 200
        elif path.startswith("/mail/"):
            mail_name = os.path.basename(path[len("/mail/"):])
            if os.path.exists(os.path.join(MAILS_DIR, mail_name)):
                payload, code = page_mail(mail_name), 200
            else:
                payload = (b"<!doctype html><html><head><meta charset='utf-8'>"
                           b"<title>Not found</title></head><body><h2>Mail not found</h2>"
                           b"<a href='/'>dashboard</a></body></html>")
                code = 404
        else:
            payload = (b"<!doctype html><html><head><meta charset='utf-8'>"
                       b"<title>404</title></head><body><h2>404</h2>"
                       b"<a href='/'>dashboard</a></body></html>")
            code = 404
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, fmt, *args):  # quiet by default, note sends
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


def main() -> int:
    parser = argparse.ArgumentParser(description="Ktrix lead dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--open", action="store_true", help="open the browser")
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://{args.host}:{args.port}/"
    print(f"Lead dashboard running at {url}  (Ctrl+C to stop)")
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())