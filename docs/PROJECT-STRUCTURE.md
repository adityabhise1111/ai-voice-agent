# Project Jarvis — Recommended Project Structure

| Field | Value |
|---|---|
| Version | 1.0 |
| Principle | Create only folders needed by the current phase. No empty placeholders for hypothetical features. |

---

## 1. Directory Layout (POC, Phases 1–6)

```
jarvis/                              # repository root
├── pyproject.toml                   # Python package, deps, tool config (ruff, mypy, pytest markers)
├── package.json                     # pins npm tools: agent-browser (exact version). agent-desktop is added in Phase 7
├── .env.example                     # names of env vars only (OPENROUTER_API_KEY, NVIDIA_API_KEY, ...)
├── .gitignore                       # .env, state/, logs/, node_modules/, tests/fixtures/private/, *.wav (private), profile dirs
├── README.md                        # 1-page quick start; links to docs/
│
├── config/
│   ├── config.example.toml          # documented defaults (INTERFACES §2); owner copies to config.toml
│   └── policy.example.toml          # risk-level defaults and rules
│
├── docs/
│   ├── PRD.md ... ANTIGRAVITY-HANDOFF.md   # the 11 blueprint documents (authoritative)
│   ├── PROGRESS.md                  # stage checklist, test results, decisions log (created in S1)
│   ├── adr/                         # architecture decision records for deviations (created when first needed)
│   └── validation/                  # V-xx reports, environment.md, POC-acceptance report (created in S0)
│
├── scripts/
│   ├── spikes/                      # Phase 0 throwaway scripts (V-01..V-15). Not imported by src/
│   ├── capture_whatsapp_fixtures.py # helper to capture + scrub snapshots (S9)
│   └── acceptance_poc.py            # runs A1–A16 report (S10)
│
├── src/jarvis/
│   ├── __init__.py                  # __version__, CONTRACT_VERSION
│   ├── __main__.py                  # CLI entry: `jarvis run | text | stop | doctor`
│   ├── app.py                       # composition root: builds everything from config; the ONLY place that imports concrete classes across layers
│   ├── config.py                    # TOML+env loading → JarvisConfig (pydantic)
│   │
│   ├── contracts/                   # PURE data + Protocols. No I/O. Imports only stdlib + pydantic.
│   │   ├── common.py                # RiskLevel, SideEffect, Outcome, ErrorCode, JarvisError
│   │   ├── tasks.py                 # UserRequest, TaskContext, TaskResult
│   │   ├── voice.py                 # AudioFrame, WakeEvent, Utterance, Transcript, SttHints, AudioInput/Recorder/STT/TTS/WakeWord/Earcon protocols, OwnerChannel, OwnerReply
│   │   ├── llm.py                   # Message, ToolCall, LLMRequest/Response, ProviderCapabilities, LLMProvider
│   │   ├── tools.py                 # ToolSpec, ToolHandler, ToolOutput, Evidence, ToolError, ToolResult, ToolRegistry, ExecutionContext, ActionExecutor
│   │   ├── safety.py                # PolicyDecision/Result/Engine, ApprovalRequest/Decision/Manager, PendingAction, Ledger types, CancellationToken
│   │   ├── browser.py               # BrowserAdapter, BrowserLauncher, Snapshot, Locator, TabInfo, RefInfo, ActionResult
│   │   ├── verification.py          # VerificationStatus/Result, Verifier
│   │   └── audit.py                 # AuditEvent
│   │
│   ├── observability/
│   │   ├── logging.py               # debug log setup (rotating, JSON formatter)
│   │   ├── audit.py                 # JSONL AuditWriter (append-only, flush per event)
│   │   └── redaction.py             # Redactor (secrets/tokens/PII patterns)
│   │
│   ├── safety/
│   │   ├── policy.py                # PolicyEngine from policy.toml
│   │   ├── approvals.py             # ApprovalMatcher (deterministic), ApprovalManager
│   │   ├── ledger.py                # JSONL ActionLedger (+ file lock), idempotency, recovery
│   │   └── killswitch.py            # CancellationToken impl, hotkey/CLI/voice stop wiring
│   │
│   ├── llm/
│   │   ├── openai_compat.py         # OpenAICompatProvider (OpenRouter, NVIDIA, any compatible endpoint)
│   │   ├── normalizers.py           # provider quirks (single system message, etc.)
│   │   ├── factory.py               # config → LLMProvider
│   │   └── prompts.py               # system prompt text + composition rules (versioned strings)
│   │
│   ├── agent/
│   │   ├── orchestrator.py          # bounded tool-calling loop
│   │   └── spoken_templates.py      # deterministic spoken outcomes keyed by ErrorCode/Outcome
│   │
│   ├── tools/
│   │   ├── registry.py              # ToolRegistry impl
│   │   └── executor.py              # ActionExecutor: the §6.2 pipeline
│   │
│   ├── voice/
│   │   ├── audio_input.py           # sounddevice capture → AudioFrame stream, mute/unmute
│   │   ├── ptt.py                   # push-to-talk hotkey → WakeEvent
│   │   ├── wakeword.py              # openWakeWord adapter (Phase 2b)
│   │   ├── recorder.py              # endpointing (VAD) → Utterance
│   │   ├── stt_faster_whisper.py    # SpeechToText impl
│   │   ├── tts_sapi.py              # TextToSpeech impl (+ subprocess variant if V-07 requires)
│   │   ├── earcons.py               # winsound-based cues (Windows-only, behind Earcon protocol)
│   │   ├── owner_console.py         # console OwnerChannel (text mode + approval fallback)
│   │   └── session.py               # VoiceSession state machine + OwnerChannel impl
│   │
│   ├── adapters/
│   │   └── browser/
│   │       ├── cli.py               # subprocess wrapper for agent-browser (--json, timeouts, cancel)
│   │       ├── parser.py            # snapshot/refs JSON → Snapshot/RefInfo; error JSON → ErrorCode
│   │       ├── locators.py          # Locator resolution inside a Snapshot
│   │       ├── allowlist.py         # domain allowlist checks
│   │       ├── launcher.py          # BrowserLauncher: start Chrome/Brave visible, profile, CDP port
│   │       └── adapter.py           # AgentBrowserCliAdapter (implements BrowserAdapter)
│   │
│   └── skills/
│       └── whatsapp/
│           ├── anchors.py           # Locator definitions for WhatsApp Web UI parts (single place to fix when UI changes)
│           ├── matching.py          # name normalization, scoring, candidate ranking
│           ├── skill.py             # prepare(), commit(), cancel() flows using BrowserAdapter
│           ├── tools.py             # ToolSpecs + handlers registered in registry
│           └── verifier.py          # WhatsAppMessagePresentVerifier
│
└── tests/
    ├── fakes/                       # Fake* implementations of every Protocol (S2)
    ├── unit/                        # mirrors src/ layout
    ├── integration/                 # fakes at edges
    ├── browser_local/               # real browser + local mock site
    │   └── site/                    # static mock "chat" page
    ├── live/                        # llm_live, whatsapp_live, audio (opt-in)
    └── fixtures/
        ├── snapshots/whatsapp/      # scrubbed snapshot fixtures
        ├── llm/                     # recorded provider responses
        └── audio/                   # synthetic WAVs (owner recordings go in tests/fixtures/private/, git-ignored)
```

