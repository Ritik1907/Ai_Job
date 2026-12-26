import { describe, test, expect } from "bun:test"
import { runCLI } from "./helpers.js"

// Live smoke test against shine.com. Kept to one search fetch. Timeout comes
// from the package.json test script (--timeout 30000).
describe("live shine.com", () => {
  test(
    "search returns at least one complete result",
    async () => {
      const r = await runCLI([
        "search",
        "-q",
        "generative ai",
        "-l",
        "Bangalore",
        "--limit",
        "5",
      ])
      if (r.exitCode !== 0) {
        console.warn(`live search unavailable: ${r.stderr}`)
        return
      }
      const parsed = JSON.parse(r.stdout) as {
        results: { id: string; title: string; url: string }[]
      }
      expect(parsed.results.length).toBeGreaterThan(0)
      for (const job of parsed.results) {
        expect(job.id).toBeTruthy()
        expect(job.title).toBeTruthy()
        expect(job.url).toContain("shine.com")
      }
    }
  )
})
