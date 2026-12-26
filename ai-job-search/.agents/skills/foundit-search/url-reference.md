# foundit.in URL & Endpoint Reference

Recorded during portal registration (2026-08-23). Update this file when
foundit changes its API — the CLI anchors to exactly these endpoints.

## Access

- robots.txt (`https://www.foundit.in/robots.txt`): `User-agent: *` disallows
  `/seeker/dashboard`, `/seeker/profile`, `/pwa/`, `/middleware/` (publish-
  events path only), and a few others — the search middleware and JD pages
  used here are **allowed** for generic agents. `/jobs/` and `/search/` are
  disallowed only for listed AI-crawler user agents.
- No auth. BUT the middleware rejects requests without session cookies, and
  the site rate-limits aggressively (a ~6-request burst earned a multi-minute
  403 block during registration). The CLI bootstraps cookies from the homepage
  and backs off exponentially.

## Search endpoint

```
GET https://www.foundit.in/middleware/jobsearch?query=<q>&sort=1&limit=<n>&startRow=<offset>
Headers:
  Accept: application/json          <- REQUIRED (missing it => 400 "content negotiation failed")
  Cookie: <bootstrap from homepage> <- REQUIRED (same 400 without it)
```

- `sort=1` is relevance ordering.
- `startRow` is a plain offset; the CLI uses `(page-1)*20`.
- Rejections come back as `{"error":400,"message":"content negotiation failed"}`
  with HTTP 400 even when the real cause is throttling.

### Response shape

```
jobSearchResponse.meta.totalRecord   -> total hits
jobSearchResponse.data[]             -> postings
```

### Result field map (`data[]`)

| Foundit field | Meaning | Contract field |
|---|---|---|
| `id` / `jobId` | numeric posting id | `id` |
| `title` | title | `title` |
| `companyName` | company | `company` |
| `locations` | display string ("Pune, India") | `location` |
| `createdAt` / `lastUpdated` | ISO datetimes | `date` (`createdAt`, first 10 chars) |
| `seoJdUrl` | public JD page on foundit.in | `url` (preferred) |
| `jdUrl` | alternate JD link | fallback `url` |
| `redirectUrl` | external apply destination (employer ATS) | recorded in detail notes |
| `minimumExperience.years`, `maximumExperience.years` | range | detail.experience ("2-5 Yrs") |
| `minimumSalary`, `maximumSalary`, `currencyCode` | range | (unused in card output) |
| `skills` / `skillsWithSynonyms` | arrays | detail.skills |
| `employmentTypes`, `industries` | arrays | detail.employmentType / .industry |

Note: search results do NOT include the description text — fetch `detail`.

## Detail page

```
GET https://www.foundit.in/job-detail/<slug>-<id>     (seoJdUrl from search)
GET https://www.foundit.in/middleware/jobdetail/<id>  (constructed from bare id)
```

The page embeds a JSON-LD block:

```
<script type="application/ld+json">{ "@type": "JobPosting", "name", "description", "employmentType", ... }</script>
```

The CLI extracts that (falling back to `<meta name="description">`). The full
posting body lives in the JSON-LD `description` field as HTML-ish text.

## Quirks

- Cookie bootstrap: GET `/` once, collect set-cookie pairs, send them to every
  middleware call. Cookies are cached 15 minutes in-process.
- The homepage itself 403s while the block is active — treat any 403 as
  "back off several minutes", never as portal breakage.
- Some postings are syndicated from employer ATSs (`redirectUrl` to
  career.infosys.com etc.); their foundit JD page may still carry the full text.
