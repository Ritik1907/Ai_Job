# shine-search CLI

Search and fetch job details from [shine.com](https://www.shine.com), India
(Hindustan Times group). Reads the portal's public, server-rendered pages —
no authentication, no API key, **zero runtime dependencies** (runs with plain
`bun`; `bun install` only pulls TypeScript dev types).

## Commands

```bash
bun run src/cli.ts search [-q "<keywords>"] [-l "<city>"] [flags]
bun run src/cli.ts detail <url|slug> [--format json|plain]
```

- `search` scrapes the SEO search page (`/job-search/<query>-jobs/in-<city>`)
  and parses the embedded `__NEXT_DATA__` JSON.
- `detail` takes the job URL printed by `search` (a bare numeric id cannot be
  resolved by shine.com) and parses the full posting.

Flags follow the repo's portal-skill contract: `--query/-q`, `--location/-l`,
`--jobage <days>` (client-side date filter on `jPDate`), `--page`,
`--limit/-n`, `--format json|table|plain`.

## Personal use

Keep volume low. Shine is a public board; this CLI exists for one person's job
search, not bulk collection. Requests use an honest User-Agent and back off on
429/5xx.

## Quirks found during registration

- Multi-word queries are slugified into a single URL segment; shine matches
  them loosely (OR-ish across words). Single-concept queries like `genai`,
  `generative ai`, or `python` return more relevant results than long strings.
- Search results embed a short description (`jJD`, ~1-3k chars); the detail
  page carries the full description under the same field.
- The search page's result count reflects loose matching; rely on the fit
  evaluation downstream rather than the count.

## Tests

```bash
bun test          # unit tests + one live smoke test (skips gracefully offline)
bun run typecheck
```
