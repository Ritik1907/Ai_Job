---
name: shine-search
version: 1.0.0
description: >
  Search live job listings on shine.com (Shine, India — Hindustan Times group)
  and fetch full posting details. Covers all of India across industries: IT,
  BFSI, engineering, sales, operations, fresher to leadership. Invoke when the
  user wants jobs from Shine, Indian job portals, or general India-market
  searches alongside other boards. Trigger phrases: shine jobs, shine.com,
  "jobs in Bangalore/Mumbai/Delhi", sarkari-style board search, Indian job
  search, "naukri jaisa portal" fallback. Location is supplied via --location.
context: fork
enabled: true  # set to false to keep this portal installed but have /scrape skip it
allowed-tools: Bash(bun run .agents/skills/shine-search/cli/src/cli.ts *)
---

# Shine Search Skill

Search live job listings from [shine.com](https://www.shine.com), a major
Indian job board (Hindustan Times group), by keyword and city. No
authentication, no API key, **zero runtime dependencies** — runs with plain
`bun`. Data comes from the site's public server-rendered pages; each page
embeds its data as JSON in a `__NEXT_DATA__` script tag which the CLI parses.

## ⚠️ Personal use only

This reads shine.com's public pages with an honest tool User-Agent. Keep
volume low — a handful of searches per session, no bulk collection, no
commercial use.

## When to use this skill

- Search job openings across India by keyword + city (20 results/page)
- Filter results client-side by posting age (`--jobage`)
- Get the full description of a specific listing found in search

## Commands

### Search job listings

```bash
bun run .agents/skills/shine-search/cli/src/cli.ts search [-q "<keywords>"] [-l "<city>"] [flags]
```

Key flags:
- `--query <text>` / `-q <text>` — keywords (title/skill). Multi-word queries
  are slugified into the URL; single concepts (`genai`, `generative ai`,
  `python`) match better than long strings.
- `--location <text>` / `-l <text>` — city filter, e.g. `"Bengaluru"`,
  `"Mumbai"`, `"Bangalore"`.
- `--jobage <days>` — client-side filter on the posted date. Default: all.
- `--page <n>` — 1-indexed page (20 results/page).
- `--limit <n>` / `-n <n>` — cap emitted results (client-side).
- `--format json|table|plain` — default `json`.

### Fetch full job detail

```bash
bun run .agents/skills/shine-search/cli/src/cli.ts detail <url|slug> [--format plain]
```

Pass the URL printed by `search` — shine.com resolves detail pages by slug,
not by bare numeric id.

## Usage examples

```bash
# GenAI roles in Bengaluru, last 14 days
bun run .agents/skills/shine-search/cli/src/cli.ts search -q "generative ai" -l "Bengaluru" --jobage 14 --format table

# Python developer roles in Mumbai
bun run .agents/skills/shine-search/cli/src/cli.ts search -q "python developer" -l "Mumbai" --limit 15

# Full details for one posting
bun run .agents/skills/shine-search/cli/src/cli.ts detail "https://www.shine.com/jobs/python-software-engineer-cloud-and-generative-ai/algorithm-health-limited/19426568" --format plain
```

## Output formats

| Format | Best for |
|--------|----------|
| `json` | Default — programmatic use, dedup pipelines |
| `table` | Quick human-readable scanning |
| `plain` | Reading a single job's full detail (`detail`) |

All errors are written to **stderr** as `{ "error": "...", "code": "..." }` and the process exits code `1`.

## Notes

- Search matches loosely on multi-word queries (the slug is treated as a
  fuzzy token set); prefer short, concept-level queries.
- Each result carries id, title, company, locations, posted date, experience,
  salary text, industry, skills, and the detail URL. The search response also
  embeds a 1–3k-char description snippet; `detail` returns the full text.
- robots.txt disallows `/api/*` paths — this skill deliberately scrapes only
  the public HTML pages and never calls those API endpoints.
