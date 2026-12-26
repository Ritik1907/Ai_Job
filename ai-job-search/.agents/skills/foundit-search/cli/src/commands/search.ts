import {
  buildApiUrl,
  parseSearchJobs,
  withinJobage,
  writeError,
  apiFetchJson,
  type JobCard,
} from "../helpers.js"

export interface SearchOpts {
  query?: string
  location?: string
  jobage: number
  page: number
  limit?: number
  format: "json" | "table" | "plain"
}

const PAGE_SIZE = 20

function matchesLocation(card: JobCard, location: string): boolean {
  const hay = `${card.location || ""} ${card.title}`.toLowerCase()
  // Accept either "Bengaluru" or the common alias "Bangalore", etc. — a plain
  // substring check on the raw string the user passed.
  const aliases: Record<string, string[]> = {
    bangalore: ["bangalore", "bengaluru"],
    bengaluru: ["bangalore", "bengaluru"],
    bombay: ["mumbai", "bombay"],
    mumbai: ["mumbai", "bombay"],
    calcutta: ["kolkata", "calcutta"],
    kolkata: ["kolkata", "calcutta"],
    madras: ["chennai", "madras"],
    chennai: ["chennai", "madras"],
  }
  const key = location.toLowerCase().trim()
  const needles = aliases[key] ?? [key]
  return needles.some((n) => hay.includes(n))
}

function renderTable(cards: JobCard[]): string {
  if (cards.length === 0) return "No results."
  const rows = cards.map((c) => {
    const id = c.id.slice(0, 10).padEnd(10)
    const title = (c.title || "").slice(0, 42).padEnd(42)
    const company = (c.company || "—").slice(0, 26).padEnd(26)
    const loc = (c.location || "—").slice(0, 24).padEnd(24)
    const date = c.date || "—"
    return `${id} ${title} ${company} ${loc} ${date}`
  })
  const header =
    "ID".padEnd(10) +
    " " +
    "TITLE".padEnd(42) +
    " " +
    "COMPANY".padEnd(26) +
    " " +
    "LOCATION".padEnd(24) +
    " DATE"
  return [header, "-".repeat(header.length), ...rows].join("\n")
}

export async function runSearch(opts: SearchOpts): Promise<number> {
  try {
    const startRow = (opts.page - 1) * PAGE_SIZE
    const url = buildApiUrl({ query: opts.query, limit: PAGE_SIZE, startRow })
    const body = await apiFetchJson(url)
    let cards = parseSearchJobs(body).jobs
    if (opts.location) cards = cards.filter((c) => matchesLocation(c, opts.location!))
    cards = cards.filter((c) => withinJobage(c.date, opts.jobage))
    if (opts.limit !== undefined && opts.limit >= 0) cards = cards.slice(0, opts.limit)

    if (opts.format === "table") {
      process.stdout.write(renderTable(cards) + "\n")
    } else if (opts.format === "plain") {
      process.stdout.write(
        cards
          .map(
            (c) =>
              `${c.title}\n  ${c.company || "—"} · ${c.location || "—"} · ${c.date || "—"}\n  id: ${c.id}\n  ${c.url}`,
          )
          .join("\n\n") + "\n",
      )
    } else {
      process.stdout.write(
        JSON.stringify({ meta: { count: cards.length, page: opts.page }, results: cards }, null, 2) + "\n",
      )
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "SEARCH_FAILED")
    return 1
  }
}
