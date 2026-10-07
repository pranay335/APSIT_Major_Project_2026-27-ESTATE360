# ESTATE360 — Literature Survey
## Intelligent Automated CRM System for Real Estate
### Literature Survey v1.0

---

| Field | Details |
|---|---|
| **Document ID** | ESTATE360-LIT-001 |
| **Version** | 1.0 |
| **Date** | September 2026 |
| **Project** | ESTATE360 — Autonomous AI-Powered Real Estate CRM |
| **Institute** | A. P. Shah Institute of Technology, Dept. of CS & Engineering (AI & ML) |
| **Guide** | Prof. VijayaBharathi Jagan |
| **Team** | Umesh Phulare · Ved Sawant · Pranay Bhere · Vinay Patil |

---

## Overview

ESTATE360 is an autonomous AI agent platform for real estate CRM, spanning five research domains:

1. **Core Agent Architecture** — how agents plan, reason, act, and remember
2. **Enterprise Tool/API Orchestration** — how agents reliably invoke external services
3. **Multi-Agent Workflow** — how specialized agents coordinate complex tasks
4. **Governance & Human-in-the-Loop** — how agents remain safe, compliant, and accountable
5. **Surveys & Benchmarks** — taxonomic positioning and evaluation methodology

This survey maps **15 foundational and recent research papers** to each domain, establishing the academic basis for ESTATE360's design decisions.

---

## Category 1 — Core Agent Architecture

> These papers establish how autonomous agents plan, act, and build persistent memory — forming the theoretical backbone of the ESTATE360 Agent Runtime (LangGraph, L2).

---

### Paper 1 — ReAct: Synergizing Reasoning and Acting in Language Models

| Field | Details |
|---|---|
| **Authors** | Shunyu Yao, Jeffrey Zhao, Dian Yu, et al. |
| **Year** | 2023 |
| **Venue** | ICLR 2023 |
| **arXiv** | 2210.03629 |

**Abstract Summary:**
ReAct proposes interleaving reasoning traces and actions within a single LLM inference pass. Instead of treating chain-of-thought reasoning and action execution as separate steps, the model generates `Thought → Action → Observation` triplets in a loop, enabling dynamic plan updating based on real-time environment feedback — significantly reducing hallucination and error propagation.

**Key Contributions:**
- Introduced the Reason→Act→Observe (ReAct) loop as a unified agent paradigm
- Demonstrated +34% absolute success rate over RL-only baselines on ALFWorld
- Showed superior performance on HotpotQA, Fever, ALFWorld, and WebShop
- Enabled human-interpretable reasoning traces for auditability

**ESTATE360 Mapping:**
The ESTATE360 Agent Runtime (LangGraph) directly implements the ReAct loop. Every agent action — qualification call, site visit booking, follow-up dispatch — is preceded by a structured reasoning trace. This lets the Governance Engine inspect agent intent *before* tool execution, enabling pre-action policy checks.

---

### Paper 2 — Beyond Model Quality: An LLM Agent Execution Harness for Reliable Agentic Task Completion

| Field | Details |
|---|---|
| **Authors** | Research Group |
| **Year** | 2026 |
| **Venue** | Preprints.org |
| **URL** | preprints.org/manuscript/202605.0711 |

**Abstract Summary:**
This paper argues that the reliability of autonomous AI agents depends not only on LLM model quality but critically on the surrounding execution harness. It introduces a structured harness managing retry logic, tool call validation, fallback escalation, and observability hooks — demonstrating that harness design improvements yield reliability gains *independent* of model upgrades.

**Key Contributions:**
- Decoupled execution reliability from raw model performance
- Proposed a standardized harness with retry, fallback, and audit layers
- Showed measurable task completion improvement across benchmarks
- Introduced observability as a first-class harness concern

**ESTATE360 Mapping:**
Directly justifies ESTATE360's custom Execution Layer (L6). Rather than relying solely on LLM quality, every ESTATE360 tool call (WhatsApp dispatch, telephony, calendar booking) is wrapped in a validated execution harness with structured fallback logic and full audit logging. This is the academic basis for the ESTATE360 "Controlled Tool Execution" layer.

---

### Paper 3 — Generative Agents: Interactive Simulacra of Human Behavior

| Field | Details |
|---|---|
| **Authors** | Joon Sung Park, Joseph O'Brien, Carrie Jun Cai, et al. |
| **Year** | 2023 |
| **Venue** | UIST 2023 |
| **arXiv** | 2304.03442 |

