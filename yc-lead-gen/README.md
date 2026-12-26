# Ktrix Lead Generation

A generic B2B lead-collection toolkit for **Ktrix Solutions Pvt Ltd** (software /
AI / automation / managed India-based dev teams). It ingests any list of target
companies, scrapes each one's **own website** for **real, published**
decision-maker emails (CEO / CTO / CFO / COO / founders / VP-engineering, *not*
guesses), qualifies each lead by whether the target **itself states a need** for
your services, and drafts — on top of that evidence — a personalized outreach
email for review. A separate sender (`src/sender.py`) delivers the approved
drafts over SMTP with a configurable delay.

## What it does

1. **Ingest** a generic list of companies — a JSON endpoint, a local JSON/CSV
   file, or the cached list — with optional status / keyword filters. There is
   no dependence on any specific accelerator or directory.
2. **Analyze** each company's one-liner / description / industries to infer
   likely technical pain points (AI scaling, API/backend velocity, automation,
   hiring cost, etc.) with a confidence score.
3. **Draft** a personalized, honest outreach email per company (subject + body)
   that frames pains as hypotheses and pitches Ktrix services + the India-team
   cost/hiring value prop.
4. **Find decision-makers**: crawl each company's own website (home, about,
   team, leadership, founders, contact) and extract REAL, published C-suite /
   founder emails — each attributed to a name and title from the same page
   (e.g. "Jane Doe — Chief Executive Officer — jane@corp.com"). Nothing is
   invented or pattern-guessed.
5. **Verify** every email domain with an MX lookup (`dig`) so sendable
   addresses point at domains that actually receive mail.
6. **Qualify** every lead with a need score: hiring software/AI/automation
   engineers, or explicitly talking about building, scaling, automating or
   shipping — evidence sentences and source URLs are recorded. Leads are marked
   `qualified` / `review` / `reject`.
7. **Export** `output/leads.csv`, `output/report.md`, per-company mail drafts in
   `output/mails/`, and a formatted **`output/leads.xlsx`** workbook.

## Requirements

- Python 3.9+ (no third-party packages — uses only the standard library, plus
  `openpyxl` for the optional Excel export and `dig` for MX verification, both
  typically preinstalled on macOS/Linux).

## Usage

```bash
# Ingest from a local file / cache, draft mails, produce leads.csv + report
python3 -m src.run --companies-file data/companies_all.json --max 40

# Or point config.json -> source.list_url at any JSON endpoint and cache it:
python3 -m src.run --refresh --max 40

# Optional filters: status + keyword match on the company profile
python3 -m src.run --status Active --include "ai,saas" --max 40
```

A company list is any JSON array (or CSV) of objects with a `name` and
`website` (plus optional `one_liner`, `long_description`, `industries`, `tags`,
`status`, `team_size`). A CSV just needs a `name` column and a `website`
column.

After drafting, run the agents to scrape decision-maker emails, verify them, and
score lead quality:

```bash
# Crawl each target's site for REAL published C-suite/founder emails, MX-verify,
# score need, and personalize the drafts
python3 -m src.run_agents

# (Optional) single stages:
python3 -m src.run_agents --emails   # decision-maker email scraping + MX check
python3 -m src.run_agents --need     # need-scoring / qualification only
python3 -m src.run_agents --content  # mail personalization only

# Build the Excel workbook
python3 -m src.export_xlsx
```

### Web dashboard (optional)

A tiny stdlib-only dashboard shows the scraped leads and the send log — which
mail went to which email address, with sent/failed status — in a single page.
Data is re-read from the CSVs on every request and the page auto-refreshes, so
it reflects new runs and sends as they happen:

```bash
python3 -m src.web            # http://127.0.0.1:8000
python3 -m src.web --port 8080 --open   # custom port, open the browser
```

At `/` you get summary cards (leads, C-suite emails found, qualified/review/
reject, sent/failed) plus two tables:

