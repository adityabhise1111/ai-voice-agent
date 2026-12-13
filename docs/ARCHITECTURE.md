# Project Jarvis — System Architecture

| Field | Value |
|---|---|
| Version | 1.0 (blueprint) |
| Date | 2026-12-13 |
| Authority | Second to INTERFACES-AND-CONTRACTS.md (contracts win on any conflict about data shapes) |

Evidence labels used throughout: **[V]** verified in documentation/source during research, **[L]** likely, needs prototype, **[U]** unknown, needs experiment. Validation tasks `V-nn` are defined in RISKS-AND-OPEN-QUESTIONS.md.

---

## 1. Architecture Overview

Jarvis is **one Python process** (asyncio) that orchestrates four kinds of components:

1. **Senses and voice** (local): audio in, wake word / push-to-talk, speech-to-text, text-to-speech.
2. **Brain** (remote or local LLM through a provider interface): interprets requests, composes messages, selects tools.
3. **Hands** (adapters): a browser adapter (`agent-browser` over CDP) and later a desktop adapter (`agent-desktop` over Windows UI Automation).
4. **Guardrails**: policy, approvals, ledger, kill switch, verification, logging.

Two principles shape everything:

- **Separate reasoning from execution.** The LLM proposes structured tool calls. A deterministic runtime validates, gates, executes, and verifies them.
- **A successful call is not a successful task.** Every consequential tool ends with an independent observation of the resulting state.

### 1.1 Improvements over the initial 12-component sketch

| Original | Change | Reason |
|---|---|---|
| Task Planner as its own component | **Merged into the Orchestrator** | A separate planner adds an LLM hop with no benefit at POC scale. Planning is the LLM's tool-selection step inside a bounded loop. |
| Tool Registry + Action Executor | Kept, plus a **Skill tier** | Reliability: composite tools (e.g. `whatsapp_prepare_message`) encapsulate a deterministic, tested flow. The LLM does not click through WhatsApp one element at a time in the POC. |
| Permission and Approval Manager | Split into **PolicyEngine**, **ApprovalManager**, **ActionLedger**, **KillSwitch** | Distinct responsibilities, each independently testable. |
| Verification Engine | Kept, but **owned per skill** with a shared result type | Verification logic is domain specific (WhatsApp message presence vs. file exists). |
| Context Extraction / Normalization | Becomes **snapshot parsing + ContextBuilder** inside the browser adapter and orchestrator | In the POC the LLM does not receive page content at all (reduces cost, latency, and prompt-injection surface). Context building matters from Phase 8. |
| *(missing)* | Added **VoiceSession state machine** | Wake, capture, approval listening, speaking, and cancel interact; a single owner of the state avoids races. |
| *(missing)* | Added **BrowserLauncher** | Browser lifecycle (visible, persistent profile, CDP port) is Jarvis-owned because of Chrome's remote-debugging restrictions. |

## 2. Layered View

