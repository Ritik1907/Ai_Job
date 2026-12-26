# shine.com URL & Endpoint Reference

Recorded during portal registration (2026-08-23). Update this file when shine
changes its markup — the CLI parsers anchor to exactly these paths.

## Access

- robots.txt (`https://www.shine.com/robots.txt`): `User-agent: *` disallows
  `/myshine/`, `/api/*`, `/job-search/simple/`, `/jobs/jobs/`, and a few
  others. The SEO pages this CLI reads (`/job-search/<query>-jobs...` and
  `/jobs/<slug>`) are **allowed**. The JSON API behind the site is explicitly
  disallowed — do not use it.
- No auth, no bot wall observed with an honest tool UA (as of registration).

## Search endpoint

```
GET https://www.shine.com/job-search[/<query-slug>-jobs][/in-<city-slug>][?page=N]
```

| Segment | Meaning |
|---|---|
| `<query-slug>-jobs` | keyword slug; omit for browse-all |
| `/in-<city-slug>` | city filter (e.g. `in-bengaluru`) |
| `?page=N` | 1-indexed pagination, 20 results/page |

Response is a Next.js SSR page. Data lives in:

```
<script id="__NEXT_DATA__" type="application/json">
props.pageProps.initialState.jsrp.searchresult.data.results[]
```

Useful sibling fields on `.data`: `count`, `num_pages`, `page`, `facets`.

### Result field map (`results[]`)

| Shine field | Meaning | Contract field |
|---|---|---|
| `id` | numeric posting id | `id` |
| `jJT` | title | `title` |
| `jCName` | company name | `company` |
| `jLoc` | array of city strings | `location` (joined) |
| `jPDate` | ISO posted datetime | `date` (first 10 chars) |
| `jExpDate` | expiry datetime | (detail only, unused) |
| `jExp` | experience text ("3 to 6 Yrs") | detail.experience |
| `jSal` | salary text ("Rs 10 - 16 Lakh/Yr") | detail.salary |
| `jInd` | industry | detail.industry |
| `jKwd` / `jKwds` | skills/keywords | detail.skills |
| `jJD` | description (snippet in search, full in detail) | detail.description |
| `jET` / `jEType` | employment type | detail.employmentType |
| `jSlug` | `<job-slug>/<company-slug>/<id>` | builds `url` |

## Detail endpoint

```
GET https://www.shine.com/jobs/<jSlug>
```

(jSlug = the full three-segment path, e.g.
`python-software-engineer-cloud-and-generative-ai/algorithm-health-limited/19426568`)

Data lives at:

```
<script id="__NEXT_DATA__" type="application/json">
props.pageProps.data.results[0]
```

Same field map as search, but `jJD` holds the complete description.

## Quirks

- A bare numeric id does NOT resolve: `/jobs/<id>` and
  `/job-detail/<anything>` both 404. Detail requires the full slug.
- Multi-word query slugs match loosely (OR-ish). "llm-engineer-jobs-in-
  bangalore" returns generic engineer jobs; prefer single-concept queries.
- The site occasionally serves a thin shell page without `__NEXT_DATA__`;
  the parsers return empty results rather than crashing.
