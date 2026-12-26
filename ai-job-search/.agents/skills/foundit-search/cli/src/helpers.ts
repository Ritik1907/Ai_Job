// Data source: foundit.in (India, formerly Monster India). Two public,
// unauthenticated surfaces are used:
//   1. The site homepage — fetched once per run to obtain session cookies
//      (the search API rejects requests without them).
//   2. The JSON search middleware (`/middleware/jobsearch`) — requires an
//      `Accept: application/json` header plus those cookies.
//   3. Public job-detail pages (seoJdUrl from search hits), parsed via their
//      embedded JSON-LD JobPosting block.
// Zero runtime dependencies: plain fetch + regex parsing.

export const BASE_URL = "https://www.foundit.in"
export const SEARCH_API = `${BASE_URL}/middleware/jobsearch`

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

const UA = "Mozilla/5.0 (compatible; foundit-search-cli/1.0)"

/** Collect set-cookie pairs from a response into a single Cookie header value. */
function cookieHeaderFrom(response: Response): string {
  const jar = new Map<string, string>()
  const cookies =
    typeof response.headers.getSetCookie === "function"
      ? response.headers.getSetCookie()
      : []
  for (const line of cookies) {
    const [pair] = line.split(";")
    const eq = pair.indexOf("=")
    if (eq > 0) jar.set(pair.slice(0, eq).trim(), pair.slice(eq + 1).trim())
  }
  return [...jar.entries()].map(([k, v]) => `${k}=${v}`).join("; ")
}

let cachedCookies: { value: string; at: number } | null = null
const COOKIE_TTL_MS = 15 * 60 * 1000

/**
 * Bootstrap session cookies by hitting the homepage once. Foundit's middleware
 * answers 400 "content negotiation failed" without them. Cached for 15 minutes
 * so repeated CLI calls don't re-hit the homepage.
 */
export async function bootstrapCookies(force = false): Promise<string> {
  if (!force && cachedCookies && Date.now() - cachedCookies.at < COOKIE_TTL_MS) {
    return cachedCookies.value
  }
  const maxRetries = 3
  let delay = 1500
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    const response = await fetch(`${BASE_URL}/`, {
      headers: { "User-Agent": UA, Accept: "text/html" },
      redirect: "follow",
      signal: AbortSignal.timeout(20000),
    })
    if (response.ok) {
      const cookie = cookieHeaderFrom(response)
      if (!cookie) throw new Error("foundit.in served no session cookies")
      cachedCookies = { value: cookie, at: Date.now() }
      return cookie
    }
    if (attempt < maxRetries) {
      const jitter = Math.floor(Math.random() * 800)
      await new Promise((r) => setTimeout(r, delay + jitter))
      delay = Math.min(delay * 2, 10000)
      continue
    }
    if (response.status === 403 || response.status === 503) {
      throw new Error(
        `foundit.in is rate-limiting this client (${response.status}) — wait several minutes and retry`,
      )
    }
    throw new Error(`Homepage bootstrap failed: ${response.status} ${response.statusText}`)
  }
  throw new Error("Homepage bootstrap failed after max retries")
}

/** Fetch JSON from the middleware with backoff; re-bootstraps cookies once on rejection. */
export async function apiFetchJson(url: string): Promise<Record<string, unknown>> {
  const maxRetries = 6
  let delay = 800
  let bootstrapped = false
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    let cookie = ""
    try {
      cookie = await bootstrapCookies()
    } catch (e) {
      if (!bootstrapped && attempt < maxRetries) continue
      throw e
    }
    const response = await fetch(url, {
      headers: {
        "User-Agent": UA,
        Accept: "application/json",
        Referer: `${SEARCH_API}`,
        ...(cookie ? { Cookie: cookie } : {}),
      },
      redirect: "follow",
      signal: AbortSignal.timeout(20000),
    })
    if (response.status === 429 || response.status >= 500 || response.status === 403) {
      if (attempt === maxRetries) {
        throw new Error(`Request failed: ${response.status} ${response.statusText}`)
      }
      const jitter = Math.floor(Math.random() * 600)
      await new Promise((r) => setTimeout(r, delay + jitter))
      delay = Math.min(delay * 2, 10000)
      continue
    }
    const text = await response.text()
    let body: Record<string, unknown> | null = null
    try {
      body = JSON.parse(text) as Record<string, unknown>
    } catch {
      body = null
    }
    // The middleware's generic rejection for throttled/flagged requests.
    if (
      !response.ok ||
      (body && typeof body.error !== "undefined" && !body.jobSearchResponse)
    ) {
      if (!bootstrapped) {
        // Stale or missing cookies are the usual cause — refresh once.
        bootstrapped = true
        cachedCookies = null
        await bootstrapCookies(true)
        continue
      }
      const msg =
        body && typeof body.message === "string"
          ? body.message
          : `Request failed: ${response.status}`
      throw new Error(`foundit middleware rejected the search: ${msg}`)
    }
    if (!body) throw new Error("foundit middleware returned non-JSON output")
    return body
  }
  throw new Error("Request failed after max retries")
}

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
  employmentType: string | null
  industry: string | null
  skills: string | null
}