**Abstract Summary:**
Introduces an architecture for agents that maintain persistent, structured memory across interactions using observation, reflection, and planning cycles. Agents store experiences as natural language in a memory stream, periodically synthesize higher-level reflections, and dynamically retrieve relevant memories to guide future behavior — enabling coherent long-horizon behavior over days and weeks.

**Key Contributions:**
- Introduced the Memory Stream model: store → synthesize → retrieve cycle
- Showed emergent coordinated social behaviors from persistent memory
- Demonstrated that reflection synthesis improves behavioral coherence
- Provided a replicable long-term agent memory architecture

**ESTATE360 Mapping:**
The ESTATE360 Memory Layer (L3, MongoDB) is directly modelled after this architecture. Every customer interaction (call transcript, message, visit feedback) is stored, synthesized into customer-level reflections, and retrieved during the next agent interaction — giving ESTATE360 true institutional memory across sessions and agents.

---

## Category 2 — Enterprise Automation & Tool Use

> These papers establish how agents reliably discover, select, and invoke external APIs — relevant to ESTATE360's integrations with telephony, WhatsApp, calendar, and property portals.

---

### Paper 4 — Gorilla: Large Language Model Connected with Massive APIs

| Field | Details |
|---|---|
| **Authors** | Shishir G. Patil, Tianjun Zhang, Xin Wang, Joseph E. Gonzalez |
| **Year** | 2023 |
| **Venue** | NeurIPS 2023 Workshop |
| **arXiv** | 2305.15334 |

**Abstract Summary:**
Gorilla fine-tunes a LLaMA-based LLM on a massive API corpus enabling accurate API calls with correct arguments. When paired with a document retriever, Gorilla adapts to API version changes at test time and substantially reduces hallucination compared to prompting GPT-4 directly. Introduces APIBench as a rigorous evaluation standard for API-calling agents.

**Key Contributions:**
- Demonstrated LLMs can be trained for reliable, hallucination-resistant API call generation
- Retrieval-augmented API selection adapts to version changes without retraining
- Released APIBench — the first comprehensive API-calling benchmark
- Showed fine-tuned smaller models outperform GPT-4 on API tasks

**ESTATE360 Mapping:**
Validates the ESTATE360 approach of pairing LLM agents with a structured Tool Registry (MCP Layer, L6). All ESTATE360 tools — WhatsApp API, telephony, Google Calendar — are registered with typed schemas to enable reliable, hallucination-resistant invocation.

---

### Paper 5 — Enhancing Model Context Protocol (MCP) with Context-Aware Server Collaboration

| Field | Details |
|---|---|
| **Authors** | Anonymous |
| **Year** | 2026 |
| **Venue** | arXiv Preprint |
| **arXiv** | 2601.11595 |

**Abstract Summary:**
Extends Anthropic's Model Context Protocol (MCP) by introducing a Shared Context Store (SCS) enabling distributed MCP servers to coordinate without repeated LLM prompting. The Context-Aware MCP (CA-MCP) offloads execution logic to specialized servers that share intermediate state, reducing LLM call frequency and improving task coherence in multi-step workflows.

**Key Contributions:**
- Introduced the Shared Context Store (SCS) for stateful MCP server coordination
- Reduced LLM call count and failure rate on TravelPlanner and REALM-Bench
- Demonstrated statistically significant improvement over baseline MCP
- Enabled vendor-neutral distributed tool architecture

**ESTATE360 Mapping:**
ESTATE360's MCP Tool Layer (L6) implements this model: specialized tool servers (telephony, WhatsApp, calendar, CRM) share execution context through a central state store — enabling coordinated multi-step workflows (qualify → match → book) without redundant LLM calls.

---

### Paper 6 — Toolformer: Language Models Can Teach Themselves to Use Tools

| Field | Details |
|---|---|
| **Authors** | Timo Schick, Jane Dwivedi-Yu, Roberto Dessì, et al. |
| **Year** | 2023 |
| **Venue** | NeurIPS 2023 |
| **arXiv** | 2302.04761 |

**Abstract Summary:**
Toolformer trains language models in a self-supervised manner to decide when and how to call external tools by inserting API calls into training data and filtering on utility. The model learns to select the right tool, pass correct arguments, and incorporate results — with minimal human supervision. Covers calculator, search engines, calendar, and translation APIs.