```mermaid
flowchart TB
  subgraph UI["Interaction layer (local)"]
    PTT["Push-to-talk hotkey"]
    WW["Wake word: openWakeWord 'hey_jarvis'"]
    MIC["AudioInput"]
    VAD["Endpointing / VAD"]
    STT["SpeechToText: faster-whisper"]
    TTS["TextToSpeech: Windows SAPI"]
    CON["Console/text input (dev + tests)"]
    VS["VoiceSession state machine"]
  end

  subgraph CORE["Core"]
    ORCH["Orchestrator (bounded tool-calling loop)"]
    LLM["LLMProvider interface"]
    OAI["OpenAI-compatible client (OpenRouter / NVIDIA / other)"]
    REG["ToolRegistry"]
    EXE["ActionExecutor"]
  end

  subgraph SAFE["Guardrails"]
    POL["PolicyEngine"]
    APR["ApprovalManager"]
    LED["ActionLedger (JSONL)"]
    KILL["KillSwitch / CancellationToken"]
    VER["Verifier(s)"]
  end

  subgraph HANDS["Adapters"]
    BA["BrowserAdapter"]
    ABCLI["agent-browser CLI + daemon"]
    BL["BrowserLauncher"]
    DA["DesktopAdapter (Phase 7)"]
    ADCLI["agent-desktop CLI"]
  end

  subgraph WORLD["Environment"]
    BR["Visible Chrome/Brave, Jarvis profile, CDP on 127.0.0.1"]
    WAW["WhatsApp Web (logged in)"]
    WIN["Native Windows apps (UIA)"]
  end

  subgraph OBS["Observability"]
    CFG["Config: TOML + .env"]
    LOG["Debug log + Audit log"]
  end

  PTT --> VS
  WW --> VS
  MIC --> VAD --> STT --> VS
  CON --> VS
  VS --> ORCH
  ORCH --> LLM --> OAI
  ORCH --> REG
  ORCH --> EXE
  EXE --> POL
  EXE --> APR
  EXE --> LED
  EXE --> KILL
  EXE --> BA
  EXE --> DA
  EXE --> VER
  VER --> BA
  BA --> ABCLI --> BR --> WAW
  BL --> BR
  DA --> ADCLI --> WIN
  ORCH --> VS
  VS --> TTS
  APR --> VS
  CFG -.-> ORCH
  LOG -.-> EXE
```

## 3. Component Responsibilities

| # | Component | Responsibility | Does NOT do |
|---|---|---|---|
| 1 | **AudioInput** | Open the microphone at 16 kHz mono PCM, supply frames to wake word and recorder | Recognition or decisions |
| 2 | **WakeWordDetector** | Emit `WakeEvent` when "hey jarvis" detected above threshold | Transcription |
| 3 | **PushToTalk** | Global hotkey → `WakeEvent` | Audio capture |
| 4 | **Recorder/Endpointer** | After wake, capture one utterance until silence or max length | Recognition |
| 5 | **SpeechToText** | PCM → `Transcript` (text, confidence, timings) | Intent |
| 6 | **TextToSpeech** | Speak text; stop immediately on cancel | Deciding what to say |
| 7 | **VoiceSession** | Owns the interaction state machine: idle → capturing → thinking → executing → awaiting approval → speaking | Business logic |
| 8 | **Orchestrator** | Bounded loop: build messages → LLM → validate tool calls → execute → feed results → final reply | Direct side effects |
| 9 | **LLMProvider** | Neutral `chat(messages, tools)` → `LLMResponse` | Executing tools |
| 10 | **ToolRegistry** | Source of truth for tool specs (schema, risk level, side-effect class, verifier) | Running tools |
| 11 | **ActionExecutor** | The only path to side effects: validate → policy → approval → ledger → run → verify → result | Reasoning |
| 12 | **PolicyEngine** | Map (tool, args, context) → `ALLOW`, `REQUIRE_APPROVAL`, `DENY` | UI |
| 13 | **ApprovalManager** | Create `ApprovalRequest`, obtain decision via voice/console, bind to content hash | Deciding policy |
| 14 | **ActionLedger** | Append-only record of intended and committed actions for idempotency and recovery | Business rules |
| 15 | **KillSwitch** | Global hotkey/CLI/voice stop → trips `CancellationToken` | |
| 16 | **BrowserAdapter** | Stable Python API over `agent-browser` (snapshot, click, fill, ...) | Site-specific knowledge |
| 17 | **BrowserLauncher** | Start/stop/discover the Jarvis browser (visible, persistent profile, CDP) | Page interaction |
| 18 | **WhatsAppSkill** | Site-specific flow (search, disambiguate, open, type, send) built on BrowserAdapter | LLM calls |
| 19 | **Verifier** | Independent observation after an action → `VerificationResult` | Retrying actions |
| 20 | **DesktopAdapter** (Phase 7) | Stable API over `agent-desktop` | Browser content |
| 21 | **Config/Logging** | Typed config; debug log; audit log; redaction | |

