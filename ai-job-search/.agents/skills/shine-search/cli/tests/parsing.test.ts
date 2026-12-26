import { expect, test, describe } from "bun:test"
import {
  slugify,
  buildSearchUrl,
  withinJobage,
  parseSearchJobs,
  parseJobDetail,
} from "../src/helpers.js"

describe("slugify", () => {
  test("lowercases and hyphenates multi-word queries", () => {
    expect(slugify("Generative AI Engineer")).toBe("generative-ai-engineer")
  })

  test("collapses repeated separators and trims", () => {
    expect(slugify("  LLM / GenAI -- roles!  ")).toBe("llm-genai-roles")
  })

  test("strips non-latin characters to hyphens then trims", () => {
    expect(slugify("café bar")).toBe("caf-bar")
  })
})

describe("buildSearchUrl", () => {
  test("query only", () => {
    expect(buildSearchUrl("genai engineer", undefined, 1)).toBe(
      "https://www.shine.com/job-search/genai-engineer-jobs",
    )
  })

  test("query + location share one slug segment; page appends as query", () => {
    expect(buildSearchUrl("python", "Bengaluru", 2)).toBe(
      "https://www.shine.com/job-search/python-jobs-in-bengaluru?page=2",
    )
  })

  test("location only", () => {
    expect(buildSearchUrl(undefined, "Mumbai", 1)).toBe(
      "https://www.shine.com/job-search/jobs-in-mumbai",
    )
  })
})

describe("withinJobage", () => {
  const now = Date.now()
  test("passes undated results through", () => {
    expect(withinJobage(null, 14)).toBe(true)
  })
  test("fresh date passes, old date fails", () => {
    expect(withinJobage(new Date(now - 2 * 86400000).toISOString(), 14)).toBe(true)
    expect(withinJobage(new Date(now - 30 * 86400000).toISOString(), 14)).toBe(false)
  })
})

const SEARCH_FIXTURE = `<html><script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"initialState":{"jsrp":{"searchresult":{"data":{"count":2,"results":[{"id":19426568,"jJT":"Python Software Engineer (Cloud &amp; Generative AI)","jCName":"Algorithm Health Limited","jLoc":["Chennai","Bangalore"],"jPDate":"2026-08-19T05:56:59","jExp":"3 to 6 Yrs","jSal":"Rs 10 - 16 Lakh/Yr","jInd":"IT Services &amp; Consulting","jKwd":"python, fastapi, genai","jSlug":"python-software-engineer-cloud-and-generative-ai/algorithm-health-limited/19426568"},{"id":123,"jJT":"","jCName":null,"jLoc":[],"jPDate":null,"jSlug":""}]}}}}}}}</script></html>`

describe("parseSearchJobs", () => {
  const jobs = parseSearchJobs(SEARCH_FIXTURE)

  test("extracts both cards", () => {
    expect(jobs.length).toBe(2)
  })

  test("maps shine fields to the portal contract", () => {
    const j = jobs[0]
    expect(j.id).toBe("19426568")
    expect(j.title).toContain("Python Software Engineer")
    expect(j.company).toBe("Algorithm Health Limited")
    expect(j.location).toBe("Chennai, Bangalore")
    expect(j.date).toBe("2026-08-19")
    expect(j.url).toBe(
      "https://www.shine.com/jobs/python-software-engineer-cloud-and-generative-ai/algorithm-health-limited/19426568",
    )
  })

  test("missing values become null, never omitted", () => {
    const j = jobs[1]
    expect(j.company).toBeNull()
    expect(j.location).toBeNull()
    expect(j.date).toBeNull()
  })

  test("returns empty array on pages without NEXT_DATA", () => {
    expect(parseSearchJobs("<html>nope</html>")).toEqual([])
  })
})

const DETAIL_FIXTURE = `<html><script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"data":{"results":[{"id":19426568,"jJT":"Python Software Engineer (Cloud &amp; Generative AI)","jCName":"Algorithm Health Limited","jLoc":["Chennai"],"jPDate":"2026-08-19T05:56:59","jExp":"3 to 6 Yrs","jSal":"Rs 10 - 16 Lakh/Yr","jInd":"IT Services &amp; Consulting","jET":"Full-Time","jKwd":"python, fastapi, genai","jJD":"About the Role\\nAlgorithm Health is hiring.","jSlug":"python-software-engineer-cloud-and-generative-ai/algorithm-health-limited/19426568"}]}}}}</script></html>`

describe("parseJobDetail", () => {
  test("parses description and metadata", () => {
    const d = parseJobDetail(DETAIL_FIXTURE, "fallback")
    expect(d).not.toBeNull()
    expect(d!.title).toContain("Python Software Engineer")
    expect(d!.description).toContain("About the Role")
    expect(d!.experience).toBe("3 to 6 Yrs")
    expect(d!.employmentType).toBe("Full-Time")
    expect(d!.skills).toContain("fastapi")
  })

  test("returns null when no data block exists", () => {
    expect(parseJobDetail("<html>404</html>", "x")).toBeNull()
  })
})