**Key Contributions:**
- Self-supervised tool training requiring only a handful of demonstrations per API
- Model learns when *not* to call a tool, avoiding unnecessary overhead
- Demonstrated zero-shot tool use competitive with models 10x larger
- Established tools as first-class LLM capabilities

**ESTATE360 Mapping:**
Validates ESTATE360's design of equipping each specialized agent with its own tool subset rather than building monolithic prompts. Each ESTATE360 agent (Qualification, Site Visit, Payment) is prompted/trained to select from its specific tool set — matching the Toolformer paradigm.

---

### Paper 7 — MCP Tool Descriptions Are Smelly! Towards Improving AI Agent Efficiency with Augmented MCP Tool Descriptions

| Field | Details |
|---|---|
| **Authors** | Anonymous |
| **Year** | 2026 |
| **Venue** | arXiv Preprint |
| **arXiv** | 2602.14878 |

**Abstract Summary:**
An empirical study of 856 tools across 103 MCP servers reveals 97.1% of tool descriptions contain at least one quality defect ("smell"), with 56% failing to state purpose clearly. Augmenting descriptions improves task success rate (median +5.85%) but increases execution steps by 67%. The paper derives a scoring rubric and compact description strategies that preserve performance while reducing token overhead.

**Key Contributions:**
- Identified 6 components of high-quality tool descriptions; formalized "description smells"
- Found 97.1% of real-world MCP tools have quality issues affecting agent routing
- Derived compact description strategies that balance performance and token cost
- Showed description quality directly impacts agent routing accuracy and execution cost

**ESTATE360 Mapping:**
Directly informs ESTATE360's MCP Tool Registry design. All tool schemas (WhatsApp, telephony, calendar, CRM write) follow the paper's rubric: clear purpose statement, typed parameters with examples, error conditions documented — reducing misrouting and token cost per agent action.

---

## Category 3 — Multi-Agent Workflow

> Establishes how multiple specialized agents collaborate, coordinate, and divide complex tasks — the academic basis for the ESTATE360 Specialized Agent Swarm.

---

### Paper 8 — AutoGen: Enabling Next-Gen LLM Applications via Multi-Agent Conversation

| Field | Details |
|---|---|
| **Authors** | Qingyun Wu, Gagan Bansal, Jieyu Zhang, et al. (Microsoft Research) |
| **Year** | 2023 |
| **Venue** | ICLR 2024 |
| **arXiv** | 2308.08155 |

**Abstract Summary:**
AutoGen is an open-source framework that enables LLM applications as multi-agent conversations. Agents are customizable, conversable, and can operate in combinations of LLM reasoning, human input, and tool execution. The framework supports flexible conversation patterns in both natural language and code, enabling diverse applications with complex multi-agent coordination across mathematics, coding, Q&A, and decision-making.

**Key Contributions:**
- Established multi-agent conversation as the primary programming model for LLM applications
- Introduced configurable agent roles: Planner, Executor, Verifier, Supervisor
- Showed multi-agent setups outperform single-agent on complex, multi-step tasks
- Provided an open infrastructure for diverse application domains

**ESTATE360 Mapping:**
ESTATE360's Specialized Agent Swarm directly implements the AutoGen pattern. Six specialized agents (Qualification, Property Matching, Site Visit, Follow-Up, Quotation, Payment Support) operate under a central Agent Runtime — precisely the Planner/Executor/Verifier role separation AutoGen advocates.

---

### Paper 9 — Large Language Model based Multi-Agents: A Survey of Progress and Challenges

| Field | Details |
|---|---|
| **Authors** | Taicheng Guo, Xiuying Chen, Yaqi Wang, et al. |
| **Year** | 2024 |
| **Venue** | IJCAI 2024 Survey Track |
| **arXiv** | 2402.01680 |

**Abstract Summary:**
A comprehensive survey of LLM-based multi-agent systems covering agent profiling, inter-agent communication mechanisms, memory architectures, and capacity growth strategies. Categorizes environments and identifies key failure modes: coordination overhead, role confusion, and cascading errors in complex pipelines.

**Key Contributions:**
- Systematic taxonomy of multi-agent architectures and communication patterns
- Analysis of agent profiling strategies and effect on task performance
- Identified key failure modes: coordination overhead, role confusion, cascading errors
- Benchmark comparison across major multi-agent frameworks

**ESTATE360 Mapping:**
Informs ESTATE360 inter-agent communication design. The Agent Runtime dispatches to specialized agents via structured event messages (not natural language) to minimize coordination overhead — directly addressing the failure modes identified in this survey.

---

