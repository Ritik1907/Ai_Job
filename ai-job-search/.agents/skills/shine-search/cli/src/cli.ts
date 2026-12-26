#!/usr/bin/env bun
// CLI for searching jobs on shine.com (India). Zero runtime dependencies.
// Personal use only — keep volume low; shine.com is a free public board but
// automated access should stay modest and non-commercial.

import { runSearch, type SearchOpts } from "./commands/search.js"
import { runDetail, type DetailOpts } from "./commands/detail.js"

interface Flags {
  _: string[]
  [k: string]: string | boolean | string[]
}

function parseFlags(argv: string[]): Flags {
  const flags: Flags = { _: [] }
  const alias: Record<string, string> = { q: "query", l: "location", n: "limit" }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a.startsWith("--") || a.startsWith("-")) {
      const key = alias[a.replace(/^-+/, "")] ?? a.replace(/^-+/, "")
      const next = argv[i + 1]
      if (next === undefined || next.startsWith("-")) {
        flags[key] = true
      } else {
        flags[key] = next
        i++
      }
    } else {
      ;(flags._ as string[]).push(a)
    }
  }
  return flags
}

const HELP = `shine-cli — search jobs on shine.com (India)

USAGE
  bun run src/cli.ts search [flags]
  bun run src/cli.ts detail <url|slug> [--format json|plain]

SEARCH FLAGS
  --query, -q <text>   Keywords (job title or skill), e.g. "genai", "llm engineer".
                       Multi-word queries are slugified into the URL. Recommended:
                       single concepts ("generative ai", "python") match best.
  --location, -l <text>  City filter, e.g. "Bengaluru", "Mumbai". Appended as /in-<city>.
  --jobage <days>      Client-side filter: posted within N days. Default: all.
  --page <n>           1-indexed page (20 results/page). Default 1.
  --limit, -n <n>      Cap results emitted (client-side).
  --format <fmt>       json (default) | table | plain.

DETAIL
  Pass the job's URL from search results (or its jSlug path). A bare numeric id
  cannot be resolved to a detail page by shine.com — pass the URL.

EXAMPLES
  bun run src/cli.ts search -q "generative ai" -l "Bangalore" --format table
  bun run src/cli.ts search -q "llm" -l "Bengaluru" --jobage 14 --limit 20
  bun run src/cli.ts detail https://www.shine.com/jobs/<slug>/<company>/<id> --format plain

Personal use only — keep request volume low.
`

const KNOWN_FLAGS: Record<string, Set<string>> = {
  search: new Set(["query", "location", "jobage", "page", "limit", "format", "help", "h"]),
  detail: new Set(["format", "help", "h"]),
}

async function main(): Promise<number> {
  const argv = process.argv.slice(2)
  const flags = parseFlags(argv)
  const cmd = (flags._ as string[])[0]

  if (!cmd || flags.help || flags.h) {
    process.stdout.write(HELP)
    return cmd ? 0 : 1
  }

  const knownFlags = KNOWN_FLAGS[cmd]
  if (knownFlags) {
    for (const key of Object.keys(flags)) {
      if (key === "_" || knownFlags.has(key)) continue
      process.stderr.write(
        JSON.stringify({
          error: `unknown flag --${key} for '${cmd}' - flags are never silently ignored; see --help for the supported flags`,
          code: "UNKNOWN_FLAG",
        }) + "\n",
      )
      return 1
    }
  }

  const parseIntFlag = (name: string): number | null => {
    const val = parseInt(flags[name] as string, 10)
    if (isNaN(val)) {
      process.stderr.write(JSON.stringify({ error: `--${name} must be a number, got "${flags[name]}"`, code: "BAD_ARG" }) + "\n")
      return null
    }
    return val
  }

  if (cmd === "search") {
    for (const f of ["jobage", "page", "limit"]) {
      if (flags[f] !== undefined && typeof flags[f] !== "boolean") {
        const v = parseIntFlag(f)
        if (v === null) return 1
        flags[f] = String(v)
      }
    }
    const opts: SearchOpts = {
      query: typeof flags.query === "string" ? flags.query : undefined,
      location: typeof flags.location === "string" ? flags.location : undefined,
      jobage: flags.jobage ? parseInt(flags.jobage as string, 10) : 0,
      page: flags.page ? Math.max(1, parseInt(flags.page as string, 10)) : 1,
      limit: flags.limit ? parseInt(flags.limit as string, 10) : undefined,
      format: (["json", "table", "plain"].includes(flags.format as string)
        ? flags.format
        : "json") as SearchOpts["format"],
    }
    return runSearch(opts)
  }

  if (cmd === "detail") {
    const id = (flags._ as string[])[1]
    if (!id) {
      process.stderr.write(JSON.stringify({ error: "detail requires a job <url|slug> from search results", code: "NO_ID" }) + "\n")
      return 1
    }
    const fmt = (flags.format as string) || "json"
    const opts: DetailOpts = {
      ref: id,
      format: (fmt === "plain" ? "plain" : "json") as DetailOpts["format"],
    }
    return runDetail(opts)
  }

  process.stderr.write(JSON.stringify({ error: `Unknown command "${cmd}"`, code: "BAD_CMD" }) + "\n")
  return 1
}

main()
  .then((code) => process.exit(code))
  .catch((e) => {
    process.stderr.write(
      JSON.stringify({
        error: e instanceof Error ? e.message : String(e),
        code: "INTERNAL_ERROR",
      }) + "\n",
    )
    process.exit(1)
  })
