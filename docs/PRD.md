# Project Jarvis — Product Requirements Document (PRD)

| Field | Value |
|---|---|
| Version | 1.0 (blueprint, pre-implementation) |
| Date | 2026-12-13 |
| Status | Awaiting owner review and independent review |
| Companion documents | ARCHITECTURE.md, TECHNOLOGY-DECISIONS.md, INTERFACES-AND-CONTRACTS.md, SECURITY-AND-SAFETY.md, TESTING-STRATEGY.md, IMPLEMENTATION-ROADMAP.md, EXECUTION-PLAN.md, PROJECT-STRUCTURE.md, RISKS-AND-OPEN-QUESTIONS.md, ANTIGRAVITY-HANDOFF.md |

---

## 1. Product Vision

Jarvis is a **personal, local-first desktop computer-use agent for Windows**. The owner speaks (or types) a request in natural language; Jarvis understands it, decides what must happen, operates real applications and websites, **verifies that the result actually occurred**, and reports the outcome by voice.

Jarvis is not a chatbot. A chatbot returns text. Jarvis changes the state of the owner's digital environment, therefore every design choice favors **correctness, observability, and human control over autonomy**.

Long-term, Jarvis operates browsers, websites and web apps, native Windows applications, files and folders, and other tools. The first release is deliberately narrow: one flow, done reliably.

## 2. Problem Statement

Everyday computer tasks (messaging someone, opening a dashboard, checking a deployment) require several manual steps across apps. Voice assistants handle only what their vendors integrate and mostly cannot operate arbitrary logged-in web apps. General "computer-use" agents exist, but they are typically either cloud-hosted, work only in disposable isolated browsers without the owner's logins, or act without reliable verification and safety gates.

The owner needs an assistant that:

1. Works with **their own logged-in accounts** (WhatsApp Web, Google, YouTube, Vercel, Render, ...).
2. Runs **locally** with a visible browser the owner can watch.
3. Never takes a consequential action on an uncertain basis.
4. Tells the truth about whether a task succeeded.

## 3. Goals

| ID | Goal |
|---|---|
| G1 | Deliver the **WhatsApp POC** end to end by voice with human approval (Section 9). |
| G2 | Keep LLM, STT, TTS, browser, and desktop providers **replaceable** behind stable interfaces. |
| G3 | Verify outcomes through **observable evidence**, never by assuming a tool call succeeded. |
| G4 | Make consequential actions **approval-gated, cancelable, and non-duplicating**. |
| G5 | Keep the system **lightweight**: one Python process, local files, no cloud backend, no database. |
| G6 | Produce a structure that a coding agent can implement stage by stage without inventing architecture. |
| G7 | Leave a clear path to desktop automation and general computer-use without building them now. |

## 4. Non-Goals (for the POC and v1)

- Building or shipping a graphical dashboard, tray application, or web UI (a console log plus voice is sufficient).
- Cloud backend, accounts, sync, telemetry, multi-user support.
- Multi-agent architectures, LangChain, LangGraph, vector databases, long-term memory systems.
- Native Windows application control (planned for Phase 7, after the POC).
- Operating WhatsApp via an unofficial reverse-engineered API (the POC drives the real WhatsApp Web UI the owner is already logged into).
- Autonomous, unattended execution of consequential actions.
- macOS or Linux support in v1 (the design must not preclude it).
- Bypassing website bot protections, CAPTCHAs, or any site's terms of service.
- Reading or summarizing the owner's message history (POC reads only what is needed to resolve a contact and verify a send).

## 5. Target Environment

| Item | Value |
|---|---|
| OS | Windows 10 (1809+) and Windows 11, x64 |
| Language/runtime | Python 3.11+ (3.12 acceptable) |
| Node.js | Required only to install the `agent-browser` / `agent-desktop` npm packages |
| Browser | Chrome or Brave (Chromium-based); version recorded in Phase 0 |
| Hardware | Typical modern laptop/desktop; microphone; speakers or headphones. GPU optional. |
| Network | Internet for LLM API calls and WhatsApp Web. STT, wake word, TTS run locally. |
| Owner locale | English with Indian accent; contact names may be Indian names; occasional Hinglish possible (validated in Phase 0, V-09) |

## 6. Users and User Stories

There is one user: the owner ("I").