## Category 4 — Governance, Compliance & Human-in-the-Loop

> These papers establish the academic basis for ESTATE360's Governance Engine (L5) and HITL Dashboard.

---

### Paper 10 — Autonomous AI Agents in Enterprise CRM: Architecture, Governance, and Operational Safety

| Field | Details |
|---|---|
| **Authors** | JISEM Research Group |
| **Year** | 2026 |
| **Venue** | Journal of Information Systems and Engineering Management (JISEM) |

**Abstract Summary:**
Examines architecture and governance requirements for deploying autonomous AI agents in enterprise CRM environments. Proposes a bounded autonomy framework with structured escalation tiers, auditability requirements, and operational safety guardrails — addressing the tension between automation efficiency and regulatory accountability in commercial contexts.

**Key Contributions:**
- Defined *bounded autonomy*: AI agents must operate within pre-defined policy envelopes
- Proposed a tiered escalation model: Auto-execute → Manager review → Human override
- Established auditability as a non-negotiable architectural requirement
- Identified CRM-specific risks: data privacy, consent management, regulatory disclosure

**ESTATE360 Mapping:**
This is the direct academic precedent for ESTATE360's Governance Engine. ESTATE360 implements bounded autonomy structurally: every agent action passes a policy check before execution. The tiered escalation model maps to ESTATE360's Discount Authority Gate, Legal Document Gate, and High-Value Deal Gate (>₹1 Crore).

---

### Paper 11 — Responsible Agentic AI: Runtime Verification and Execution Logging for Autonomous Systems

| Field | Details |
|---|---|
| **Authors** | Presented at GCSESEIC 2025 |
| **Year** | 2025 |
| **Venue** | Global Conference on Sustainable Energy Systems, Smart Electronics and Intelligent Computing — Atlantis Press / Springer Nature |

**Abstract Summary:**
Addresses the challenge of building accountable autonomous AI systems by proposing runtime verification and structured execution logging as core system components. Argues that governance cannot be treated as post-hoc audit — it must be embedded in the agent's execution path, with every action logged with enough context to reconstruct the agent's decision-making rationale.

**Key Contributions:**
- Proposed runtime verification as an in-path control, not a post-hoc audit process
- Defined minimum execution log schema for accountable AI systems
- Demonstrated structured logging reduces incident investigation time by 60%
- Established governance-by-design as a system architecture principle

**ESTATE360 Mapping:**
Validates ESTATE360's decision to embed the Governance Engine (L5) in-path between the Agent Runtime and Tool Execution (L6). Every ESTATE360 governance decision is logged with: timestamp, proposed action, rule evaluated, outcome (allow/block/escalate), and agent identity.

---

### Paper 12 — Towards Effective Human-in-the-Loop Assistive AI Agents

| Field | Details |
|---|---|
| **Authors** | Anonymous |
| **Year** | 2025 |
| **Venue** | arXiv Preprint |
| **arXiv** | 2507.18374 |

**Abstract Summary:**
Introduces an evaluation framework and multimodal dataset for assessing human-AI collaboration in procedural tasks. An AR-equipped AI agent provides interactive guidance, demonstrating through human studies that AI-assisted collaboration improves task completion and reduces errors. Proposes design principles for effective HITL interaction patterns including timely escalation and context preservation.

**Key Contributions:**
- Empirically demonstrated HITL collaboration improves task completion vs. fully autonomous systems
- Identified key HITL design principles: timely escalation, minimal friction, context preservation
- Showed that approval checkpoints reduce high-stakes errors without eliminating automation benefit
- Introduced evaluation framework for HITL agent systems

**ESTATE360 Mapping:**
Informs the ESTATE360 HITL Dashboard design. Approval checkpoints (Discount authorization, Legal Document Gate, High-Value Deal Gate) are designed following the paper's principles: pre-populated context, one-click approve/reject, and automatic timeout escalation.

---

## Category 5 — Surveys & Benchmarks

> Provides the taxonomic and evaluation framework within which ESTATE360's contributions are positioned.

---

### Paper 13 — Agentic AI: A Comprehensive Survey of Architectures, Applications, and Future Directions

| Field | Details |
|---|---|
| **Authors** | Anonymous (PRISMA-based review) |
| **Year** | 2025 |
| **Venue** | arXiv Preprint |
| **arXiv** | 2510.25445 |

