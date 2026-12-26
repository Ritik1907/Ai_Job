"""Generic company-source loader and filter.

Replaces the old YC-only fetcher. The pipeline now ingests a *generic* list of
companies from any of:

  - a local JSON file (a list of {name, website, one_liner, ...} objects)
  - a local CSV file (name, website, one_liner, long_description, industries,
    status, team_size, ...)
  - a configurable JSON endpoint (config.json -> source.list_url)

Companies keep the same shape as before (name, website, one_liner,
long_description, industries, tags, status, team_size, ...) so every downstream
stage (pain analysis, mail drafting, agent scanning) is untouched.
"""

from __future__ import annotations

import csv
import json
import logging
import os
import shutil
import sys
import urllib.request
from typing import Any

log = logging.getLogger("companies")

here = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(here)

DEFAULT_CACHE = os.path.join(ROOT, "data", "companies_all.json")
LEGACY_CACHE = os.path.join(ROOT, "data", "yc_companies_all.json")


def _migrate_legacy_cache(cache_path: str) -> bool:
    """Copy the old YC cache into the generic cache path on first run."""
    if os.path.exists(cache_path) or not os.path.exists(LEGACY_CACHE):
        return False
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    shutil.copyfile(LEGACY_CACHE, cache_path)
    log.info("Migrated legacy company cache %s -> %s", LEGACY_CACHE, cache_path)
    return True


def fetch_json(url: str) -> Any:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Ktrix Lead Gen)"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_csv(path: str) -> list[dict]:
    """Read a plain company CSV. Header names may be any of the standard fields
    (name, website, one_liner, long_description, industries, status, ...)."""
    out: list[dict] = []
    with open(path, encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if not row or not (row.get("name") or "").strip():
                continue
            out.append({k: v for k, v in row.items() if v is not None})
    if not out:
        raise ValueError(f"No company rows found in CSV {path} "
                         "(need a 'name' column)")
    return out


def load_companies(cache_path: str = DEFAULT_CACHE, force: bool = False,
                   list_url: str = "", file_path: str = "") -> list[dict]:
    """Return a generic list of company dicts.

    Precedence:
      1. an explicit `file_path` (JSON list or CSV) if given
      2. the local cache (unless `force`), auto-migrating the legacy YC cache
      3. a downloaded JSON endpoint from `list_url` (then cached)
    """
    if file_path:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"--companies-file not found: {file_path}")
        if not os.path.isabs(file_path):
            file_path = os.path.join(ROOT, file_path)
        log.info("Loading companies from local file %s", file_path)
        if file_path.lower().endswith(".csv"):
            return load_csv(file_path)
        with open(file_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, list):
            raise ValueError(f"Expected a JSON list of companies in {file_path}")
        return data

    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    _migrate_legacy_cache(cache_path)

    if not force and os.path.exists(cache_path):
        log.info("Loading cached company list from %s", cache_path)
        with open(cache_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, list):
            return data
        log.warning("Ignoring malformed cache file %s", cache_path)

    if not list_url:
        raise SystemExit(
            "\nNo company source configured.\n"
            "Set 'source.list_url' in config.json, drop a JSON/CSV list into "
            f"{cache_path}, or pass --companies-file <path>.\n"
        )

    log.info("Fetching company list from %s", list_url)
    data = fetch_json(list_url)
    if not isinstance(data, list):
        raise ValueError(f"Unexpected payload from {list_url} "
                         f"(expected list, got {type(data)})")
    with open(cache_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    log.info("Saved %d companies to %s", len(data), cache_path)
    return data


def filter_companies(companies: list[dict], statuses: list[str] | None = None,
                     include: list[str] | None = None,
                     max_count: int | None = None) -> list[dict]:
    """Filter a generic list of companies.

    - `statuses`: only keep rows whose 'status' is in this set (unset/empty
      status values pass through, since arbitrary sources may not ship one).
    - `include`:  only keep rows whose combined text mentions at least one of
      these case-insensitive keywords.
    - `max_count`: cap the result, preferring companies that publish a website
      (needed for on-site verification and need screening).
    """
    statuses = set(statuses or [])
    include = [k.strip().lower() for k in (include or []) if k.strip()]

    result: list[dict] = []
    for c in companies:
        if statuses:
            status = (c.get("status") or "").strip()
            if status and status not in statuses:
                continue
        if include:
            text = " ".join(filter(None, [
                c.get("name"), c.get("one_liner"),
                c.get("long_description", ""),
                " ".join(c.get("industries") or []),
                " ".join(c.get("tags") or []),
            ])).lower()
            if not any(k in text for k in include):
                continue
        result.append(c)

    if max_count and len(result) > max_count:
        result = sorted(result, key=lambda c: 0 if (c.get("website") or "").strip() else 1)
        result = result[:max_count]
    return result


def source_label(cache_path: str, list_url: str = "", file_path: str = "") -> str:
    """Short human label describing where the company list came from."""
    if file_path:
        return os.path.basename(file_path)
    if list_url:
        return list_url
    return os.path.relpath(cache_path, ROOT)


def main() -> None:  # pragma: no cover
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    companies = load_companies()
    print(f"Total companies available: {len(companies)}")


if __name__ == "__main__":
    main()