"""Send drafted outreach emails over SMTP (Hostinger / Gmail).

Reads the lead list (output/leads.csv by default; an existing output/leads.xlsx
workbook also works) plus the per-company draft files in output/mails/ and sends
each one over the configured SMTP server with a small random delay between
sends. The endpoint comes from config.json -> mailing.smtp (defaults to
Hostinger's smtp.hostinger.com).

Auth methods:

* password  (default) -- regular SMTP login with the mailbox password. For
  Hostinger this is the email account's own password. For Gmail it is an
  App Password (enable 2-Step Verification, then create one at
  https://myaccount.google.com/apppasswords).
* oauth2    -- Gmail XOAUTH2 with a GCP OAuth client + refresh token. Only the
  standard library is used (urllib) to mint the short-lived access token.

Credentials never go into config.json. They are read (in order) from CLI flags,
the credentials file at output/smtp_credentials.json, or environment variables:

    SMTP_USER  SMTP_PASSWORD                             (password)
    GMAIL_USER GMAIL_APP_PASSWORD                        (password, gmail)

Credentials file shape (output/smtp_credentials.json, gitignored via output/):

    {
      "user": "partnerships@ktrixsolutions.in",
      "auth": "password",
      "password": "your-mailbox-password"
    }

Every send is recorded in output/sent_log.csv keyed by mail file, so re-running
the tool will NOT resend the same draft unless --resend is passed.

Usage:
    python3 -m src.sender --dry-run                          # preview only
    python3 -m src.sender --limit 2                          # first 2 leads
    python3 -m src.sender --delay 45 --jitter 10             # custom delay
"""

from __future__ import annotations

import argparse
import base64
import csv
import imaplib
import json
import logging
import html
import os
import random
import re
import smtplib
import sys
import time
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from urllib.parse import urlencode
from urllib.request import Request, urlopen

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

DEFAULT_INPUT = os.path.join("output", "leads.csv")
DEFAULT_CREDS = os.path.join("output", "smtp_credentials.json")
DEFAULT_LOG = os.path.join("output", "sent_log.csv")

EMAIL_COLUMNS = ["dmaker_emails", "Contact Email (scraped & verified)",
                 "found_emails", "Contact Email (scraped)"]
MAILFILE_COLUMNS = ["mail_file", "Mail File"]

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("sender")


def load_config() -> dict:
    with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------------------- #
# Input loading (CSV or XLSX)
# --------------------------------------------------------------------------- #

def _slugify(name: str) -> str:
    import re
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s or "company"


def load_leads(path: str) -> list[dict]:
    path = os.path.join(ROOT, path) if not os.path.isabs(path) else path
    if path.endswith(".xlsx"):
        return _load_leads_xlsx(path)
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"{path} not found. Generate it first: python3 -m src.run; "
            f"python3 -m src.export_xlsx"
        )
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _load_leads_xlsx(path: str) -> list[dict]:
    try:
        from openpyxl import load_workbook
    except ImportError:
        sys.exit("openpyxl is required to read xlsx input: pip install openpyxl")
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb["Leads"] if "Leads" in wb.sheetnames else wb.active
    rows = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h else "" for h in next(rows)]
    return [dict(zip(header, r)) for r in rows]


def _pick(row: dict, column_candidates: list[str]) -> str:
    keys = {str(k).strip() for k in row.keys()}
    for cand in column_candidates:
        if cand in keys:
            return cand
    return column_candidates[0]


def parse_recipients(value) -> list[str]:
    """Split a scraped-email cell into clean addresses."""
    if not value:
        return []
    out = []
    for chunk in str(value).replace(",", ";").split(";"):
        email = chunk.strip()
        if email.count("@") == 1 and "." in email.split("@")[1]:
            out.append(email)
    return out