## 4. Process and Threading Model

- **Single OS process**, `asyncio` event loop in the main thread.
- **Audio capture** runs in the audio library's callback thread; frames are pushed into a thread-safe queue consumed by the loop.
- **STT inference** (CPU-bound) runs in a worker thread via `run_in_executor` so the loop stays responsive to the kill switch.
- **TTS** runs in a dedicated worker (thread, or subprocess if V-07 requires) so it can be interrupted.
- **agent-browser / agent-desktop** are invoked as **subprocesses** (`asyncio.create_subprocess_exec`) with `--json`. Each has its own background daemon managing the browser/UIA session **[V]** (agent-browser: "The CLI sends each command to a background daemon").
- **Global hotkeys** (PTT, kill) are registered in a dedicated thread and marshalled to the loop with `call_soon_threadsafe`.

Rationale: no multiprocessing framework, no message broker. External processes are the only isolation boundary needed.

## 5. Component Communication

All inter-component calls are **in-process async function calls through typed interfaces** (Protocols) defined in INTERFACES-AND-CONTRACTS.md. Data crossing a boundary is a **pydantic model**. The only network or IPC boundaries are:

| Boundary | Mechanism | Data |
|---|---|---|
| Jarvis → LLM provider | HTTPS, OpenAI-compatible Chat Completions | messages, tool schemas, tool results |
| Jarvis → agent-browser | subprocess, JSON on stdout | commands, snapshots, results |
| agent-browser daemon → browser | Chrome DevTools Protocol (WebSocket, loopback) | CDP commands |
| Jarvis → agent-desktop | subprocess, one JSON envelope per command **[V]** | commands, UIA snapshots |
| Jarvis → audio devices | OS audio API via library | PCM frames |

## 6. Data Flow: End-to-End POC (sequence)

```mermaid
sequenceDiagram
  autonumber
  actor Owner
  participant VS as VoiceSession
  participant STT as SpeechToText
  participant OR as Orchestrator
  participant LLM as LLMProvider
  participant EX as ActionExecutor
  participant PO as PolicyEngine
  participant AP as ApprovalManager
  participant WA as WhatsAppSkill
  participant BA as BrowserAdapter
  participant VE as Verifier
  participant TT as TextToSpeech

  Owner->>VS: "Hey Jarvis" (wake or hotkey)
  VS->>VS: earcon, state=CAPTURING
  Owner->>VS: "message Aditya Bhise that I won't be able to come this morning..."
  VS->>STT: PCM utterance
  STT-->>VS: Transcript
  VS->>OR: UserRequest(text)
  OR->>LLM: messages + tool schemas
  LLM-->>OR: tool_call whatsapp_prepare_message(contact_query, message)
  OR->>EX: ToolCall (L1)
  EX->>PO: evaluate
  PO-->>EX: ALLOW
  EX->>WA: prepare(contact_query, message)
  WA->>BA: ensure browser, navigate allowlisted URL
  WA->>BA: snapshot -> detect logged-in state
  WA->>BA: fill search, snapshot results
  alt multiple candidates
    WA-->>EX: result AMBIGUOUS(candidates)
    EX-->>OR: ToolResult
    OR->>VS: ask disambiguation question
    VS->>TT: speak question
    Owner->>VS: "the first one"
    VS->>OR: answer
    OR->>LLM: tool result + answer
    LLM-->>OR: tool_call whatsapp_prepare_message(contact_id=...)
  else single confident match
    WA->>BA: open chat, snapshot header, verify identity
    WA-->>EX: PreparedAction(pending_action_id, recipient, text, hash)
  end
  EX-->>OR: ToolResult(prepared)
  OR->>LLM: result
  LLM-->>OR: tool_call whatsapp_send_prepared(pending_action_id)
  OR->>EX: ToolCall (L2, consequential)
  EX->>PO: evaluate
  PO-->>EX: REQUIRE_APPROVAL
  EX->>AP: ApprovalRequest(recipient, exact text, hash)
  AP->>VS: speak read-back + "Shall I send it?"
  VS->>TT: speak
  Owner->>VS: "yes"
  VS->>AP: ApprovalDecision(APPROVED)
  EX->>EX: ledger: EXECUTING (idempotency key)
  EX->>WA: commit(pending_action)
  WA->>BA: re-verify header, type text, check composer == approved text, send
  EX->>EX: ledger: COMMITTED_UNVERIFIED
  EX->>VE: verify(pending_action)
  VE->>BA: fresh scoped snapshot of message list
  VE-->>EX: VerificationResult(VERIFIED_PRESENT)
  EX->>EX: ledger: VERIFIED
  EX-->>OR: ToolResult(success + evidence)
  OR->>LLM: result
  LLM-->>OR: final text
  OR->>VS: final reply
  VS->>TT: "Done. The message to Aditya Bhise now appears in the chat."
```

