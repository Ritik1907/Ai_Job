// Data source: shine.com public search and job-detail pages (server-rendered).
// No authentication required. Each page embeds its data as JSON in the
// <script id="__NEXT_DATA__"> block, which we extract with a bounded regex
// (no DOM parser needed; zero runtime dependencies).

export const BASE_URL = "https://www.shine.com"
export const SEARCH_URL = `${BASE_URL}/job-search`
export const DETAIL_URL = `${BASE_URL}/jobs`

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

const UA = "Mozilla/5.0 (compatible; shine-search-cli/1.0)"

/** Fetch HTML with exponential backoff on 429/5xx. Returns "" on a 404. */
export async function htmlFetch(url: string): Promise<string> {
  const maxRetries = 6
  let delay = 500
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    const response = await fetch(url, {
      headers: {
        "User-Agent": UA,
        Accept: "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
      },
      redirect: "follow",
      signal: AbortSignal.timeout(20000),
    })
    if (response.status === 429 || response.status >= 500) {
      if (attempt === maxRetries) {
        throw new Error(`Request failed: ${response.status} ${response.statusText}`)
      }
      const jitter = Math.floor(Math.random() * 500)
      await new Promise((r) => setTimeout(r, delay + jitter))
      delay = Math.min(delay * 2, 8000)
      continue
    }
    if (response.status === 404) return ""
    if (!response.ok) {
      throw new Error(`Request failed: ${response.status} ${response.statusText}`)
    }
    return response.text()
  }
  throw new Error("Request failed after max retries")
}

/** Extract + parse the __NEXT_DATA__ JSON payload from a Shine page. */
export function extractNextData(html: string): Record<string, unknown> | null {
  const m = html.match(
    /<script id="__NEXT_DATA__" type="application\/json">([\s\S]*?)<\/script>/,
  )
  if (!m) return null
  try {
    return JSON.parse(m[1]) as Record<string, unknown>
  } catch {
    return null
  }
}

export interface JobCard {
  id: string
  title: string
  company: string | null
  companyUrl: string | null
  location: string | null
  date: string | null
  url: string
}

export interface JobDetail extends JobCard {
  description: string | null
  experience: string | null
  salary: string | null
  industry: string | null
  skills: string | null
  employmentType: string | null
}

interface RawShineJob {
  id?: number | string
  jJT?: string | null // title
  jCName?: string | null // company name
  jLoc?: string[] | null // locations
  jPDate?: string | null // posted date
  jExpDate?: string | null // expiry date
  jExp?: string | null // experience range text
  jSal?: string | null // salary text
  jInd?: string | null // industry
  jKwd?: string | null // keywords/skills
  jJD?: string | null // description
  jET?: string | null // employment type
  jSlug?: string | null // "<job-slug>/<company-slug>/<id>"
}

function str(v: unknown): string | null {
  return typeof v === "string" && v.trim() !== "" ? v.trim() : null
}

function toCard(j: RawShineJob): JobCard {
  const slug = str(j.jSlug) ?? ""
  return {
    id: String(j.id ?? ""),
    title: str(j.jJT) ?? "(untitled)",
    company: str(j.jCName),
    companyUrl: null,
    location: Array.isArray(j.jLoc) && j.jLoc.length ? j.jLoc.join(", ") : null,
    date: str(j.jPDate)?.slice(0, 10) ?? null,
    url: slug ? `${DETAIL_URL}/${slug}` : `${DETAIL_URL}/${String(j.id ?? "")}`,
  }
}

/**
 * Pull the results array out of a search or detail page's NEXT_DATA.
 * Search pages nest it at props.pageProps.initialState.jsrp.searchresult.data.results;
 * detail pages put it at props.pageProps.data.results.
 */
export function resultsFromNextData(data: Record<string, unknown>): RawShineJob[] {
  try {
    const props = data.props as Record<string, unknown> | undefined
    const pageProps = props?.pageProps as Record<string, unknown> | undefined
    if (!pageProps) return []

    // Detail-page shape.
    const detailData = pageProps.data as Record<string, unknown> | undefined
    if (
      detailData &&
      Array.isArray((detailData as { results?: unknown }).results)
    ) {
      return (detailData as { results: RawShineJob[] }).results
    }

    // Search-page shape.
    const initialState = pageProps.initialState as Record<string, unknown> | undefined
    const jsrp = initialState?.jsrp as Record<string, unknown> | undefined
    const searchresult = jsrp?.searchresult as Record<string, unknown> | undefined
    const srData = searchresult?.data as Record<string, unknown> | undefined
    if (srData && Array.isArray(srData.results)) {
      return srData.results as RawShineJob[]
    }
  } catch {
    // fall through
  }
  return []
}

export function parseSearchJobs(html: string): JobCard[] {
  const data = extractNextData(html)
  if (!data) return []
  return resultsFromNextData(data).map(toCard)
}

export function parseJobDetail(html: string, fallbackId: string): JobDetail | null {
  const data = extractNextData(html)
  if (!data) return null
  const raw = resultsFromNextData(data)[0]
  if (!raw) return null
  const card = toCard(raw)
  return {
    ...card,
    id: card.id || fallbackId,
    description: str(raw.jJD),
    experience: str(raw.jExp),
    salary: str(raw.jSal),
    industry: str(raw.jInd),
    skills: str(raw.jKwd),
    employmentType: str(raw.jET),
  }
}

/**
 * Build the SEO slug for a search URL: lowercase, non-alphanumerics collapsed
 * to single hyphens, trimmed of leading/trailing hyphens. Multi-word queries
 * become one slug segment ("genai engineer" -> "genai-engineer-jobs").
 */
export function slugify(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
}

export function buildSearchUrl(query: string | undefined, location: string | undefined, page: number): string {
  // City goes inline in one slug segment: /job-search/<q>-jobs-in-<city>
  // (a separate /in-<city> path segment 404s). Browse-all forms:
  // /job-search/jobs and /job-search/jobs-in-<city>.
  const q = query ? `${slugify(query)}-jobs` : "jobs"
  const loc = location ? `-in-${slugify(location)}` : ""
  const params = new URLSearchParams()
  if (page > 1) params.set("page", String(page))
  const qs = params.toString()
  return `${SEARCH_URL}/${q}${loc}${qs ? `?${qs}` : ""}`
}

/** True when a posting date falls within `days` of now. Undated posts pass. */
export function withinJobage(dateIso: string | null, days: number): boolean {
  if (!days || days <= 0) return true
  if (!dateIso) return true
  const t = Date.parse(dateIso)
  if (isNaN(t)) return true
  return Date.now() - t <= days * 86400000
}
