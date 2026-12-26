"""Infer likely technical pain points for a target company from its profile.

We cannot know a company's true internal pains, so this module produces a
*plausibility-scored* set of pain points based on the public one_liner /
long_description / industries / tags, plus which Ktrix services map to each
pain point. The mail draft generator then picks the strongest ones and frames
them as hypotheses ("If you're spending time on X, ...") rather than assumptions.
"""

from __future__ import annotations

import logging
import re
from typing import Any

log = logging.getLogger("pain_points")

# Keywords -> (pain point text, service mapping)
_PATTERNS: list[tuple[list[str], str, list[str]]] = [
    (["ai", "ml", "machine learning", "generative", "llm", "gpt", "agent",
      "computer vision", "nlp", "artificial intelligence", "rag", "copilot",
      "model", "fine-tun", "inference", "vision"],
     "Scaling and productizing AI/ML features reliably (latency, cost, hallucination control, eval, observability) while you focus on the product.",
     ["AI / ML & generative-AI development"]),
    (["api", "developer tool", "sdk", "integration", "open source", "infrastructure",
      "platform", "devtool", "dev tools", "backend", "saas", "b2b"],
     "Rapidly expanding API surface, integrations and backend reliability as usage grows.",
     ["Full-stack software development", "Dedicated offshore dev teams"]),
    (["automation", "workflow", "workflow", "robotic", "rpa", "process",
      "ops", "operational", "back office", "data pipeline", "etl", "integration as a service"],
     "Automating repetitive operational workflows and data pipelines that don't scale with headcount.",
     ["Business process & workflow automation"]),
    (["data", "analytics", "dashboard", "reporting", "database", "warehouse",
      "insights", "sql", "big data"],
     "Building and maintaining data ingestion, warehousing and reporting under tight deadlines.",
     ["Full-stack software development", "AI / ML & generative-AI development"]),
    (["fintech", "payments", "banking", "lending", "crypto", "blockchain"],
     "Shipping secure, compliant financial features fast while keeping engineering cost down.",
     ["Full-stack software development", "Dedicated offshore dev teams"]),
    (["healthcare", "health", "medical", "clinical", "bio", "biotech", "life science"],
     "Delivering compliant, reliable software while integrating with complex healthcare systems.",
     ["Full-stack software development", "Business process & workflow automation"]),
    (["ecommerce", "e-commerce", "marketplace", "retail", "consumer", "shop",
      "saas for consumers", "cpg"],
     "Scaling a consumer product with fast feature velocity and cost-efficient engineering.",
     ["Dedicated offshore dev teams", "Full-stack software development"]),
    (["security", "cyber", "identity", "compliance", "authentication", "privacy", "zero trust"],
     "Building and hardening security, identity and compliance features under strict requirements.",
     ["Full-stack software development", "Business process & workflow automation"]),
    (["legal", "hr", "hiring", "recruiting", "talent", "people", "crm", "sales",
      "productivity", "collaboration", "communication", "notion", "work"],
     "Rolling out product features and customer-facing integrations with a small founding team.",
     ["Full-stack software development", "Dedicated offshore dev teams"]),
    (["robot", "hardware", "iot", "edge", "embedded", "devices", "sensor",
      "physical", "manufacturing", "supply chain", "logistics", "autonomous vehicle"],
     "Bridging hardware/edge systems with cloud software and data pipelines.",
     ["Full-stack software development", "AI / ML & generative-AI development"]),
]

# Pain points we can pitch generically regardless of industry (always offered).
_GENERIC = [
    ("Finding and retaining senior engineering/AI talent while keeping burn low.",
     ["Dedicated offshore dev teams"]),
    ("Fast feature velocity under tight product / launch timelines.",
     ["Dedicated offshore dev teams", "Full-stack software development"]),
    ("Controlling development cost and scaling engineering capacity on demand.",
     ["Dedicated offshore dev teams"]),
]

_SERVICE_HINTS = {
    "Full-stack software development": [],
    "AI / ML & generative-AI development": [],
    "Business process & workflow automation": [],
    "Dedicated offshore dev teams (hiring + management handled by us)": [],
}


def _norm(s: str) -> str:
    return s.lower()


def analyze(company: dict[str, Any], services: list[str]) -> list[dict]:
    """Return an ordered list of pain-point dicts with a confidence score (0-1).

    Each dict: {pain, services: [...], confidence, generic(bool)}
    """
    haystack = " ".join(
        filter(None, [
            company.get("one_liner"),
            company.get("long_description"),
            " ".join(company.get("industries") or []),
            " ".join(company.get("tags") or []),
            company.get("subindustry") or "",
        ])
    ).lower()

    matched: list[dict] = []
    for keywords, pain, svc in _PATTERNS:
        hits = sum(1 for kw in keywords if kw in haystack)
        if hits:
            confidence = min(0.95, 0.55 + 0.08 * hits)
            matched.append({
                "pain": pain,
                "services": list(svc),
                "confidence": round(confidence, 2),
                "generic": False,
            })

    # Merge generic pitchers that are always reasonable for a small startup.
    for pain, svc in _GENERIC:
        matched.append({
            "pain": pain,
            "services": list(svc),
            "confidence": 0.7,
            "generic": True,
        })

    # Normalize the short service labels from the pattern table onto the actual
    # services configured in config.json (which may have longer, parenthetical
    # labels). Match by shared prefix / keyword so "AI / ML & ..." maps to
    # "AI / ML & generative-AI development (agents, RAG, LLM integrations)".
    def normalize(short: str) -> list[str]:
        out = []
        for real in services:
            real_low = real.lower()
            short_low = short.lower()
            if short_low in real_low or real_low.split("(")[0].strip() == short_low.split("(")[0].strip() or \
               short_low.split("(")[0].strip() in real_low.split("(")[0].strip():
                out.append(real)
        return out

    for m in matched:
        m["services"] = list(dict.fromkeys(
            s for svc in m["services"] for s in normalize(svc)))

    # De-dup by pain text, keep highest confidence.
    uniq: dict[str, dict] = {}
    for m in matched:
        if m["pain"] not in uniq or m["confidence"] > uniq[m["pain"]]["confidence"]:
            uniq[m["pain"]] = m
    ranked = sorted(uniq.values(), key=lambda m: m["confidence"], reverse=True)
    return ranked[:5]


def best_service_for_pain(pain: dict, services: list[str]) -> str | None:
    for s in pain.get("services", []):
        if s in services:
            return s
    return None


if __name__ == "__main__":  # pragma: no cover
    sample = {
        "name": "Acme AI",
        "one_liner": "AI agents that automate customer support workflows for B2B SaaS",
        "long_description": "We build a platform for AI-powered support automation, integrating with CRMs and ticketing systems.",
        "industries": ["B2B", "Artificial Intelligence"],
        "tags": ["Artificial Intelligence", "SaaS", "API"],
    }
    svcs = ["Full-stack software development", "AI / ML & generative-AI development",
            "Business process & workflow automation", "Dedicated offshore dev teams"]
    for p in analyze(sample, svcs):
        print(p)
