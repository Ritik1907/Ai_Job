---
framework_version: 1.0.0
---

# Interview Preparation Guide

<!-- SETUP: STAR examples are personalized by running /setup based on your actual experience -->

## STAR Format

Structure answers as: **Situation** (context), **Task** (your responsibility), **Action** (what you did), **Result** (outcome).

Keep answers to 1-2 minutes. Be specific. End with what you learned or would do differently.

## Ready-Made STAR Examples

<!-- Populated from Ritik's actual experience (resume + profile). -->

### 1. Enterprise AI Copilot for Field Service (RAG architecture & reliability)
**S:** Field technicians needed reliable answers to maintenance questions scattered across work orders, asset history, manuals, and inspection reports — keyword search couldn't handle natural-language questions, and hallucinated answers would be actively harmful on-site.
**T:** Design and build a RAG-based copilot that gives citation-backed, auditable answers with field-grade latency and reliability.
**A:** Built a hybrid retrieval pipeline combining semantic search, vector search, and metadata filtering over Azure Blob Storage, PostgreSQL, and PgVector; applied prompt engineering with structured JSON outputs and citation-based responses to control hallucination; exposed it through conversational FastAPI + Azure OpenAI APIs optimized for latency.
**R:** Production copilot that answers technician questions with auditable, source-cited responses instead of free-form generation.
**Use for:** "Tell me about a complex system you built", "How do you handle LLM reliability?", "Describe your RAG experience"

### 2. LLM Evaluation Across 8 Providers (LLMOps / evaluation discipline)
**S:** The team needed to choose models for production RAG workloads among GPT-4, Claude, Gemini, DeepSeek, and others, but vendor claims didn't reflect actual performance on our workloads.
**T:** Build a systematic evaluation process to guide model selection before every model change.
**A:** Ran structured evaluations across 8 providers scoring accuracy, latency, cost, and hallucination rate; made the results the gating criterion for production model changes.
**R:** Model selection became evidence-driven rather than hype-driven; every model change is now backed by measured trade-offs.
**Use for:** "How do you evaluate models?", "Tell me about a data-driven decision you made"

### 3. Four-Agent Pipeline on Google ADK + A2A (multi-agent orchestration)
**S:** Content automation required multiple specialized capabilities (research, validation, content building) that a single monolithic prompt handled poorly.
**T:** Implement a distributed multi-agent system that could run autonomously while maintaining output quality.
**A:** Built a four-agent pipeline (Researcher, Validator, Content Builder, Orchestrator) using Google ADK and the A2A protocol for agent communication, with Pydantic-based quality gates and iterative validation loops, deployed on Google Cloud Run.
**R:** Working distributed agentic platform where each stage validates the previous one — quality enforced by construction rather than post-hoc review.
**Use for:** "Describe a distributed system you designed", "What's your experience with agentic AI?"

### 4. MCP Server for Dynamics 365 (cross-stack integration)
**S:** Users needed to interact with Microsoft Dynamics 365 work orders in natural language, but there was no bridge between LLM agents and the enterprise CRM entities.
**T:** Build an MCP server translating natural-language work-order requests into valid Dynamics 365 operations.
**A:** Wrote it in C#/.NET 8 (outside my primary Python stack), added Azure AD authentication, Redis caching for performance, and a human-in-the-loop approval step so destructive actions require confirmation.
**R:** Production MCP server letting agents act safely on Dynamics 365 data — auth, caching, and human oversight designed in from the start.
**Use for:** "Tell me about learning a new technology quickly", "How do you design for safety in AI systems?"

### 5. Elsevier Publication at NITK (research rigor)
**S:** IoT supply chains need authentication that survives quantum-era threats; this was an open research problem at NIT Surathkal.
**T:** Contribute original research integrating Quantum Key Distribution with blockchain for IoT device authentication.
**A:** Designed the QKD-blockchain integrated system under Dr. Kiran M., iterated through experimental validation, and wrote up the findings to peer-review standard.
**R:** Peer-reviewed publication in an Elsevier IoT journal.
**Use for:** "Tell me about your research experience", "How do you approach unfamiliar hard problems?"

### 6. Founding GDSC Lead (leadership & initiative)
**S:** Srinivas Institute of Technology had no Google Developer Student Club when I saw peers lacking structured opportunities to build together.
**T:** Found and lead the club as its inaugural lead for 2023-24.
**A:** Founded GDSC SIT, recruited members, organized workshops and events (including hackathon preparation that fed into our GFG South India finalist result).
**R:** An active developer community that outlived my tenure, plus hands-on leadership experience organizing people around building things.
**Use for:** "Tell me about your leadership experience", "Give an example of taking initiative"

## Common Tough Questions

### "Why are you looking to move from your current role?"
> [PREPARE YOUR ANSWER - Ritik is currently employed at EGDK India (EG A/S), Mangalore. Frame it forward-looking: seeking deeper GenAI/agentic scope, Bangalore's AI ecosystem, larger-scale production systems. No negativity about the current employer.]

### "You don't have [specific skill/experience]."
> [PREPARE YOUR ANSWER - acknowledge the gap, bridge to adjacent experience, show willingness to learn]

### "Where do you see yourself in 5 years?"
> [PREPARE YOUR ANSWER - show ambition aligned with the role's growth path]

### "What's your biggest weakness?"
> [PREPARE YOUR ANSWER - genuine weakness with concrete mitigation strategy]

### "Why this company specifically?"
> Customize per company. Must reference: specific projects, company values, market position, or team structure. Never give a generic answer.

## Questions You Should Ask Interviewers

### About the Role
- "What does a typical week look like in this role?"
- "What would success look like in the first 6 months?"
- "What's the biggest challenge the team is facing right now?"

### About the Team
- "How big is the team, and how do you divide work?"
- "What does the development/project lifecycle look like, from idea to production?"
- "How do you onboard new team members?"

### About Tech & Growth
- "What's your current tech stack for [relevant area]?"
- "Is there room to grow into more architectural or strategic decisions?"
- "How does the team stay current with new tools and methods?"

### About Culture (use these to prevent disappointment)
- "How would you describe the team culture?"
- "What does professional development look like here?"
- "Is there flexibility for remote/hybrid work?"
- "What's the balance between development/new projects and maintenance work?"
- "How would you describe the leadership style in this team?"
- "What do people who thrive here have in common?"

## Phone/Video Interview Tips
- Have STAR examples written out (use this file)
- Keep a glass of water nearby
- Smile when speaking (it changes your tone)
- Ask for clarification if a question is vague
- It's OK to take 5 seconds to think before answering
- End with: "Is there anything else you'd like to know about my background?"

## After the Application (Best Practice)

### Follow-Up Etiquette
- **Don't call to "stand out"** or to learn more about the role post-submission - this risks a negative impression
- If the employer specified a timeline, respect it and wait
- If no timeline was given and significant time has passed (2+ weeks), a brief call to ask about status is acceptable
- If you have genuinely new, relevant information to share, a short follow-up is fine

### Thank-You Notes
- When you receive any update (interview invitation, rejection, or status update), send a brief thank-you message
- Express appreciation for their time and the process
- Keep it short (2-3 sentences)

## Roleplay Guidelines
When the user asks for interview practice:
1. Ask which role/company to simulate
2. Start with easy warm-up questions ("Tell me about yourself")
3. Progress to role-specific technical questions
4. Include 1-2 behavioral questions using the competencies from the job posting
5. End with a tough question or curveball
6. After each answer, give brief feedback: what worked, what to sharpen
7. Suggest which STAR example would work best for each question
