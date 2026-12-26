import {
  htmlFetch,
  extractJsonLdJobPosting,
  extractMetaDescription,
  writeError,
  type JobDetail,
} from "../helpers.js"

export interface DetailOpts {
  ref: string // numeric foundit job id, or a foundit.in JD URL
  format: "json" | "plain"
}

/**
 * Accept a bare numeric id or any foundit.in job URL and normalize it to the
 * canonical JD-page URL. Foundit serves detail pages at
 * /job-detail/<slug>-<id> — the slug is not required, the id suffix resolves.
 */
function normalizeUrl(input: string): string | null {
  const idMatch =
    input.match(/foundit\.in\/(?:middleware\/)?(?:job-detail|srd)[^?]*?(\d{6,})(?:[/?]|$)/i) ??
    input.match(/foundit\.in.*[?&](?:jobId|id)=(\d{6,})/i)
  if (idMatch) return `https://www.foundit.in/middleware/jobdetail/${idMatch[1]}`
  if (/^\d{6,}$/.test(input)) return `https://www.foundit.in/middleware/jobdetail/${input}`
  if (input.startsWith("http") && input.includes("foundit.in")) {
    // A seoJdUrl from search results — use as-is.
    return input
  }
  return null
}

function textOf(v: unknown): string | null {
  if (typeof v === "string" && v.trim()) return v.trim()
  if (v && typeof v === "object") {
    const o = v as Record<string, unknown>
    const t = o["@type"] === "MonetaryAmount" || o.value != null ? o.value : null
    if (t && typeof t !== "object" && String(t).trim()) return String(t).trim()
  }
  return null
}

export async function runDetail(opts: DetailOpts): Promise<number> {
  const url = normalizeUrl(opts.ref)
  if (!url) {
    writeError(`Could not parse a foundit.in job id/URL from "${opts.ref}"`, "BAD_ID")
    return 1
  }
  try {
    const html = await htmlFetch(url)
    let description: string | null = null
    let title: string | null = null
    let employmentType: string | null = null
    let industry: string | null = null
    let skills: string | null = null

    if (!html) {
      writeError("Job not found", "NOT_FOUND")
      return 1
    }

    const ld = extractJsonLdJobPosting(html)
    if (ld) {
      title = textOf(ld.name)
      description = textOf(ld.description)
      employmentType = textOf(ld.employmentType)
      industry = textOf(ld.industry) ?? textOf(ld.occupationalCategory)
      const skillsRaw = ld.skills ?? ld.qualifications
      skills = Array.isArray(skillsRaw)
        ? skillsRaw.map((s) => textOf(s)).filter(Boolean).join(", ") || null
        : textOf(skillsRaw)
    } else {
      description = extractMetaDescription(html)
    }

    if (!description) {
      writeError("Could not extract a job description from the page", "PARSE_FAILED")
      return 1
    }

    const job: JobDetail = {
      id: opts.ref.match(/(\d{6,})/)?.[1] ?? opts.ref,
      title: title ?? "(untitled)",
      company: null,
      companyUrl: null,
      location: null,
      date: null,
      url,
      description,
      experience: null,
      employmentType,
      industry,
      skills,
    }

    if (opts.format === "plain") {
      const lines = [
        job.title,
        "",
        job.employmentType ? `Employment: ${job.employmentType}` : "",
        job.industry ? `Industry: ${job.industry}` : "",
        job.skills ? `Skills: ${job.skills}` : "",
        "",
        job.description,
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