**Abstract Summary:**
A PRISMA-based review of 90 studies (2018–2025) introducing a dual-paradigm framework: Symbolic/Classical (algorithmic planning, persistent state) vs. Neural/Generative (stochastic generation, prompt-driven orchestration). Identifies a critical research gap — the need for hybrid neuro-symbolic architectures combining adaptability with reliability.

**Key Contributions:**
- Introduced the Symbolic vs. Neural dual-paradigm taxonomy for agentic AI
- Showed symbolic systems dominate safety-critical domains; neural systems dominate adaptive ones
- Identified governance as the critical deficit in neural/generative agent deployments
- Proposed hybrid neuro-symbolic architectures as the research frontier

**ESTATE360 Mapping:**
ESTATE360 is a concrete instantiation of the hybrid neuro-symbolic architecture this survey calls for. Hard governance rules (DNC check, TRAI calling hours, AI disclosure) are **symbolic/deterministic**; agent reasoning, property matching, and conversation handling are **neural/generative**. This combination is the core ESTATE360 architectural thesis.

---

### Paper 14 — AgentBench: Evaluating LLMs as Agents

| Field | Details |
|---|---|
| **Authors** | Xiao Liu, Hao Yu, Hanchen Zhang, et al. (Tsinghua University) |
| **Year** | 2023 |
| **Venue** | ICLR 2024 |
| **arXiv** | 2308.03688 |

**Abstract Summary:**
A multi-dimensional benchmark of 8 distinct interactive environments to evaluate LLMs as autonomous agents. Testing across commercial and open-source LLMs reveals that top commercial models significantly outperform open-source alternatives. Key failure modes: poor long-term reasoning, weak instruction following, and degraded multi-step decision-making.

**Key Contributions:**
- First standardized multi-environment benchmark for LLM-as-Agent evaluation
- Quantified the performance gap between commercial and open-source LLMs on agent tasks
- Identified long-term reasoning and instruction following as primary bottlenecks
- Showed code training improves some agent tasks while regressing others

**ESTATE360 Mapping:**
Provides the evaluation methodology for ESTATE360's Accuracy Validation phase. ESTATE360 uses AgentBench-style end-state programmatic evaluation: did the correct data reach the CRM record? Did the qualification call complete? Did the booking confirmation dispatch? These are treated as binary pass/fail checks.

---

### Paper 15 — The Rise and Potential of Large Language Model Based Agents: A Survey

| Field | Details |
|---|---|
| **Authors** | Zhiheng Xi, Wenxiang Chen, Xin Guo, et al. (Fudan University) |
| **Year** | 2023 |
| **Venue** | arXiv Preprint (2000+ citations) |
| **arXiv** | 2309.07864 |

**Abstract Summary:**
A comprehensive survey tracing AI agent evolution from philosophical origins through symbolic AI to modern LLM-based agents. Presents a general framework with three components — Brain (LLM), Perception (input modalities), Action (output tools) — and surveys single-agent, multi-agent, and human-agent cooperative applications. Identifies agent societies as an emerging frontier.

**Key Contributions:**
- Established the Brain-Perception-Action framework as the canonical agent architecture model
- Surveyed 150+ LLM-agent papers with systematic categorization
- Identified multi-agent collaboration and human-agent cooperation as key frontiers
- Discussed trust, alignment, and governance of agent systems

**ESTATE360 Mapping:**
Provides the canonical architectural reference for positioning ESTATE360. ESTATE360's Brain (LangGraph + Claude/GPT-4o), Perception (webhook inputs, call transcripts, form data), and Action (MCP tools: telephony, WhatsApp, calendar) map precisely onto this framework.

---

## Summary Table