def parse_mail_file(path: str) -> tuple[str, str]:
    """Return (subject, body) from a draft txt file."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read().strip()
    lines = text.splitlines()
    subject = ""
    body = text
    if lines and lines[0].lower().startswith("subject:"):
        subject = lines[0][len("Subject:"):].strip()
        body = "\n".join(lines[1:]).strip()
    return subject, body


# --------------------------------------------------------------------------- #
# Gmail credentials + SMTP
# --------------------------------------------------------------------------- #

def _read_creds_file(path: str) -> dict:
    p = os.path.join(ROOT, path) if not os.path.isabs(path) else path
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def resolve_credentials(args, default_user: str = "",
                        default_auth: str = "password") -> dict:
    file_creds = _read_creds_file(args.creds_file)
    user = (args.from_email
            or os.environ.get("GMAIL_USER")
            or os.environ.get("SMTP_USER")
            or file_creds.get("user") or default_user or "").strip()
    auth = (args.auth or file_creds.get("auth") or default_auth).lower()
    if auth == "app_password":  # legacy alias for plain-login password
        auth = "password"
    if not user:
        sys.exit(
            "No sender address. Provide --from-email, GMAIL_USER/SMTP_USER env "
            "var, or a credentials file."
        )

    creds = {"user": user, "auth": auth}

    if auth == "password":
        password = (args.password
                    or os.environ.get("SMTP_PASSWORD")
                    or os.environ.get("GMAIL_APP_PASSWORD")
                    or file_creds.get("password")
                    or file_creds.get("app_password") or "")
        if not password:
            sys.exit(
                "Password auth needs an SMTP password. Pass --password, set "
                "SMTP_PASSWORD (or GMAIL_APP_PASSWORD), or add 'password' to "
                "the credentials file."
            )
        is_gmail = user.lower().endswith("gmail.com")
        creds["password"] = password.replace(" ", "") if is_gmail else password
        return creds

    if auth == "oauth2":
        oauth = {
            "client_id": args.client_id or os.environ.get("GMAIL_CLIENT_ID")
            or file_creds.get("client_id") or "",
            "client_secret": args.client_secret
            or os.environ.get("GMAIL_CLIENT_SECRET")
            or file_creds.get("client_secret") or "",
            "refresh_token": args.refresh_token
            or os.environ.get("GMAIL_REFRESH_TOKEN")
            or file_creds.get("refresh_token") or "",
        }
        if not all(oauth.values()):
            sys.exit("oauth2 auth needs client_id, client_secret and "
                     "refresh_token (flags, env vars, or credentials file).")
        creds["oauth"] = oauth
        return creds

    sys.exit(f"Unknown auth method '{auth}'. Use 'password' or 'oauth2'.")


def _access_token(oauth: dict) -> str:
    data = urlencode({
        "grant_type": "refresh_token",
        "client_id": oauth["client_id"],
        "client_secret": oauth["client_secret"],
        "refresh_token": oauth["refresh_token"],
    }).encode()
    req = Request("https://oauth2.googleapis.com/token", data=data)
    with urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    if "access_token" not in payload:
        raise RuntimeError(f"Token refresh failed: {payload}")
    return payload["access_token"]


def _xoauth2_string(user: str, token: str) -> str:
    return base64.b64encode(
        f"user={user}\x01auth=Bearer {token}\x01\x01".encode("utf-8")
    ).decode("ascii")


def smtp_connect(creds: dict, cfg: dict) -> smtplib.SMTP:
    smtp_cfg = cfg["mailing"]["smtp"]
    host = smtp_cfg.get("host", "smtp.hostinger.com")
    port = int(smtp_cfg.get("port", 587))

    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=60)
    else:
        server = smtplib.SMTP(host, port, timeout=60)
        server.ehlo()
        server.starttls()
        server.ehlo()

    if creds["auth"] == "oauth2":
        token = _access_token(creds["oauth"])
        server.auth("XOAUTH2",
                    lambda _challenge: _xoauth2_string(creds["user"], token))
    else:
        server.login(creds["user"], creds["password"])
    return server


def _imap_connect(creds: dict, cfg: dict) -> imaplib.IMAP4_SSL:
    imap_cfg = cfg["mailing"].get("imap", {})
    host = imap_cfg.get("host", "imap.hostinger.com")
    port = int(imap_cfg.get("port", 993))
    m = imaplib.IMAP4_SSL(host, port, timeout=60)
    m.login(creds["user"], creds["password"])
    return m


def _find_sent_folder(m: imaplib.IMAP4_SSL) -> str | None:
    typ, boxes = m.list()
    if typ != "OK":
        return None
    names: list[str] = []
    list_re = re.compile(
        r'^\((?P<flags>[^)]*)\)\s+"(?P<delim>[^"]+)"\s*(?P<name>.*)$'
    )
    for raw in boxes or []:
        match = list_re.match(raw.decode("utf-8", "replace"))
        if not match:
            continue
        name = match.group("name").strip()
        if name.startswith('"') and name.endswith('"') and len(name) >= 2:
            name = name[1:-1]
        names.append(name)
    for want in ("INBOX.Sent", "Sent", "INBOX/Sent",
                 "Sent Items", "INBOX.Sent Items", "INBOX/Sent Items"):
        for name in names:
            if name.lower() == want.lower():
                return name
    return None


def append_to_sent(creds: dict, cfg: dict, msg_bytes: bytes) -> bool:
    """Copy a sent message into the mailbox's Sent folder over IMAP, so it
    shows up in webmail even though SMTP alone doesn't store a copy."""
    if not cfg.get("mailing", {}).get("save_sent", True):
        return True  # disabled on purpose -> not an error
    if creds.get("auth") == "oauth2":
        log.info("Skipping Sent-folder copy (IMAP works with password auth)")
        return True
    try:
        m = _imap_connect(creds, cfg)
        try:
            folder = _find_sent_folder(m)
            if not folder:
                log.warning("No 'Sent' folder found on the server; "
                            "email was sent but not copied to Sent")
                return False
            typ, _resp = m.append(folder, "\\Seen", None, msg_bytes)
            if typ == "OK":
                log.info("Copied to Sent folder (%s)", folder)
                return True
            log.warning("Could not copy to Sent folder (%s): %s", folder, typ)
            return False
        finally:
            try:
                m.logout()
            except Exception:  # noqa: BLE001
                pass
    except Exception as exc:  # noqa: BLE001 - never fail the send because of this
        log.warning("Could not copy to Sent folder: %s", exc)
        return False