## 7. Voice Processing Flow

```mermaid
stateDiagram-v2
  [*] --> IDLE
  IDLE --> CAPTURING: WakeEvent (wake word or PTT)
  CAPTURING --> TRANSCRIBING: end of speech / max length
  CAPTURING --> IDLE: no speech within timeout
  TRANSCRIBING --> THINKING: Transcript ok
  TRANSCRIBING --> SPEAKING: STT empty/low confidence ("I didn't catch that")
  THINKING --> EXECUTING: tool call
  EXECUTING --> THINKING: tool result
  EXECUTING --> AWAITING_APPROVAL: ApprovalRequest
  AWAITING_APPROVAL --> CAPTURING_REPLY: prompt spoken
  CAPTURING_REPLY --> EXECUTING: approved
  CAPTURING_REPLY --> SPEAKING: denied / timeout / unclear x2 (cancel)
  THINKING --> SPEAKING: final reply
  EXECUTING --> SPEAKING: error
  SPEAKING --> IDLE: speech finished
  IDLE --> IDLE: KillSwitch (no-op)
  CAPTURING --> IDLE: KillSwitch
  THINKING --> SPEAKING: KillSwitch ("Stopped")
  EXECUTING --> SPEAKING: KillSwitch ("Stopped")
  AWAITING_APPROVAL --> SPEAKING: KillSwitch ("Stopped, nothing sent")
```

Rules:

- **Half-duplex.** Wake word and recorder ignore audio while `SPEAKING`. A short guard interval after TTS avoids hearing the tail of its own speech. Headphones are recommended.
- **Approval listening** uses the same recorder with a short max length (4–6 s) and a **deterministic phrase matcher**, never the LLM (see SECURITY-AND-SAFETY.md).
- **Earcons** (short beeps) mark wake detected and listening started, so the owner knows without reading logs.
- **Name biasing.** The STT receives an `initial_prompt` built from known contact names and recent contacts to improve rare-name recognition **[L]** (V-09).

## 8. LLM Interaction Flow

```mermaid
flowchart LR
  A[UserRequest text] --> B[Build messages: system prompt + task context + user text]
  B --> C[LLMProvider.chat messages + tool schemas]
  C --> D{LLMResponse}
  D -- tool_calls --> E[Validate each call against registry schema]
  E -- invalid --> F[Return structured error to LLM, max 2 repair attempts]
  F --> C
  E -- valid --> G[ActionExecutor.execute]
  G --> H[ToolResult to messages]
  H --> I{Step/time/token budget left?}
  I -- yes --> C
  I -- no --> J[Abort: spoken failure]
  D -- final text --> K[Reply to VoiceSession]
```

Key properties:

