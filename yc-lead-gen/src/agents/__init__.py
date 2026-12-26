"""Agents package for lead-gen.

- email_verifier: discovers REAL decision-maker emails (CEO/CTO/CFO/COO/etc.)
                  from a target's own website and verifies them with an MX check
- need_scanner:   qualifies leads by on-site, self-stated need for the services
- personalizer:   enriches mail drafts with concrete on-site research
- _fetch:         shared robust HTTP fetching (stdlib only)
"""