- **Leads** — decision-makers (name | title | email), scraped/verified email,
  contact status, MX verification, need score, lead quality, hiring signal,
  and per-lead **send status** (sent → to whom / not sent).
- **Sent log** — every recorded send: time, company, recipient email, mail
  draft, and status (`sent` / `failed` + error).

Each draft is viewable at `/mail/<file>`. Bind with `--host 0.0.0.0` only if
you want it reachable on your network; it's meant as a local review tool.

## Email finder (optional, automatic fallback)

`run_agents` crawls each lead's own site first. To reach more C-suite emails it
can also consult an email finder, used in this order:

1. **Hunter.io (if you set an API key)** — env `HUNTER_API_KEY` or
   `email_finder.api_key` in `config.json`. Domain search returns real personal
   emails with the person's published position; only entries matching
   `targeting.decision_roles` are accepted.
2. **Agent-Reach / Jina Reader (free fallback, no key)** — reads the lead's own
   team/contact pages via the [Agent-Reach](https://github.com/Panniantong/agent-reach)
   zero-config Jina channel and attributes roles the same way as on-site
   scraping.

Both return only emails that actually exist in a public source (never
generated). MX deliverability still gates every address. Control it with
`email_finder.enabled` / `--email-finder` / `--no-email-finder` and budget it
with `email_finder.max_searches` (0 = unlimited). `--require-dm-email` drops
leads that end up with no decision-maker email.

```bash
export HUNTER_API_KEY=...          # optional; prefer this over config.json
python3 -m src.run_agents --require-dm-email   # keep only leads with a C-suite email
```

Outputs:

- `output/leads.csv` — machine-readable lead list (decision-makers, verified
  emails, need score, quality, mails). Sorted with qualified, contact-ready
  leads first.
- `output/report.md` — human-readable summary of every lead.
- `output/mails/<NNN>_<company>.txt` — one ready-to-paste email per lead,
  personalized with on-site research and addressed to a named decision-maker
  when one was found.
- `output/leads.xlsx` — formatted Excel workbook (see below).

## Emails are real, not generated

The `email_verifier` agent only returns addresses that were **scraped from the
target's own website** (mailto: links and visible text), filtered to the
company's own non-disposable domain. Each one is attributed to a role + person
from the surrounding page text and carries its **source URL**. It then checks
each domain's MX records to confirm the domain receives mail.

- `status = Found` → a decision-maker email was published on the site.
- `status = Partial` → only generic emails (hello@/support@) or a phone.
- `status = Not found` → nothing usable; a human should check LinkedIn / the
  site's contact form.

**Nothing is invented.** If a site doesn't publish an email next to a
CEO/CTO/CFO/COO/founder-style title, no pattern-guessed `firstname@domain.com`
is created — the lead is left for manual enrichment.

## Lead quality = stated need

`need_scanner` qualifies a lead using what the target itself says on its own
site:

- **Hiring** software / AI / automation / platform engineers (careers, jobs,
  hiring pages) — a direct need for dev capacity.
- **Stated** building, scaling, shipping, automating or engineering — overlap
  with the services you sell.

Scoring (max 1.0): `0.40` base once any signal is found, `+0.10` per distinct
signal (up to 4), `+0.20` if hiring. Thresholds in `config.json` →
`targeting.min_need_score` (default `0.5`):

- `qualified` — clear, self-stated need. Send these.
- `review` — weak signal; human check.
- `reject` — no need expressed anywhere on the site.

## Sending email (Hostinger SMTP)

`src/sender.py` reads the lead list (CSV or the Excel workbook) and delivers each
company's drafted mail over the configured SMTP server with a random delay
between sends. The default endpoint is Hostinger's `smtp.hostinger.com` for the
`partnerships@ktrixsolutions.in` mailbox (config.json → `mailing.smtp`).

By default the sender targets **decision-maker emails only** (`--contact-mode
decision-maker`); pass `--contact-mode any` to fall back to generic scraped
emails for leads without a published executive address.

### 1. Credentials

The mailbox auth is a normal SMTP login: **sender = the mailbox address
(`partnerships@ktrixsolutions.in`)**, password = **that mailbox's own password**
from hPanel → Email Accounts → Manage.

Copy `smtp_credentials.example.json` to `output/smtp_credentials.json` and fill
it in:

```json
{
  "user": "partnerships@ktrixsolutions.in",
  "auth": "password",
  "password": "your-mailbox-password"
}
```

`output/` is gitignored, so credentials never get committed. Environment vars
(`SMTP_USER`, `SMTP_PASSWORD`) also work and override the file. The From header
always matches this mailbox, so recipients see `partnerships@ktrixsolutions.in`.

### 2. Dry run (nothing is sent)

```bash
python3 -m src.sender --dry-run                      # preview all sendable mail
python3 -m src.sender --dry-run --contact-status found
python3 -m src.sender --dry-run --input output/leads.xlsx
```

### 3. Send

```bash
python3 -m src.sender                                # ~25s + 0-15s jitter per mail
python3 -m src.sender --delay 45 --jitter 10         # custom pacing
python3 -m src.sender --limit 5                      # just the first 5
python3 -m src.sender --to all                       # all scraped emails in one To
```

You will be asked for confirmation before the first send. Every send is recorded
in `output/sent_log.csv` keyed by mail file, so re-running will **not** resend
the same draft. Use `--resend` to force a re-send.

Key flags:

| Flag | Meaning |
|------|---------|
| `--input` | CSV or XLSX source (default `output/leads.csv`) |
| `--delay / --jitter` | Base and random extra seconds between sends |
| `--limit N` | Cap the number of sends |
| `--to first\|all` | First scraped email only, or all in one To field (default `first`) |
| `--contact-mode decision-maker\|any` | Decision-maker emails only (default), or fall back to generic emails |
| `--contact-status found\|partial\|all` | Filter leads before sending |
| `--dry-run` | Preview only, no connection |
| `--resend` | Ignore `sent_log.csv` |
| `--password` | SMTP login password (mailbox password, or a Gmail App Password) |
| `--auth password\|oauth2` | SMTP auth method (default `password`) |

**Gmail alternative:** point `mailing.smtp` at `smtp.gmail.com:587` and use a
Gmail App Password (enable 2-Step Verification →
https://myaccount.google.com/apppasswords) as the `--password`. For
`--auth oauth2`, pass `--client-id`, `--client-secret`, `--refresh-token` (or
the matching `GMAIL_*` env vars / a credentials file with `oauth` fields);
`src/sender.py` mints the access token itself using only the standard library.

> Cold outreach to a targeted, small list is the goal. Keep volume low, honour
> opt-outs, and never send to support/press inboxes unless you opt into
> `--contact-mode any` and know what you're doing.

Emails are sent as **multipart (plain text + HTML)**. The HTML part makes the
signature interactive: the 🌐 website, ✉ email, 📞 phone and
💬 WhatsApp lines are clickable (wa.me / tel: / mailto: links). To embed the
company logo above the signature, drop a PNG/JPG/GIF/WebP into the repo and set
`company.logo` in `config.json` to its path (e.g. `src/logo.png`); it is then
inlined via a CID attachment.

## Configuration

Everything about your company, the source, targeting and mailing lives in
**`config.json`**:

| Key | What to set |
|-----|-------------|
| `company.name` | Your company name |
| `company.contact_email` | Email in the mail signature (e.g. `director@ktrixsolutions.com`) |
| `company.phone` | Phone in the mail signature |
| `company.address` | Office address in the mail signature |
| `company.logo` | Path to a logo PNG/JPG/GIF/WebP to embed in the signature (empty = none) |
| `company.sender_name` | Signature name |
| `company.services` | Services you offer (shown in every mail) |
| `company.value_props` | Value propositions (India cost/hiring pitch) |
| `company.website` | Website shown in signature |
| `source.list_url` | Generic JSON endpoint returning a list of companies (empty = use a file/cache) |
| `source.cache_file` | Local cache location (default `data/companies_all.json`) |
| `targeting.max_companies` | Max leads per run |
| `targeting.statuses` | Only keep companies whose `status` is in this list (empty = all) |
| `targeting.include` | Keyword filters on the company profile (empty = all) |
| `targeting.min_need_score` | Qualification threshold for the on-site need signal (default `0.5`) |
| `targeting.decision_roles` | Titles treated as decision-makers (CEO, CTO, CFO, COO, founders, …) |
| `targeting.need_signals` | Phrases scanned on each site to detect stated need |
| `targeting.need_pages` | Pages crawled for need signals (home, about, careers, …) |
| `mailing.smtp.host/port` | SMTP endpoint (default `smtp.hostinger.com:587`) |
| `mailing.smtp.auth` | `password` or `oauth2` (default `password`) |
| `mailing.smtp.credentials_file` | Path to credentials JSON (default `output/smtp_credentials.json`) |
| `mailing.delay_seconds` | Base delay between sends |
| `mailing.jitter_seconds` | Random extra delay per send |
| `mailing.sender_email` | Address emails are sent *from* (must be the account that authenticates with the server, e.g. `partnerships@ktrixsolutions.in`) |

> The address that shows in the recipient's From header is `mailing.sender_email`
> (default `partnerships@ktrixsolutions.in`). It must be the same mailbox that
> authenticates with the SMTP server, so use its own password (or, for Gmail, a
> verified alias with an App Password).

> The `company.website`, `company.contact_email`, `company.phone` and
> `company.address` are shown in each mail's signature — keep them accurate.
> The From address is `mailing.sender_email`, independent of the signature email.

## Important caveats

- **Emails are scraped, never generated.** A lead only gets an email if the
  company publishes one on its own site, ideally next to a decision-maker's
  name and title. The MX check confirms the domain receives mail; it does not
  prove an individual mailbox is active — a quick human reply-check is still
  worth it before each send.
- **Need scoring is evidence-based, not guaranteed.** A company marked
  `qualified` stated a need on its site; `review`/`reject` means we found none.
  Treat borderline leads as `review` rather than forcing them through.
- **Pain points are inferences**, not facts. Mails are worded as hypotheses
  ("building in this space, teams often...") so they stay honest. Review and
  personalize each draft for best response rates.
- **Do not spam.** Cold outreach to a targeted, small, relevant list is the goal;
  keep volume reasonable and honour opt-outs.

## Project layout

```
lead-gen/
├── config.json         # company + source + targeting + mailing config (edit me)
├── smtp_credentials.example.json  # copy to output/smtp_credentials.json
├── src/
│   ├── run.py          # CLI orchestrator (ingest + filter + draft)
│   ├── companies.py    # generic company-source loader (JSON/CSV/URL) + filters
│   ├── pain_points.py  # infer pain points from company profile
│   ├── mail_gen.py     # draft outreach email
│   ├── export_xlsx.py  # build the leads.xlsx workbook
│   ├── sender.py       # send drafts over SMTP with delay
│   ├── web.py          # stdlib dashboard: scraped leads + send log
│   └── agents/         # automation agents
│       ├── email_verifier.py  # scrape REAL C-suite/founder emails + MX verify
│       ├── need_scanner.py    # score stated need -> qualify/review/reject
│       ├── personalizer.py    # enrich mail drafts with on-site research
│       └── _fetch.py          # shared robust HTTP fetching (stdlib only)
├── data/               # cached company lists (gitignored, re-fetchable)
└── output/             # leads.csv, leads.xlsx, report.md, mails/, sent_log.csv, credentials (gitignored)
```