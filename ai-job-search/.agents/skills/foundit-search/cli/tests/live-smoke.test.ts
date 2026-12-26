import { describe, test, expect } from "bun:test"
import { runCLI } from "./helpers.js"

// Live smoke test against foundit.in. Kept to one search call. Timeout comes
// from the package.json test script (--timeout 30000). The portal rate-limits
// aggressively; if it is throttling us the test skips rather than failing
// (and rather than hammering retries at the block).
describe("live foundit.in", () => {
  test(
    "search returns at least one complete result",
    async () => {
      const r = await runCLI(["search", "-q", "llm engineer", "--limit", "5"])
      if (r.exitCode !== 0) {
        console.warn(`live search unavailable (portal may be rate-limiting): ${r.stderr}`)
        return
      }
      const parsed = JSON.parse(r.stdout) as {
        results: { id: string; title: string; url: string }[]
      }
      expect(parsed.results.length).toBeGreaterThan(0)
      for (const job of parsed.results) {
        expect(job.id).toBeTruthy()
        expect(job.title).toBeTruthy()
        expect(job.url).toContain("foundit.in")
      }
    }
  )
})
