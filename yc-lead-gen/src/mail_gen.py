"""Generate a personalized cold-outreach email for one target company.

Uses the Ktrix company profile from config.json plus the target's public
profile and the analyzed pain points to draft a short, specific, honest
outreach note. Output is plain text (easy to paste into an email client) plus
a subject line.
"""

from __future__ import annotations

import logging
from typing import Any

from pain_points import analyze

log = logging.getLogger("mail_gen")


def _format_service_short(services: list[str]) -> str:
    if not services:
        return "software & AI"
    if len(services) == 1:
        label = services[0].split("(")[0].strip().rstrip(".")
        return label
    labels = [s.split("(")[0].strip().rstrip(".") for s in services]
    if len(labels) == 1:
        return labels[0]
    return " and ".join([", ".join(labels[:-1]), labels[-1]])


def draft_for_company(company: dict[str, Any], cfg: dict[str, Any]) -> str:
    name = company.get("name", "your company")
    meta = cfg["company"]
    services = meta["services"]

    pains = analyze(company, services)
    top = pains[0] if pains else None

    # Subject line — combine the development/AI-ML angle with the offshore team
    if top:
        svc_label = _format_service_short(top["services"])
    else:
        svc_label = "development & AI/ML"
    low = svc_label.lower()
    if "offshore" in low or "dev team" in low or "managed" in low:
        subject = f"{svc_label} for {name}"
    else:
        subject = f"Offshore dev team for {svc_label} | {name}"
    subject = subject[:90]

    # Opening: reference something specific
    one_liner = company.get("one_liner") or company.get("long_description") or ""
    opening = one_liner.strip()
    if opening:
        opening = opening if len(opening) <= 160 else opening[:157].rstrip() + "..."

    lines: list[str] = []
    lines.append(f"Subject: {subject}")
    lines.append("")
    lines.append(f"Hi {name} team,")
    lines.append("")

    if opening:
        lines.append(
            f"I came across {name} ({opening}) and really like what you're building."
        )
    else:
        lines.append(f"I came across {name} and really like what you're building.")

    lines.append("")

    # Personalization body based on strongest predicted pain
    if top and not top.get("generic"):
        lines.append(
            f"Building in this space, teams typically end up spending a lot of "
            f"engineering time on: {top['pain'].lower()}"
        )
        lines.append("")

    tagline = (meta.get("tagline") or "").strip()
    if tagline:
        if not tagline.endswith((".", "!", "?")):
            tagline += "."
        tagline = tagline[:1].lower() + tagline[1:]
        opener = f"I'm from {meta['name']} — {tagline} We take on development, "
    else:
        opener = f"I'm from {meta['name']}. We take on development, "

    lines.append(
        opener + "AI/ML and automation projects directly, and we can back those "
        "up with a senior, fully-managed offshore engineering team in India as "
        "you scale. We handle hiring, onboarding, retention and day-to-day "
        "management, so you get a dependable delivery partner in 2-4 weeks with "
        "no recruiting overhead."
    )

    lines.append("")
    lines.append("Typical engagement sizes and shapes:")
    for svc in services:
        lines.append(f"  - {svc}")

    lines.append("")
    lines.append(
        f"Bottom line: whether you need a specific project shipped (full-stack "
        f"features, AI agents, RAG/LLM integrations, workflow automation) or a "
        f"dedicated team that scales with your roadmap, founders we work with "
        f"cut development and operational costs by 50-60% versus US/EU rates "
        f"while shipping faster."
    )

    lines.append("")
    lines.append(
        f"Would it be helpful to set up a short call this week to see if there's a "
        f"fit for {name}'s roadmap?"
    )

    lines.append("")
    lines.append("Best regards,")
    lines.append("")
    lines.append(f"{meta['sender_name']}")
    lines.append(f"{meta['name']}")
    lines.append("")
    # Strip scheme and trailing slash for the display URL
    display_url = (meta.get("website") or "").replace("https://", "").replace("http://", "").rstrip("/")
    email = meta.get("contact_email") or ""
    if display_url or email:
        lines.append(f"\U0001f310 {display_url} | \u2709 {email}")
    phone = meta.get("phone") or ""
    if phone:
        lines.append(f"\U0001f4de {phone} | \U0001f4ac WhatsApp")
    if meta.get("address"):
        lines.append("")
        lines.extend(p.strip() for p in str(meta["address"]).splitlines() if p.strip())

    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover
    import json
    import os
    sample = {
        "name": "Acme AI",
        "one_liner": "AI agents that automate customer support workflows for B2B SaaS",
        "long_description": "We build a platform for AI-powered support automation.",
        "industries": ["B2B", "Artificial Intelligence"],
        "tags": ["Artificial Intelligence", "SaaS", "API"],
    }
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    cfg = json.load(open(os.path.join(root, "config.json")))
    print(draft_for_company(sample, cfg))