# --------------------------------------------------------------------------- #
# Sent log
# --------------------------------------------------------------------------- #

def load_sent(log_path: str) -> set[str]:
    p = os.path.join(ROOT, log_path) if not os.path.isabs(log_path) else log_path
    if not os.path.exists(p):
        return set()
    sent: set[str] = set()
    with open(p, encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if (row.get("status") or "").strip() != "sent":
                continue
            key = (row.get("mail_file") or "").strip()
            if key:
                sent.add(key)
    return sent


def append_sent(log_path: str, row: dict) -> None:
    p = os.path.join(ROOT, log_path) if not os.path.isabs(log_path) else log_path
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    new = not os.path.exists(p)
    with open(p, "a", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(row.keys()))
        if new:
            writer.writeheader()
        writer.writerow(row)


# --------------------------------------------------------------------------- #
# Sending
# --------------------------------------------------------------------------- #

def _signature_links(cfg: dict) -> list[tuple[str, str]]:
    """Return (visible_text, href) pairs from the company config so the HTML
    version of a mail gets clickable links for the phone, WhatsApp, website
    and email."""
    meta = cfg.get("company", {})
    phone = meta.get("phone", "")
    wa_digits = re.sub(r"\D", "", meta.get("whatsapp") or phone)
    website = (meta.get("website") or "").replace("https://", "").replace("http://", "").rstrip("/")
    email = meta.get("contact_email", "")
    links: list[tuple[str, str]] = []
    if phone:
        links.append((f"\U0001f4ac WhatsApp", f"https://wa.me/{wa_digits}"))
        links.append((f"\U0001f4de {phone}", f"tel:{wa_digits}"))
    if website:
        links.append((f"\U0001f310 {website}", meta.get("website", "")))
    if email:
        links.append((f"\u2709 {email}", f"mailto:{email}"))
    return links


def _load_logo(cfg: dict):
    """Load the company logo so it can be inlined in the HTML part. Returns a
    dict with payload/mime info, or None when no logo is configured/found."""
    meta = cfg.get("company", {})
    logo = (meta.get("logo") or "").strip()
    if not logo:
        return None
    path = logo if os.path.isabs(logo) else os.path.join(ROOT, logo)
    if not os.path.exists(path):
        log.info("logo %s not found; skipping", path)
        return None
    subtype = {"png": "png", "jpg": "jpeg", "jpeg": "jpeg",
               "gif": "gif", "webp": "webp"}.get(
                   os.path.splitext(path)[1].lower().lstrip("."), "")
    if not subtype:
        log.info("logo type not supported; skipping %s", path)
        return None
    with open(path, "rb") as fh:
        payload = fh.read()
    return {"cid": "ktrix_logo", "name": os.path.basename(path),
            "maintype": "image", "subtype": subtype, "payload": payload}


def body_to_html(body: str, cfg: dict, logo_cid: str | None = None) -> str:
    escaped = html.escape(body).replace("\n", "<br>")
    for label, href in _signature_links(cfg):
        if label in escaped:
            escaped = escaped.replace(
                label,
                f'<a href="{html.escape(href)}" '
                f'style="color:#1a73e8;text-decoration:none">{label}</a>',
            )
    if logo_cid:
        img = (f'<img src="cid:{logo_cid}" alt="Ktrix Solutions" '
               f'style="max-height:64px;margin:0 0 6px 0" />')
        escaped = escaped.replace("Best regards,", f"{img}<br>Best regards,", 1)
    return (
        '<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;'
        f'line-height:1.5;color:#111111">{escaped}</div>'
    )


def build_message(row: dict, subject: str, body: str, sender: str,
                  sender_name: str, cfg: dict):
    outer = MIMEMultipart()
    outer["Subject"] = subject
    outer["From"] = f"{sender_name} <{sender}>"
    outer["To"] = ", ".join(row["_recipients"])
    outer["Reply-To"] = sender

    logo = _load_logo(cfg)
    body_html = body_to_html(body, cfg, logo["cid"] if logo else None)

    alt = MIMEMultipart("alternative")
    alt.attach(MIMEText(body, "plain", _charset="utf-8"))
    alt.attach(MIMEText(body_html, "html", _charset="utf-8"))
    outer.attach(alt)

    if logo:
        img = MIMEImage(logo["payload"], _subtype=logo["subtype"])
        img.add_header("Content-ID", f"<{logo['cid']}>")
        img.add_header("Content-Disposition", "inline",
                       filename=logo["name"])
        outer.attach(img)
    return outer


def send_one(server, msg) -> None:
    server.send_message(msg)


def _ensure_connected(server, creds: dict, cfg: dict):
    """Verify the SMTP session is still alive; reconnect if the server dropped
    it (common with Hostinger when a delay sits between sends)."""
    try:
        server.noop()
        return server
    except Exception:  # noqa: BLE001 - session died, reconnect
        return smtp_connect(creds, cfg)


def delay_sleep(delay: float, jitter: float) -> None:
    wait = delay + random.uniform(0, jitter)
    log.info("Waiting %.1fs before next send...", wait)
    time.sleep(wait)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Send drafted outreach emails via SMTP")
    p.add_argument("--input", default=DEFAULT_INPUT,
                   help=f"Lead list CSV or XLSX (default: {DEFAULT_INPUT})")
    p.add_argument("--creds-file", default=DEFAULT_CREDS,
                   help=f"Credentials file (default: {DEFAULT_CREDS})")
    p.add_argument("--from-email", default=None,
                   help="SMTP username / From address (default: mailing.sender_email)")
    p.add_argument("--auth", choices=["password", "oauth2"], default=None,
                   help="SMTP auth method (default from config, e.g. password)")
    p.add_argument("--password", "--app-password", dest="password", default=None,
                   help="SMTP login password (Hostinger mailbox password or "
                        "Gmail App Password)")
    p.add_argument("--client-id", default=None, help="OAuth2 client id")
    p.add_argument("--client-secret", default=None, help="OAuth2 client secret")
    p.add_argument("--refresh-token", default=None, help="OAuth2 refresh token")
    p.add_argument("--delay", type=float, default=None,
                   help="Base seconds between sends (config default).")
    p.add_argument("--jitter", type=float, default=None,
                   help="Random extra seconds added to each delay.")
    p.add_argument("--limit", type=int, default=None,
                   help="Max emails to send (counted after already-sent rows "
                        "are skipped).")
    p.add_argument("--start", type=int, default=1,
                   help="Skip the first N-1 unsent leads in ordinal order.")
    p.add_argument("--to", choices=["first", "all"], default="first",
                   help="Send to the first scraped email only, or all of them "
                        "in one To field (default: first).")
    p.add_argument("--contact-mode", choices=["decision-maker", "any"],
                   default="decision-maker",
                   help="'decision-maker' sends only to CEO/CTO/CFO/COO-style "
                        "emails scraped from the site (default). 'any' falls "
                        "back to generic emails (hello@/support@) when no "
                        "decision-maker address is published.")
    p.add_argument("--contact-status", choices=["found", "partial", "all"],
                   default="all",
                   help="Only send to leads with this contact status "
                        "(default: all, rows without an email are skipped).")
    p.add_argument("--dry-run", action="store_true",
                   help="Show what would be sent without connecting to SMTP.")
    p.add_argument("--resend", action="store_true",
                   help="Ignore sent_log.csv and send again.")
    p.add_argument("--no-save-sent", action="store_false", dest="save_sent",
                   default=True,
                   help="Don't copy sent emails to the Sent folder over IMAP "
                        "(they still reach recipients).")
    p.add_argument("--sent-log", default=DEFAULT_LOG,
                   help=f"Sent-log CSV path (default: {DEFAULT_LOG}).")
    return p


def _company_name(row: dict):
    return row.get("name") or row.get("Company") or "?"


def _status_bucket(raw: str) -> str:
    s = (raw or "").strip().lower()
    if "partial" in s:
        return "partial"
    if "not found" in s or s in ("not_found", ""):
        return "not_found"
    if s == "found" or s.startswith("found"):
        return "found"
    return "not_found"


def prepare_rows(leads: list[dict], args) -> list[dict]:
    email_col = _pick(leads[0], EMAIL_COLUMNS) if leads else EMAIL_COLUMNS[0]
    mailfile_col = _pick(leads[0], MAILFILE_COLUMNS) if leads else MAILFILE_COLUMNS[0]
    status_col = "contact_status" if "contact_status" in (leads[0] or {}) else "Contact Status"
    generic_col = _pick(leads[0], [
        "found_emails", "Contact Email (scraped)", "Contact Email (scraped & verified)",
    ]) if leads else "found_emails"

    out: list[dict] = []
    for row in leads:
        status = _status_bucket(str(row.get(status_col, "") or ""))
        if args.contact_status == "found" and status != "found":
            continue
        if args.contact_status == "partial" and status != "partial":
            continue
        recipients = parse_recipients(row.get(email_col))
        if not recipients and args.contact_mode == "any":
            recipients = parse_recipients(row.get(generic_col))
        if not recipients:
            log.warning("skip %s: no recipient in '%s'", _company_name(row),
                        email_col)
            continue
        row["_recipients"] = recipients[:1] if args.to == "first" else recipients
        row["_mail_file"] = _mail_file(row, mailfile_col)
        row["_status_col"] = status_col
        out.append(row)
    return out


def _mail_file(row: dict, mailfile_col: str) -> str:
    mf = (row.get(mailfile_col) or "").strip()
    if mf:
        return mf
    name = row.get("name") or row.get("Company") or ""
    return os.path.join("output", "mails", f"__{_slugify(name)}.txt")


def main() -> int:
    args = build_parser().parse_args()
    cfg = load_config()
    company = cfg["company"]

    leads = load_leads(args.input)
    if not leads:
        sys.exit(f"No data in {args.input}")
    log.info("Loaded %d leads from %s", len(leads), args.input)

    rows = prepare_rows(leads, args)
    if not rows:
        sys.exit("No leads to send (check recipients / --contact-status).")

    sent_log_path = args.sent_log
    sent = set() if args.resend else load_sent(sent_log_path)

    # to_send = rows with an email that haven't been sent yet, then apply
    # --start/--limit over that filtered list so "--limit 2" means "send the
    # next 2 unsent emails", not "take 2 raw rows and hope they're unsent".
    to_send = [r for r in rows if r["_mail_file"] not in sent]
    skipped = len(rows) - len(to_send)
    if skipped:
        log.info("%d already sent (see sent log), skipping.", skipped)
    start = max(0, (args.start or 1) - 1)
    to_send = to_send[start:]
    if args.limit:
        to_send = to_send[:args.limit]

    log.info("Plan: %d email(s) to send%s",
             len(to_send), " (dry run)" if args.dry_run else "")

    delay = args.delay if args.delay is not None \
        else float(cfg["mailing"].get("delay_seconds", 25))
    jitter = args.jitter if args.jitter is not None \
        else float(cfg["mailing"].get("jitter_seconds", 0))
    sender = (args.from_email
              or os.environ.get("GMAIL_USER")
              or os.environ.get("SMTP_USER")
              or cfg["mailing"].get("sender_email")
              or company.get("contact_email") or "").strip()
    sender_name = cfg["mailing"].get("sender_name") or company.get("sender_name",
                                                                   "")

    # -------- dry run ----------
    if args.dry_run:
        for i, row in enumerate(to_send, 1):
            subject, body = parse_mail_file(
                os.path.join(ROOT, row["_mail_file"]))
            print(f"\n[{i}] {_company_name(row)} -> {row['_recipients']}")
            print(f"    file  : {row['_mail_file']}")
            print(f"    subject: {subject}")
            print("    body  :", " | ".join(body.splitlines()[1:3]) or
                  body[:120].replace("\n", " "))
        return 0

    # -------- confirmation ----------
    print(f"\nAbout to send {len(to_send)} email(s) from {sender!r} "
          f"with ~{int(delay)}s (+{int(jitter)}s jitter) delay.")
    try:
        answer = input("Continue? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        answer = "n"
    if answer not in ("y", "yes"):
        print("Aborted.")
        return 0

    creds = resolve_credentials(
        args,
        default_user=sender,
        default_auth=cfg["mailing"]["smtp"].get("auth", "password"),
    )
    server = smtp_connect(creds, cfg)
    log.info("Connected to %s:%s as %s",
             cfg["mailing"]["smtp"]["host"], cfg["mailing"]["smtp"]["port"],
             creds["user"])

    sent_count = 0
    failed_count = 0

    def _record(row, mf, status, recipients, error=""):
        append_sent(sent_log_path, {
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            "company": _company_name(row), "mail_file": mf,
            "recipients": recipients, "status": status, "error": error,
        })

    for i, row in enumerate(to_send, 1):
        name = _company_name(row)
        mf = row["_mail_file"]
        if mf in sent and not args.resend:
            log.info("[%d/%d] skip %s (already sent)", i, len(to_send), name)
            continue
        subject, body = parse_mail_file(os.path.join(ROOT, mf))
        msg = build_message(row, subject, body, sender, sender_name, cfg)
        recipients = ", ".join(row["_recipients"])
        # capture the raw bytes before any retries so the Sent copy matches
        raw = msg.as_bytes()
        try:
            server = _ensure_connected(server, creds, cfg)
            send_one(server, msg)
            if args.save_sent:
                append_to_sent(creds, cfg, raw)
            _record(row, mf, "sent", recipients)
            sent_count += 1
            log.info("[%d/%d] sent -> %s", i, len(to_send), recipients)
        except Exception as exc:  # noqa: BLE001 - transient error / dropped connection
            log.warning("[%d/%d] first attempt failed (%s); reconnecting and retrying once...",
                        i, len(to_send), exc)
            try:
                time.sleep(3)
                server = smtp_connect(creds, cfg)
                send_one(server, msg)
                if args.save_sent:
                    append_to_sent(creds, cfg, raw)
                _record(row, mf, "sent", recipients)
                sent_count += 1
                log.info("[%d/%d] sent (retry) -> %s", i, len(to_send), recipients)
            except Exception as exc2:  # noqa: BLE001
                log.error("[%d/%d] FAILED %s -> %s: %s", i, len(to_send), name,
                          recipients, exc2)
                _record(row, mf, "failed", recipients, str(exc2))
                failed_count += 1
        if i < len(to_send):
            delay_sleep(delay, jitter)

    try:  # keep the loop clean if the session already died
        server.quit()
    except Exception:  # noqa: BLE001
        pass
    print(f"\nDone. {sent_count} sent, {failed_count} failed, "
          f"{skipped} skipped (previously sent). Log: {sent_log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())