### Created later (not in the POC tree)

| Path | Created in | Purpose |
|---|---|---|
| `src/jarvis/adapters/desktop/{cli,parser,adapter}.py` | Phase 7 | Agent Desktop adapter |
| `src/jarvis/agent/context_builder.py` | Phase 8 | Snapshot → bounded, boundary-wrapped LLM context |
| `src/jarvis/skills/<new_skill>/` | Phase 8 | Additional skills (same shape as `whatsapp/`) |
| `src/jarvis/tools/primitives.py` | Phase 8 | LLM-exposed browser/desktop primitive tools |
| `tests/desktop_local/` | Phase 7 | Native-app tests |

## 2. Dependency Rules (enforced by a test or `import-linter`)

```mermaid
flowchart TD
  contracts[contracts]
  obs[observability]
  safety[safety]
  tools[tools]
  llm[llm]
  agent[agent]
  adapters[adapters.*]
  skills[skills.*]
  voice[voice]
  app[app.py / __main__]

  obs --> contracts
  safety --> contracts
  safety --> obs
  tools --> contracts
  tools --> safety
  tools --> obs
  llm --> contracts
  agent --> contracts
  agent --> tools
  agent --> llm
  adapters --> contracts
  adapters --> obs
  skills --> contracts
  skills --> adapters
  voice --> contracts
  voice --> obs
  app --> contracts
  app --> obs
  app --> safety
  app --> tools
  app --> llm
  app --> agent
  app --> adapters
  app --> skills
  app --> voice
```