interface RawFounditJob {
  id?: number | string
  jobId?: number | string
  title?: string | null
  companyName?: string | null
  locations?: string | null
  createdAt?: string | null
  lastUpdated?: string | null
  jdUrl?: string | null
  seoJdUrl?: string | null
  redirectUrl?: string | null
  minimumExperience?: { years?: number } | null
  maximumExperience?: { years?: number } | null
  minimumSalary?: number | null
  maximumSalary?: number | null
  currencyCode?: string | null
  skills?: unknown
  employmentTypes?: unknown
  industries?: unknown
}

function str(v: unknown): string | null {
  return typeof v === "string" && v.trim() !== "" ? v.trim() : null
}

function listToStr(v: unknown): string | null {
  if (Array.isArray(v)) {
    const parts = v
      .map((x) =>
        typeof x === "string" ? x : x && typeof x === "object" && "name" in (x as object)
          ? String((x as { name: unknown }).name ?? "")
          : "",
      )
      .filter(Boolean)
    return parts.length ? parts.join(", ") : null
  }
  return str(v)
}

function postingUrl(j: RawFounditJob): string | null {
  return str(j.seoJdUrl) ?? str(j.jdUrl) ?? str(j.redirectUrl)
}

function expText(j: RawFounditJob): string | null {
  const lo = j.minimumExperience?.years
  const hi = j.maximumExperience?.years
  if (lo == null && hi == null) return null
  if (lo != null && hi != null) return `${lo}-${hi} Yrs`
  return `${lo ?? hi} Yrs`
}

function salaryText(j: RawFounditJob): string | null {
  if (j.minimumSalary == null && j.maximumSalary == null) return null
  const cur = str(j.currencyCode) ?? ""
  const fmt = (n: number | null | undefined) =>
    n == null ? "?" : n >= 1000 ? `${Math.round(n / 1000)}k` : String(n)
  return `${cur} ${fmt(j.minimumSalary)} - ${fmt(j.maximumSalary)}`.trim()
}

export function parseSearchJobs(body: Record<string, unknown>): { total: number | null; jobs: JobCard[] } {
  const resp = body.jobSearchResponse as Record<string, unknown> | undefined
  if (!resp) return { total: null, jobs: [] }
  const meta = resp.meta as Record<string, unknown> | undefined
  const total = typeof meta?.totalRecord === "number" ? meta.totalRecord : null
  const raw = Array.isArray(resp.data) ? (resp.data as RawFounditJob[]) : []
  const jobs: JobCard[] = []
  for (const j of raw) {
    const url = postingUrl(j)
    jobs.push({
      id: String(j.id ?? j.jobId ?? ""),
      title: str(j.title) ?? "(untitled)",
      company: str(j.companyName),
      companyUrl: null,
      location: str(j.locations),
      date: str(j.createdAt)?.slice(0, 10) ?? str(j.lastUpdated)?.slice(0, 10) ?? null,
      url: url ?? "",
    })
  }
  return { total, jobs }
}

export function extraFields(j: RawFounditJob): Pick<JobDetail, "experience" | "employmentType" | "industry" | "skills"> {
  return {
    experience: expText(j),
    employmentType: listToStr(j.employmentTypes),
    industry: listToStr(j.industries),
    skills: listToStr(j.skills),
  }
}

/**
 * Extract the JSON-LD JobPosting block (if any) from a job-detail page.
 */
export function extractJsonLdJobPosting(html: string): Record<string, unknown> | null {
  const re = /<script type="application\/ld\+json">([\s\S]*?)<\/script>/gi
  let m: RegExpExecArray | null
  while ((m = re.exec(html)) !== null) {
    try {
      const parsed = JSON.parse(m[1]) as unknown
      const queue: unknown[] = Array.isArray(parsed) ? [...parsed] : [parsed]
      while (queue.length) {
        const node = queue.shift()
        if (!node || typeof node !== "object") continue
        const obj = node as Record<string, unknown>
        if ("@graph" in obj && Array.isArray(obj["@graph"])) queue.push(...(obj["@graph"] as unknown[]))
        if (
          "@type" in obj &&
          Array.isArray(obj["@type"]) === false &&
          String(obj["@type"]).toLowerCase() === "jobposting"
        ) {
          return obj
        }
        if ("@type" in obj && Array.isArray(obj["@type"]) && (obj["@type"] as unknown[]).some((t) => String(t).toLowerCase() === "jobposting")) {
          return obj
        }
      }
    } catch {
      continue
    }
  }
  return null
}

/** Fallback: pull the meta-description text out of a page. */
export function extractMetaDescription(html: string): string | null {
  const m = html.match(
    /<meta[^>]+name=["']description["'][^>]+content=["']([^"']+)["']/i,
  )
  return m ? m[1] : null
}

export function buildApiUrl(opts: {
  query?: string
  limit: number
  startRow: number
}): string {
  const params = new URLSearchParams()
  if (opts.query) params.set("query", opts.query)
  params.set("sort", "1")
  params.set("limit", String(opts.limit))
  params.set("startRow", String(opts.startRow))
  return `${SEARCH_API}?${params.toString()}`
}

/** True when a posting date falls within `days` of now. Undated posts pass. */
export function withinJobage(dateIso: string | null, days: number): boolean {
  if (!days || days <= 0) return true
  if (!dateIso) return true
  const t = Date.parse(dateIso)
  if (isNaN(t)) return true
  return Date.now() - t <= days * 86400000
}
