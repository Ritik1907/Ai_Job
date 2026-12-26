import { describe, test, expect } from "bun:test"
import {
  parseSearchJobs,
  extractJsonLdJobPosting,
  extractMetaDescription,
  buildApiUrl,
  withinJobage,
} from "../src/helpers.js"

describe("buildApiUrl", () => {
  test("encodes query, paging, and page size", () => {
    const url = buildApiUrl({ query: "llm engineer", limit: 20, startRow: 20 })
    expect(url).toContain("https://www.foundit.in/middleware/jobsearch?")
    expect(url).toContain("query=llm+engineer")
    expect(url).toContain("limit=20")
    expect(url).toContain("startRow=20")
  })
})

describe("parseSearchJobs", () => {
  const body = {
    jobSearchResponse: {
      meta: { totalRecord: 120 },
      data: [
        {
          id: 63642774,
          title: "AI / LLM Engineer",
          companyName: "Infosys",
          locations: "Pune, India",
          createdAt: "2026-08-19T10:00:00Z",
          seoJdUrl: "https://www.foundit.in/job-detail/ai-llm-engineer-infosys-63642774",
          minimumExperience: { years: 2 },
          maximumExperience: { years: 5 },
          skills: ["python", "llm", "genai"],
          employmentTypes: ["Full Time"],
        },
        {
          id: 63734376,
          title: "",
          companyName: null,
          locations: null,
          createdAt: null,
        },
      ],
    },
  }

  test("maps middleware fields to the portal contract", () => {
    const { total, jobs } = parseSearchJobs(body)
    expect(total).toBe(120)
    expect(jobs.length).toBe(2)
    const j = jobs[0]
    expect(j.id).toBe("63642774")
    expect(j.title).toBe("AI / LLM Engineer")
    expect(j.company).toBe("Infosys")
    expect(j.location).toBe("Pune, India")
    expect(j.date).toBe("2026-08-19")
    expect(j.url).toContain("foundit.in/job-detail")
  })

  test("missing values become null, never omitted", () => {
    const j = parseSearchJobs(body).jobs[1]
    expect(j.company).toBeNull()
    expect(j.location).toBeNull()
    expect(j.date).toBeNull()
    expect(j.title).toBe("(untitled)")
  })

  test("empty body yields empty results without crashing", () => {
    const r = parseSearchJobs({})
    expect(r.jobs).toEqual([])
    expect(r.total).toBeNull()
  })
})

describe("extractJsonLdJobPosting", () => {
  test("parses a direct JobPosting block", () => {
    const html = `<html><script type="application/ld+json">{"@type":"JobPosting","name":"LLM Engineer","description":"Build RAG systems"}</script></html>`
    const ld = extractJsonLdJobPosting(html)
    expect(ld?.name).toBe("LLM Engineer")
  })

  test("finds JobPosting inside an @graph wrapper", () => {
    const html = `<script type="application/ld+json">{"@graph":[{"@type":"WebPage"},{"@type":"JobPosting","name":"X"}]}</script>`
    expect(extractJsonLdJobPosting(html)?.name).toBe("X")
  })

  test("returns null when absent or malformed", () => {
    expect(extractJsonLdJobPosting("<html></html>")).toBeNull()
    expect(extractJsonLdJobPosting(`<script type="application/ld+json">{bad</script>`)).toBeNull()
  })
})

describe("extractMetaDescription", () => {
  test("pulls the description meta tag", () => {
    const html = `<meta name="description" content="Senior LLM role in Bengaluru">`
    expect(extractMetaDescription(html)).toBe("Senior LLM role in Bengaluru")
  })
})

describe("withinJobage", () => {
  test("undated and fresh pass; stale fails", () => {
    expect(withinJobage(null, 14)).toBe(true)
    expect(withinJobage(new Date(Date.now() - 86400000).toISOString(), 14)).toBe(true)
    expect(withinJobage(new Date(Date.now() - 30 * 86400000).toISOString(), 14)).toBe(false)
  })
})