- **Bounded:** `max_steps` (default 12), `max_wall_seconds` (default 120), `max_prompt_tokens`.
- **Parallel tool calls disabled** for any tool with side effects (configurable provider parameter `parallel_tool_calls=false` where supported **[V]** OpenRouter documents this parameter).
- **Tool results are compact** and typed; they contain evidence summaries, not raw pages.
- **LLM output is never executed as code**, and free text from the LLM is never interpreted as approval.
- **Context scope:** per-task message list, discarded when the task ends. One short "last task summary" is kept in memory for follow-ups like "also tell him thanks".

### 8.1 Two-tier tools

| Tier | Examples | Who uses it | Phase |
|---|---|---|---|
| **Skills** (composite, deterministic internals) | `whatsapp_prepare_message`, `whatsapp_send_prepared`, `whatsapp_cancel_prepared` | LLM in POC | 4–5 |
| **Primitives** (browser/desktop operations) | `browser_open`, `browser_snapshot`, `browser_click`, `browser_fill`, `browser_press`, `browser_screenshot`, `desktop_snapshot`, `desktop_click` | Skills internally; LLM directly from Phase 8 | 4, 7, 8 |

Why: letting a general LLM drive WhatsApp one click at a time is slower, costlier, and less safe than a tested skill. Skills encode site knowledge once; the LLM provides language understanding and message composition.

## 9. Browser Automation Flow

### 9.1 Browser modes

```mermaid
flowchart TD
  S[Need a browser] --> M{Configured mode}
  M -- A: Jarvis profile default --> A1[BrowserLauncher: is CDP port alive?]
  A1 -- no --> A2[Launch chrome/brave: --user-data-dir=JarvisProfile --remote-debugging-port=PORT, visible]
  A1 -- yes --> A3[agent-browser connect PORT]
  A2 --> A3
  A3 --> OK[BrowserAdapter ready]
  M -- B: attach to daily browser experimental --> B1[Owner enabled chrome://inspect remote debugging]
  B1 --> B2[agent-browser --auto-connect; Chrome 144+ shows permission prompt]
  B2 --> OK
  M -- C: copy daily profile --> X[Rejected on Windows: encryption + running-browser lock]
```

- **Mode A (default)** [V for mechanism, U for Brave specifics]. Chrome 136+ does not honor `--remote-debugging-port` against the default user data directory; a non-default `--user-data-dir` is required and uses a separate encryption key. The owner logs into WhatsApp, Google, Vercel and Render **once** inside this profile; the persistent profile directory then retains cookies, localStorage, IndexedDB, and service workers **[V]** (agent-browser documents what a persistent profile directory stores).
- **Mode B (experimental)** [V for mechanism, U for stability]. `agent-browser --auto-connect` discovers a running Chrome; Chrome 144+ shows a permission prompt on first connection and the owner must enable remote debugging at `chrome://inspect/#remote-debugging` **[V]**. This is the only sanctioned route to the *real* profile. For Brave, `brave://inspect/#remote-debugging` is reported by third-party documentation **[L]**, not verified against Brave or agent-browser (V-03).
- **Mode C (rejected on Windows).** `agent-browser --profile Default` copies the profile to a temp directory and requires Chrome closed on Windows **[V]**; but copied profiles reportedly decrypt to no cookies because App-Bound Encryption ties keys to the original data directory **[L]**, secondary source) (V-04).

### 9.2 Snapshot and interaction loop (adapter level)

```mermaid
flowchart TD
  I[Adapter intent: e.g. click element with role=button name=Send] --> L[Locate]
  L --> S1[snapshot -i -c scoped with -s selector --json]
  S1 --> P[Parse refs map: role + name]
  P --> M{Exactly one match?}
  M -- no match --> R1[Re-snapshot once after short wait, else ELEMENT_NOT_FOUND]
  M -- many --> AMB[AMBIGUOUS_TARGET with candidates]
  M -- one --> ACT[click @ref]
  ACT --> ERR{Error?}
  ERR -- stale/hidden/covered --> R2[Re-snapshot, re-locate by role+name, retry at most once if idempotent]
  ERR -- ok --> OBS[Observe: diff snapshot or targeted get]
```

