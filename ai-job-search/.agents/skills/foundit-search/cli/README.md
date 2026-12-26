# foundit-search CLI

Search and fetch job details from [foundit.in](https://www.foundit.in), India
(formerly Monster India). Queries the portal's public JSON search middleware —
no authentication, no API key, **zero runtime dependencies** (runs with plain
`bun`; `bun install` only pulls TypeScript dev types).

## Commands

```bash
bun run src/cli.ts search [-q "<keywords>"] [-l "<city>"] [flags]
bun run src/cli.ts detail <id|url> [--format json|plain]
```

- `search` calls `GET /middleware/jobsearch?query=...&limit=20&startRow=...`
  with an `Accept: application/json` header. The first call of a run (and any
  retry after a rejection) automatically bootstraps a session cookie from the
  homepage — the middleware rejects requests without one.
- `detail <id|url>` fetches the posting's JD page and extracts the embedded
  JSON-LD JobPosting block (falls back to the meta description).

Flags follow the repo's portal-skill contract: `--query/-q`, `--location/-l`
(client-side filter, with city-alias handling: Bangalore/Bengaluru,
Mumbai/Bombay, Chennai/Madras, Kolkata/Calcutta), `--jobage <days>`
(client-side on `createdAt`), `--page`, `--limit/-n`,
`--format json|table|plain`.

## ⚠️ Personal use only — rate-limit aware

Foundit throttles hard. During registration, ~6 requests in quick succession
earned a several-minute 403 block on the whole site. The CLI:

- bootstraps cookies once per run and caches them for 15 minutes,
- backs off exponentially on 429/5xx/403,
- surfaces a clear "wait several minutes" error instead of hammering.

Keep it to a handful of searches per session.

## Tests

```bash
bun test          # unit tests + one live smoke test (skips gracefully when blocked)
bun run typecheck
```