Rules:

1. `contracts` imports nothing from the rest of the package.
2. `voice` and `agent` **never** import each other; they meet through `OwnerChannel`/`UserRequest` (contracts) wired in `app.py`.
3. `skills` use adapters through the `BrowserAdapter` protocol only (typed as the Protocol, not the class).
4. `safety` never imports `skills`/`adapters`.
5. `app.py` is the only composition root; tests build their own composition with fakes.
6. No module reads environment variables or files directly except `config.py`, `ledger.py`, `audit.py`, `launcher.py`, and `cli.py` (documented I/O boundaries).

## 3. Module Responsibilities and Ownership

Ownership prevents conflicting edits when multiple agents or sessions work in parallel. "Owner" means the workstream authorized to change the module; others request changes through the contract owner (W-CORE).

| Path | Responsibility | Owner workstream |
|---|---|---|
| `contracts/*` | Data shapes and Protocols (frozen after S2) | **W-CORE** (changes require changelog entry) |
| `config.py`, `app.py`, `__main__.py` | Wiring and CLI | W-CORE (app.py edits by others limited to registering their own component) |
| `observability/*` | Logging, audit, redaction | W-CORE |
| `safety/*` | Policy, approvals, ledger, kill switch | **W-SAFETY** (may be same agent as W-CORE) |
| `tools/*` | Registry and executor | W-SAFETY |
| `llm/*`, `agent/*` | Provider layer, prompts, orchestrator, templates | **W-BRAIN** |
| `voice/*` | Audio, wake, STT, TTS, session | **W-VOICE** |
| `adapters/browser/*` | agent-browser wrapper, launcher | **W-BROWSER** |
| `skills/whatsapp/*` | WhatsApp flow, verification | **W-BROWSER** (skills are consumers of the adapter; same owner avoids interface churn) |
| `adapters/desktop/*` | Phase 7 | W-DESKTOP (new) |
| `tests/fakes/*` | Fakes for all protocols | W-CORE |
| `tests/<layer>/*` | Tests for that layer | Owner of the layer |
| `docs/*` | Blueprint documents | Read-only for implementers except `PROGRESS.md`, `adr/`, `validation/`, and contract changelog |

Parallel-work guidance: after the **contract freeze (S2)** and delivery of fakes, **W-VOICE** (S7), **W-BRAIN** (S5–S6), and **W-BROWSER** (S8–S9) can proceed in parallel because each depends only on contracts and fakes. W-SAFETY (S3–S4) must complete first or run alongside S2 since executor semantics gate the others' integration tests. Integration (S10) is a single-owner stage.

## 4. Naming and Conventions

- Python 3.11+, type hints everywhere, `from __future__ import annotations`.
- Async-first for I/O; blocking calls wrapped with `asyncio.to_thread`.
- Files `snake_case.py`; classes `PascalCase`; tool names `snake_case` prefixed by domain (`whatsapp_...`, `browser_...`, `desktop_...`).
- IDs: ULID strings; time: timezone-aware UTC.
- Tests mirror `src/` paths: `tests/unit/safety/test_policy.py`.
- Commit style: `S3: add ApprovalMatcher with phrase table (tests: unit)`; one stage per branch (`stage/S3-safety-core`).
- Each stage updates `docs/PROGRESS.md`.

## 5. Runtime Files (git-ignored)

| Path | Contents |
|---|---|
| `state/jarvis-profile/` | Browser profile (cookies etc.) |
| `state/ledger.jsonl` | Action ledger |
| `state/artifacts/` | Opt-in screenshots (auto-purged) |
| `logs/jarvis.log`, `logs/audit.jsonl` | Debug and audit logs |
| `.env`, `config/config.toml`, `config/policy.toml` | Local configuration |