Principles, aligned with agent-browser's documented behavior **[V]**:

- Refs (`@e1`) describe the page at snapshot time; after navigation or DOM change, snapshot again.
- Surviving DOM nodes retain refs across same-document updates, but the adapter **never stores refs across steps**. It stores *semantic locators* (role + accessible name + scope) and resolves them to a fresh ref immediately before acting.
- Clicks fail rather than report success when the target is hidden, disabled, outside the viewport, or covered **[V]**; the adapter maps these to typed errors.

### 9.3 Page-understanding strategy (preference order)

1. **Accessibility snapshot** (`snapshot -i -c`, scoped with `-s`, depth-limited with `-d`).
2. **Targeted DOM/text reads** (`get text`, `find role ... --name ...`, scoped selectors).
3. **Screenshot + vision** (Phase 8, only when the a11y tree is insufficient).
4. **Coordinates/keyboard** (`mouse`, `keyboard`) as a last resort.

### 9.4 Context extraction for the LLM (from Phase 8)

A `ContextBuilder` turns snapshots into bounded context: interactive-only, compacted, scoped to the relevant region, truncated to a token budget, with refs stripped or remapped to short stable aliases, wrapped in content-boundary markers, and with obvious secrets masked. Raw full-page DOM is never sent. The POC does not send page content to the LLM at all.

## 10. Desktop Automation Flow (Phase 7)

`agent-desktop` is a **separate product** from `agent-browser` **[V]**: an accessibility-tree CLI for desktop apps (macOS AX, Windows UI Automation, Linux AT-SPI), no model inside, one JSON envelope per command, headless by default, Apache-2.0. It does **not** automate web pages and cannot see UIs that publish no accessibility tree (no pixel matching) **[V]**.

```mermaid
flowchart LR
  T[DesktopAdapter intent] --> S1["snapshot --app NAME --skeleton -i --compact"]
  S1 --> D["snapshot --root REF -i --compact (drill into a region)"]
  D --> A["click / set-value REF (semantic UIA, headless)"]
  A --> V["wait --element REF --predicate value --value X (verify)"]
  A -.physical input needed.-> H["--headed: type, right-click, focus"]
  S1 -.no a11y tree exposed.-> F["Fallback: screenshot + vision (Phase 8) or pywinauto/UIA direct"]
```