| # | Paper | Year | Venue | ESTATE360 Component |
|---|---|---|---|---|
| 1 | ReAct: Synergizing Reasoning and Acting | 2023 | ICLR | Agent Runtime — ReAct planning loop |
| 2 | LLM Agent Execution Harness | 2026 | Preprints | Execution Layer (L6) — reliability harness |
| 3 | Generative Agents: Simulacra of Human Behavior | 2023 | UIST | Memory Layer (L3) — observe-reflect-retrieve |
| 4 | Gorilla: LLMs Connected with Massive APIs | 2023 | NeurIPS | MCP Tool Registry — reliable API invocation |
| 5 | CA-MCP: Context-Aware Server Collaboration | 2026 | arXiv | MCP Layer — shared context coordination |
| 6 | Toolformer: LMs Teach Themselves to Use Tools | 2023 | NeurIPS | Specialized agent tool routing |
| 7 | MCP Tool Descriptions Are Smelly | 2026 | arXiv | MCP Tool Schema — description quality rubric |
| 8 | AutoGen: Multi-Agent Conversation | 2023 | ICLR | Agent Swarm — Planner/Executor/Verifier roles |
| 9 | LLM-based Multi-Agents: Survey | 2024 | IJCAI | Agent communication and coordination design |
| 10 | Enterprise CRM Governance & Safety | 2026 | JISEM | Governance Engine (L5) — bounded autonomy |
| 11 | Responsible Agentic AI: Runtime Verification | 2025 | GCSESEIC | Governance Engine — in-path runtime checks |
| 12 | Towards Effective HITL Assistive AI Agents | 2025 | arXiv | HITL Dashboard — approval checkpoints |
| 13 | Agentic AI: Comprehensive Survey | 2025 | arXiv | Hybrid neuro-symbolic architecture thesis |
| 14 | AgentBench: Evaluating LLMs as Agents | 2023 | ICLR | Accuracy Validation — evaluation methodology |
| 15 | Rise and Potential of LLM-based Agents: Survey | 2023 | arXiv | System positioning — Brain-Perception-Action |

---

## Research Gap Addressed by ESTATE360

| Gap Identified in Literature | ESTATE360 Contribution |
|---|---|
| Multi-agent systems lack in-path governance | ESTATE360 embeds a deterministic Governance Engine (L5) as a structural invariant |
| Autonomous agents rarely address domain-specific regulatory compliance | ESTATE360 enforces RERA, TRAI, DNC, DPDP Act compliance structurally |
| Most benchmarks test open-domain tasks, not enterprise workflows | ESTATE360 proposes domain-specific evaluation: qualification accuracy, CRM completeness rate |
| Persistent memory lacks structured enterprise context separation | ESTATE360 separates customer Memory (MongoDB) from domain Knowledge (Qdrant) |
| HITL designs are under-studied for high-value commercial decisions | ESTATE360 implements phased autonomy: assisted → supervised → full, based on trust metrics |

---

## References (IEEE Format)

[1] S. Yao et al., "ReAct: Synergizing Reasoning and Acting in Language Models," *ICLR 2023*, arXiv:2210.03629.

[2] Research Group, "Beyond Model Quality: An LLM Agent Execution Harness for Reliable Agentic Task Completion," *Preprints.org*, 2026, doi:10.20944/preprints202605.0711.

[3] J. S. Park et al., "Generative Agents: Interactive Simulacra of Human Behavior," *UIST 2023*, arXiv:2304.03442.

[4] S. G. Patil et al., "Gorilla: Large Language Model Connected with Massive APIs," *NeurIPS 2023 Workshop*, arXiv:2305.15334.

[5] Anonymous, "Enhancing Model Context Protocol (MCP) with Context-Aware Server Collaboration," *arXiv preprint*, 2026, arXiv:2601.11595.

[6] T. Schick et al., "Toolformer: Language Models Can Teach Themselves to Use Tools," *NeurIPS 2023*, arXiv:2302.04761.

[7] Anonymous, "Model Context Protocol (MCP) Tool Descriptions Are Smelly!" *arXiv preprint*, 2026, arXiv:2602.14878.

[8] Q. Wu et al., "AutoGen: Enabling Next-Gen LLM Applications via Multi-Agent Conversation," *ICLR 2024*, arXiv:2308.08155.

[9] T. Guo et al., "Large Language Model based Multi-Agents: A Survey of Progress and Challenges," *IJCAI 2024*, arXiv:2402.01680.

[10] JISEM Research Group, "Autonomous AI Agents in Enterprise CRM: Architecture, Governance, and Operational Safety," *JISEM*, 2026.

[11] Presented at GCSESEIC 2025, "Responsible Agentic AI: Runtime Verification and Execution Logging," *Atlantis Press / Springer Nature*, 2025.

[12] Anonymous, "Towards Effective Human-in-the-Loop Assistive AI Agents," *arXiv preprint*, 2025, arXiv:2507.18374.

[13] Anonymous, "Agentic AI: A Comprehensive Survey of Architectures, Applications, and Future Directions," *arXiv preprint*, 2025, arXiv:2510.25445.

[14] X. Liu et al., "AgentBench: Evaluating LLMs as Agents," *ICLR 2024*, arXiv:2308.03688.

[15] Z. Xi et al., "The Rise and Potential of Large Language Model Based Agents: A Survey," *arXiv preprint*, 2023, arXiv:2309.07864.