| ID | Story |
|---|---|
| US-01 | As the owner, I say "Hey Jarvis" and a request so that I can operate my PC hands-free. |
| US-02 | As the owner, I can press a hotkey and speak instead, so Jarvis works in noisy rooms or before the wake word is tuned. |
| US-03 | As the owner, I ask Jarvis to message a contact on WhatsApp, and Jarvis drafts the message in natural language from my rough request. |
| US-04 | As the owner, I hear the exact message and recipient read back and must say "yes" before anything is sent. |
| US-05 | As the owner, if several contacts match, Jarvis asks me which one rather than guessing. |
| US-06 | As the owner, I am told truthfully whether the message appears in the conversation, or whether the outcome is uncertain. |
| US-07 | As the owner, I can stop Jarvis instantly with a hotkey, a voice command, or a CLI command. |
| US-08 | As the owner, I watch Jarvis work in a visible browser window. |
| US-09 | As the owner, I log into my accounts once in Jarvis's browser profile and do not have to repeat it on every start. |
| US-10 | As the owner, I can switch the LLM provider or model by editing configuration, not code. |
| US-11 | As the owner, I can review an audit log of everything Jarvis did and why. |

## 7. Functional Requirements

### 7.1 Voice interface
- **FR-V1** Push-to-talk (global hotkey) activation. *(Phase 2, first)*
- **FR-V2** Wake-word activation for "Hey Jarvis". *(Phase 2, second)*
- **FR-V3** Capture one utterance with automatic end-of-speech detection and a maximum duration.
- **FR-V4** Local speech-to-text with configurable model; contact-name biasing supported.
- **FR-V5** Local text-to-speech; speech is interruptible by the kill switch.
- **FR-V6** Half-duplex operation: the microphone is not processed while Jarvis speaks.
- **FR-V7** A text-input mode (console) that exercises the identical pipeline for development and testing.

### 7.2 Reasoning
- **FR-L1** Provider-independent LLM interface supporting structured tool calls.
- **FR-L2** Provider and model selected by configuration (OpenRouter and NVIDIA API supported at POC).
- **FR-L3** A bounded orchestration loop (max steps, max tokens, max wall time) that selects tools and composes messages.
- **FR-L4** The LLM only *requests* tool calls; a controlled runtime validates and executes them.

### 7.3 Browser automation
- **FR-B1** Operate a visible Chromium browser with a persistent, dedicated Jarvis profile.
- **FR-B2** Attach to that browser via the Chrome DevTools Protocol using `agent-browser`.
- **FR-B3** Read pages as accessibility snapshots, scoped and filtered, never raw full DOM dumps.
- **FR-B4** Click, fill, type, press keys, navigate, switch tabs, take screenshots.
- **FR-B5** Re-acquire element references after page changes.
- **FR-B6** Detect and report "not logged in" states (e.g. WhatsApp QR screen) rather than failing silently.

### 7.4 WhatsApp skill (POC)
- **FR-W1** Search for a contact by spoken name.
- **FR-W2** Return candidate list with enough identity detail to disambiguate.
- **FR-W3** Ask the owner to choose when more than one plausible candidate exists, or when confidence is below threshold.
- **FR-W4** Open the chosen conversation and confirm via the visible chat header.
- **FR-W5** Compose, read back, and send the message only after explicit approval.
- **FR-W6** Verify the message appears as the newest outgoing message with matching text.
- **FR-W7** Report only evidence-backed status (Section 7.7).

### 7.5 Tool execution
- **FR-T1** All side effects go through a tool registry with schemas, risk levels, and policies.
- **FR-T2** Arguments are validated against schemas before execution.
- **FR-T3** Every tool call yields a structured result including errors, evidence, and timing.

### 7.6 Safety
- **FR-S1** Consequential actions (L2/L3) always require explicit approval in v1.
- **FR-S2** Approvals bind to the exact action content (recipient + text) by hash; changed content invalidates approval.
- **FR-S3** Duplicate-action prevention via idempotency keys and an append-only ledger.
- **FR-S4** A global stop that halts in-flight work within 1 second where technically possible.
- **FR-S5** Timeouts on approval default to cancel.
- **FR-S6** Domain allowlist for browser navigation, enforced by Jarvis.

### 7.7 Verification and reporting
- **FR-R1** Success is reported only when the expected result is observed after the action.
- **FR-R2** Outcome states: `VERIFIED`, `FAILED`, `INCONCLUSIVE`, `CANCELLED`, `DENIED`.
- **FR-R3** Jarvis must not claim "delivered" or "read" unless the page exposes reliable evidence (validated in V-14).
- **FR-R4** On `INCONCLUSIVE`, Jarvis tells the owner to check manually and never retries a possibly-committed action.

### 7.8 Configuration and observability
- **FR-C1** TOML configuration plus `.env` for secrets.
- **FR-C2** Debug log (rotating) and separate audit log (JSONL).
- **FR-C3** Sensitive content (message bodies, tokens) redacted from debug logs by default.

## 8. Non-Functional Requirements