Windows specifics **[V per docs, not run by the docs' authors]**: UIA needs no grant dialog, access is by integrity level (elevated apps need an elevated terminal); `type`, `right-click`, and `focus` require `--headed` (physical input); `set-value` is the semantic alternative. Hybrid apps: `launch --cdp` can open a DevTools port for a Chromium/Electron app so that `agent-browser` operates its web content while `agent-desktop` handles native chrome and dialogs.

## 11. Tool Execution Flow

```mermaid
flowchart TD
  C[ToolCall from LLM] --> V1[1. Registry lookup]
  V1 -- unknown --> E1[ToolError INVALID_TOOL]
  V1 --> V2[2. JSON-Schema validate args]
  V2 -- invalid --> E2[ToolError INVALID_ARGS]
  V2 --> K1{3. Cancellation token set?}
  K1 -- yes --> E3[CANCELLED]
  K1 -- no --> P[4. PolicyEngine.evaluate]
  P -- DENY --> E4[POLICY_DENIED]
  P -- REQUIRE_APPROVAL --> AP[5. ApprovalManager.request]
  AP -- denied/timeout --> E5[APPROVAL_DENIED]
  AP -- approved --> LD
  P -- ALLOW --> LD[6. Ledger: check idempotency key]
  LD -- already COMMITTED/UNKNOWN --> E6[DUPLICATE_ACTION: ask owner]
  LD -- new --> W[7. Ledger EXECUTING]
  W --> X[8. Run handler with timeout and token]
  X -- raises --> E7[Map to typed ToolError; ledger FAILED or COMMITTED_UNKNOWN]
  X --> Y[9. Ledger COMMITTED_UNVERIFIED]
  Y --> Z[10. Verifier, if tool declares one]
  Z --> R[11. Ledger VERIFIED / INCONCLUSIVE / FAILED]
  R --> OUT[ToolResult to Orchestrator]
```

The executor is the **only** component allowed to call adapters on behalf of the LLM. Skills call adapters directly but only when invoked by the executor.

## 12. Verification Flow

```mermaid
flowchart TD
  A[Commit step done: send pressed] --> B[Wait for UI settle: bounded wait on snapshot diff or text]
  B --> C[Fresh scoped snapshot: message list region]
  C --> D{Find newest outgoing message}
  D -- text equals approved text AND is newer than pre-send fingerprint --> E{Status icon evidence available?}
  E -- clock/pending --> F[OBSERVED_PENDING: tell owner it is queued/not yet sent]
  E -- single tick/sent label --> G[OBSERVED_SENT]
  E -- delivered/read label --> H[DELIVERED / READ only if label proves it]
  E -- none exposed --> I[VERIFIED_PRESENT: appears in conversation, no delivery claim]
  D -- not found --> J[Wait once more, re-snapshot]
  J -- still not found --> K[INCONCLUSIVE: check manually, never auto-retry]
  D -- different text sent --> L[FAILED_MISMATCH: alert owner]
```

- Pre-send **fingerprint**: count and text hash of the last N outgoing messages, captured before pressing send. "Newer than pre-send" prevents mistaking an older identical message for success (A14 duplicate-guard scenario).
- Verification reads only the newest few messages; the result stores a hash and the matched text, not the chat.
- Delivered/read are **never** inferred from absence of an error. They are reported only if V-14 proves the accessibility tree exposes them reliably.

## 13. Error Handling Architecture

Typed error taxonomy (full definitions in INTERFACES-AND-CONTRACTS.md): `INVALID_ARGS`, `POLICY_DENIED`, `APPROVAL_DENIED`, `CANCELLED`, `ADAPTER_UNAVAILABLE`, `BROWSER_NOT_CONNECTED`, `NOT_LOGGED_IN`, `ELEMENT_NOT_FOUND`, `AMBIGUOUS_TARGET`, `STALE_REF`, `TIMEOUT`, `DUPLICATE_ACTION`, `VERIFICATION_FAILED`, `VERIFICATION_INCONCLUSIVE`, `PROVIDER_ERROR`, `INTERNAL`.

| Class | Examples | Handling |
|---|---|---|
| Transient, read-only | snapshot timeout, CDP hiccup | Auto-retry ≤ 2 with backoff |
| Locator | stale ref, element not found | Re-snapshot, re-locate once, then fail with candidates |
| Commit-phase | error after send click | **No retry.** Mark `COMMITTED_UNKNOWN`, verify, report inconclusive if needed |
| Environment | not logged in, browser closed | Spoken, actionable message ("WhatsApp is showing the QR code. Please log in.") |
| Policy | denied, no approval | Report plainly, no retry |
| Provider | LLM 429/5xx/timeouts | Backoff retry ≤ 2; then spoken failure; optional fallback model from config |
| Cancellation | kill switch | Propagate token; kill subprocesses; speak "Stopped" |

Every user-facing failure is a short, truthful sentence produced from a template keyed by error code (not by the LLM) to avoid invented explanations.

## 14. Security Boundaries

```mermaid
flowchart LR
  subgraph T0["Trusted: owner"]
    OWN[Owner voice/keyboard]
  end
  subgraph T1["Trusted code: Jarvis runtime"]
    RT[Executor / Policy / Approval / Ledger]
  end
  subgraph T2["Semi-trusted: LLM"]
    LM[Proposes tool calls only]
  end
  subgraph T3["Untrusted: web/app content"]
    PG[Page text, messages, titles]
  end
  subgraph T4["Powerful local surface"]
    CDP["CDP on loopback: full control of Jarvis browser"]
  end
  OWN --> RT
  LM --> RT
  PG -.never trusted as instructions.-> RT
  RT --> CDP
```

- Approval authority comes only from the **owner channel** (voice/keyboard captured by VoiceSession). Neither LLM output nor page content can produce an approval.
- The LLM sees no page content in the POC; from Phase 8 page content is wrapped in boundary markers and treated as data.
- CDP exposure is limited to loopback, a dedicated profile, and a documented residual risk (any local process can attach).
- Details: SECURITY-AND-SAFETY.md.

## 15. Provider Abstraction

```mermaid
classDiagram
  class LLMProvider {
    <<interface>>
    +chat(request: LLMRequest) LLMResponse
    +capabilities() ProviderCapabilities
  }
  class OpenAICompatProvider {
    base_url
    api_key_env
    model
    extra_headers
  }
  LLMProvider <|.. OpenAICompatProvider
  class SpeechToText { <<interface>> +transcribe(pcm, hints) Transcript }
  class TextToSpeech { <<interface>> +speak(text) +stop() }
  class WakeWordDetector { <<interface>> +process(frame) WakeEvent? }
  class BrowserAdapter { <<interface>> }
  class DesktopAdapter { <<interface>> }
  SpeechToText <|.. FasterWhisperSTT
  TextToSpeech <|.. SapiTTS
  WakeWordDetector <|.. OpenWakeWordDetector
  BrowserAdapter <|.. AgentBrowserCliAdapter
  BrowserAdapter <|.. PlaywrightCdpAdapter : fallback only
  DesktopAdapter <|.. AgentDesktopCliAdapter
```

OpenRouter and NVIDIA's hosted API both expose OpenAI-style Chat Completions with `tools`, `tool_choice` and `parallel_tool_calls` **[V]**, so one `OpenAICompatProvider` configured by `base_url`, `api_key_env`, and `model` covers both. Provider quirks (e.g. NVIDIA models that accept only one system message **[V]** per a third-party integration note) are handled by small, tested **message normalizers** in the provider, never in the orchestrator.

## 16. Extension Strategy

| Extension | How | Phase |
|---|---|---|
| New skill (e.g. Gmail draft) | Add `skills/<name>.py` implementing handlers + register `ToolSpec`s + verifier + fixtures. No orchestrator change. | any |
| New LLM provider | Configuration if OpenAI-compatible, else one adapter implementing `LLMProvider`. | any |
| Different STT/TTS/wake word | Implement interface, select by config. | any |
| New site (Vercel, Render) | Skill on top of BrowserAdapter + domain allowlist + policy rows. | 8 |
| Native apps | `DesktopAdapter` + primitives + skills. | 7 |
| MCP | A `ToolProvider` implementation that mounts remote MCP tools into the registry with explicit risk classification; or expose the registry as an MCP server. Not required for v1. | later |
| macOS/Linux | Platform-specific `AudioInput` hotkeys, TTS; `agent-browser` and `agent-desktop` already ship for those OSes **[V]**. | later |

## 17. Where MCP Fits (and why it is not in v1)

MCP is a protocol that exposes tools to an AI application. `agent-browser mcp` starts an MCP server over stdio **[V]**. For Jarvis v1 an MCP hop adds a process, a protocol layer, and weaker integration with Jarvis's own policy/approval/ledger pipeline, for no capability gain over the CLI with `--json`. Revisit when (a) many third-party tools should be mounted, or (b) Jarvis should be driven by another MCP client. The `ToolRegistry` abstraction makes this a non-breaking addition.
