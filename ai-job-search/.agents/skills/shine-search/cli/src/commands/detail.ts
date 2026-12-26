import { DETAIL_URL, htmlFetch, parseJobDetail, writeError } from "../helpers.js"

export interface DetailOpts {
  ref: string // full URL, or the jSlug path "<job-slug>/<company-slug>/<id>"
  format: "json" | "plain"
}

/**
 * Accept a shine.com job URL or its slug path. A bare numeric id is rejected:
 * shine.com resolves detail pages by slug, not by id alone.
 */
function normalizeRef(input: string): string | null {
  const urlMatch = input.match(/shine\.com\/jobs\/([a-z0-9/-]+)/i)
  if (urlMatch) return urlMatch[1].replace(/\/+$/, "")
  if (/^\d+$/.test(input)) return null
  if (/^[a-z0-9-]+(\/[a-z0-9-]+)+$/i.test(input)) return input
  return null
}

export async function runDetail(opts: DetailOpts): Promise<number> {
  const slug = normalizeRef(opts.ref)
  if (!slug) {
    writeError(
      `Could not parse a shine.com job URL/slug from "${opts.ref}" — pass the job URL printed by search (a bare id cannot be resolved)`,
      "BAD_ID",
    )
    return 1
  }
  try {
    const html = await htmlFetch(`${DETAIL_URL}/${slug}`)
    if (!html) {
      writeError("Job not found", "NOT_FOUND")
      return 1
    }
    const job = parseJobDetail(html, slug)
    if (!job) {
      writeError("Could not parse job data from page", "PARSE_FAILED")
      return 1
    }

    if (opts.format === "plain") {
      const lines = [
        job.title,
        `${job.company || "—"} · ${job.location || "—"}`,
        "",
        job.experience ? `Experience: ${job.experience}` : "",
        job.salary ? `Salary: ${job.salary}` : "",
        job.employmentType ? `Employment: ${job.employmentType}` : "",
        job.industry ? `Industry: ${job.industry}` : "",
        job.skills ? `Skills: ${job.skills}` : "",
        "",
        job.description || "(no description)",
        "",
        `URL: ${job.url}`,
      ].filter((l) => l !== "")
      process.stdout.write(lines.join("\n") + "\n")
    } else {
      process.stdout.write(JSON.stringify(job, null, 2) + "\n")
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "DETAIL_FAILED")
    return 1
  }
}
