---
name: foundit-search
version: 1.0.0
description: >
  Search live job listings on foundit.in (Foundit, India — formerly Monster
  India) and fetch posting details. India-wide coverage across IT, BFSI,
  engineering, sales, and operations; strong for mid-career and enterprise
  roles. Invoke when the user wants jobs from Foundit/Monster India or broad
  India-market searches alongside other boards. Trigger phrases: foundit
  jobs, foundit.in, monster india jobs, "jobs in Pune/Chennai/Delhi", Indian
  job portal search.
context: fork
enabled: true  # set to false to keep this portal installed but have /scrape skip it
allowed-tools: Bash(bun run .agents/skills/foundit-search/cli/src/cli.ts *)
---

# Foundit Search Skill

Search live job listings from [foundit.in](https://www.foundit.in) (formerly
Monster India), a major Indian job board, via its public JSON search
middleware. No authentication, no API key, **zero runtime dependencies** —
runs with plain `bun`.

## ⚠️ Personal use only — rate-limit aware

Foundit throttles aggressively: a handful of requests in quick succession can
earn a several-minute site-wide 403. The CLI bootstraps a session cookie once,
backs off exponentially, and reports "wait several minutes" instead of
hammering. Keep volume low — a few searches per session, personal use only.

## When to use this skill

- Search job openings across India by keyword (20 results/page)
- Filter client-side by city (`--location`, aliases handled:
  Bangalore/Bengaluru, Mumbai/Bombay, Chennai/Madras, Kolkata/Calcutta) and
  posting age (`--jobage`)
- Fetch the full description of one posting (`detail <id|url>`)

## Commands

### Search job listings

```bash
bun run .agents/skills/foundit-search/cli/src/cli.ts search [-q "<keywords>"] [-l "<city>"] [flags]
```

Key flags:
- `--query <text>` / `-q <text>` — keywords (title/skill).
- `--location <text>` / `-l <text>` — client-side city filter on the returned
  locations (the API itself ranks India-wide).
- `--jobage <days>` — client-side filter on `createdAt`. Default: all.
- `--page <n>` — 1-indexed page (20 results/page).
- `--limit <n>` / `-n <n>` — cap emitted results (client-side).
- `--format json|table|plain` — default `json`.

### Fetch full job detail

```bash
bun run .agents/skills/foundit-search/cli/src/cli.ts detail <id|url> [--format plain]
```

Accepts the numeric id printed by `search` or any foundit.in job URL.

## Usage examples

```bash
# LLM engineer roles, last 14 days
bun run .agents/skills/foundit-search/cli/src/cli.ts search -q "llm engineer" --jobage 14 --limit 10

# GenAI roles in Bengaluru
bun run .agents/skills/foundit-search/cli/src/cli.ts search -q "genai" -l "Bengaluru" --format table

# Full details for one posting
bun run .agents/skills/foundit-search/cli/src/cli.ts detail 63642774 --format plain
```

## Output formats

| Format | Best for |
|--------|----------|
| `json` | Default — programmatic use, dedup pipelines |
| `table` | Quick human-readable scanning |
| `plain` | Reading a single job's full detail (`detail`) |

All errors are written to **stderr** as `{ "error": "...", "code": "..." }` and the process exits code `1`.

## Notes

- The middleware rejects cookie-less requests with a misleading
  `400 content negotiation failed`; the CLI handles the bootstrap silently.
- Search results carry experience range, salary range, skills, employment
  type, and both a JD URL and an external redirect URL (some postings point at
  the employer's own careers site — that is the apply destination).
- robots.txt allows `/middleware/jobsearch` for generic user agents (only AI
  crawler UAs are disallowed); this CLI uses an honest tool UA.
