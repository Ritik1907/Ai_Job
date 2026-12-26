# Search Queries for Job Scraper

<!-- Customized for Ritik Ranjan — Bangalore, India market -->

## Installed portal CLIs (primary for `/scrape`)

`/scrape` discovers every portal skill under `.agents/skills/*/SKILL.md` and runs its CLI first. The shipped country-agnostic CLIs `linkedin-search` (use `-l "Bengaluru, Karnataka, India"`) and `freehire-search` (use `--region`/`--remote` facets) cover LinkedIn and freehire.me directly.

India-market CLIs added via `/add-portal` (2026-08):
- **`shine-search`** — shine.com; use `-q "<keywords>" -l "<city>"`. Single-concept queries match best ("generative ai", "llm", "python").
- **`foundit-search`** — foundit.in (ex-Monster India); use `-q "<keywords>"`, optional `-l "<city>"` client-side filter. Rate-limit aware: keep to a few searches per run.

Portals that are **bot-walled and have no CLI** (do not attempt direct fetches; WebSearch fallback only):
- naukri.com — jobapi returns `recaptcha required`; Instahyre — Cloudflare challenge; Hirist — auth-walled API; TimesJobs — undocumented SPA API; Cutshort — public API is employer-side only, job-detail pages robots-blocked.

The `site:` query templates in this file are the **WebSearch fallback** — for portals without a working CLI, company career pages, or when a CLI fails.

**Language scope:** All target postings are in English; queries are written in English only (per the Languages table in CLAUDE.md). No Hindi-language job boards are targeted for this profile.

## Search Sites

Primary (India market):
- **naukri.com** - India's largest general job board (WebSearch fallback: `site:naukri.com`)
- **linkedin.com/jobs** - filter: India / Bengaluru; also covered by `linkedin-search` CLI
- **instahyre.com** - tech product companies, strong for AI/backend roles
- **cutshort.io** - AI-first startups and product companies

Secondary (optional):
- **wellfound.com** - startup roles (Bangalore is a top market there)
- **hirist.tech** - tech-only board (iimjobs network)
- **foundit.in** - general board (formerly Monster India)
- Company career pages via Google (`site:` filters) for known GenAI employers

## Query Categories

Queries are grouped by priority. Combine each query with location terms (Bangalore/Bengaluru, Karnataka, India, Remote - India) where the site supports it. Note: Bangalore is also spelled "Bengaluru" — run both spellings on boards that don't normalize them.

**Organize by function, not job title.** List several plausible job titles as query variants within each category rather than betting a tier on one exact title string.

### Priority 1: Applied AI / Generative AI Engineer

These match your strongest and most desired career direction.

```
site:naukri.com "Generative AI Engineer" Bengaluru
site:naukri.com "Applied AI Engineer" Bengaluru
site:naukri.com "LLM Engineer" OR "GenAI Developer" Bengaluru
site:linkedin.com/jobs "Generative AI Engineer" India
site:instahyre.com "AI Engineer" "generative"
site:cutshort.io "LLM" OR "GenAI" engineer
```

### Priority 2: Agentic AI / RAG domain expertise

These match your domain expertise.

```
site:naukri.com "RAG" OR "retrieval augmented" Bengaluru OR Remote
site:naukri.com "agentic AI" OR "multi-agent" India
site:linkedin.com/jobs "agentic" "LangChain" Bengaluru India
site:instahyre.com LangChain LangGraph RAG
site:wellfound.com "agentic AI" Bengaluru
```

### Priority 3: Adjacent roles (ML Engineer, AI Platform)

Adjacent roles you could pivot into.

```
site:naukri.com "Machine Learning Engineer" LLM Bengaluru
site:naukri.com "MLOps" OR "LLMOps" GenAI Bengaluru
site:linkedin.com/jobs "Machine Learning Engineer" "large language models" Bengaluru
site:hirist.tech "AI Engineer" LLM
```

### Priority 4: Broader Technical

Wider net for general technical roles where your AI depth is the differentiator.

```
site:naukri.com Python developer FastAPI AI Bengaluru
site:linkedin.com/jobs "Python developer" "Azure OpenAI" Bengaluru
site:naukri.com "backend engineer" GenAI OR LLM Bengaluru
site:naukri.com "software engineer" "AI" GCC Bengaluru
```

## Location Filter

When evaluating results, verify the job location fits your constraints (Bangalore preferred; see CLAUDE.md Identity):
- **Bangalore/Bengaluru** (all areas — Hebbal, Whitefield, Koramangala, Indiranagar, Electronic City, Sarjapur, Manyata; commute across city accepted for hybrid setups like 3 days/week office)
- **Remote — India** (any state)
- **Mangalore** (acceptable — current city of employment)
- Hyderabad/Pune (borderline — relocation only for exceptional roles)
- On-site-only other cities (too far by default)

## Language Filter

Your working languages and levels are in CLAUDE.md's Languages table. When filtering scraped results, apply `04-job-evaluation.md`'s Language Gate: a posting requiring a language you haven't declared at all is excluded; a posting requiring a higher level than you declared in a language you do work in is not excluded, flag it clearly instead (see `job-scraper/SKILL.md`'s Step 3 "Quick Fit Assessment" for how the flag surfaces in `/scrape` output).

For the India market this rarely triggers: nearly all professional postings are in English. Watch for postings requiring fluency in additional regional languages (e.g., "Kannada speakers preferred") — treat as a flag, not auto-reject, unless listed as mandatory.

## Date Filter

Only include jobs posted within the last 14 days, or with an application deadline that has not yet passed. If a posting date cannot be determined, include it but flag as "date unknown".

## Adapting Queries

If the user specifies a focus area, select queries from the matching category and also generate 2-3 custom queries for that focus. For example:
- "/scrape [focus_area]" -> relevant category queries + custom focus-specific queries