| ID | Requirement | Target (validate in Phase 0/6) |
|---|---|---|
| NFR-1 | Wake/PTT to "listening" feedback | < 500 ms |
| NFR-2 | STT latency for a 5 s utterance on owner's CPU | < 3 s |
| NFR-3 | Utterance end to read-back of draft (excluding browser time) | < 6 s |
| NFR-4 | Per browser command overhead | < 500 ms typical |
| NFR-5 | Idle CPU with wake word active | < 10% of one core |
| NFR-6 | Idle memory (excluding STT model) | < 500 MB |
| NFR-7 | Stop latency | < 1 s |
| NFR-8 | Providers replaceable by config without touching orchestration code | Pass/fail |
| NFR-9 | Every module testable without real network, mic, speakers, or browser | Pass/fail |
| NFR-10 | Windows 10 and 11 | Pass/fail |

Targets are engineering goals, not verified claims; Phase 0 and Phase 6 measure them.

## 9. POC Acceptance Criteria

The POC passes when all of the following hold on the owner's machine:

| # | Criterion |
|---|---|
| A1 | Saying "Hey Jarvis" (or pressing the hotkey) followed by *"message Aditya Bhise that I won't be able to come this morning, can we have the meeting at 2 PM?"* is transcribed with the contact name correct (or correctable by the disambiguation step). |
| A2 | Jarvis identifies a WhatsApp send intent and extracts contact query and message intent. |
| A3 | Jarvis uses the already-logged-in WhatsApp Web session in the visible Jarvis browser. |
| A4 | Jarvis searches for the contact and extracts candidate list. |
| A5 | With one confident match, Jarvis opens the chat and confirms the header name matches. |
| A6 | With multiple matches, Jarvis asks which one and proceeds only on a clear answer. |
| A7 | Jarvis composes a natural first-person message faithful to the request (no invented facts). |
| A8 | Jarvis reads back recipient and exact text and asks for approval. |
| A9 | "No"/"cancel"/silence/timeout results in nothing sent and a spoken confirmation of cancellation. |
| A10 | "Yes" results in the message sent exactly once. |
| A11 | Jarvis re-reads the conversation and confirms the message appears as the newest outgoing message with matching text. |
| A12 | Jarvis speaks the outcome truthfully; it makes no delivered/read claim without evidence. |
| A13 | The stop hotkey halts the flow at any point before the send click, and nothing is sent. |
| A14 | Repeating the same task in the same session does not silently double-send (duplicate guard prompts). |
| A15 | The full flow works at least 9 of 10 consecutive live runs against the owner's "Message yourself" chat, and the flow is demonstrated once with a real contact. |
| A16 | The audit log reconstructs every decision and action of a run. |

## 10. Future Capabilities (not in POC)

1. Native Windows application operation via Agent Desktop / UI Automation.
2. Snapshot-driven LLM control of arbitrary websites (Google, YouTube, Vercel, Render).
3. Additional skills: calendar, email draft, file operations.
4. Vision fallback (screenshot understanding) for inaccessible UIs.
5. Configurable permission profiles per domain and tool.
6. Optional attach to the daily browser (experimental Mode B).
7. macOS/Linux adapters.
8. MCP integration (consuming external tool servers or exposing Jarvis tools).
9. Lightweight preference memory (contact aliases, preferred phrasing).

## 11. Security and Privacy Expectations

- Local-first: audio, wake word, STT, and TTS never leave the machine.
- The only data sent to a cloud LLM is the transcribed request, tool schemas, and minimal tool results. In the POC the LLM **does not see page content**.
- Credentials are stored in environment variables or `.env`, never in logs or the repository.
- The Jarvis browser profile is a dedicated profile containing only accounts the owner chooses to log into.
- The remote-debugging port is bound to loopback, and its exposure is understood and documented (SECURITY-AND-SAFETY.md).
- Consequential actions require approval; the audit log is the source of truth for what happened.
- Details: SECURITY-AND-SAFETY.md.

## 12. Constraints and Assumptions

| ID | Assumption |
|---|---|
| AS-1 | The owner can log into WhatsApp Web (QR scan) once in the Jarvis browser profile. |
| AS-2 | The owner accepts that Jarvis uses a **dedicated** profile rather than the daily-use profile. Reasons are technical (Chrome 136+ restrictions, encryption) and documented in TECHNOLOGY-DECISIONS.md. |
| AS-3 | WhatsApp Web's UI changes without notice; the skill must degrade loudly, not silently. |
| AS-4 | WhatsApp's terms regarding automation have not been verified in this research; the owner reviews them (Risk R-12). |
| AS-5 | Personal, low-volume, human-approved use only. |

## 13. Success Metrics

- POC acceptance criteria A1–A16 pass.
- Zero unapproved sends and zero duplicate sends during all acceptance and regression runs.
- Every failure mode in TESTING-STRATEGY.md Section 9 produces a truthful spoken outcome.
- A new LLM provider is added by configuration plus at most one small adapter file.
