# Project Jarvis — Technology Evaluation and Decisions

| Field | Value |
|---|---|
| Version | 1.0 |
| Research date | 2026-12-13 (documentation snapshots retrieved the same day; agent-desktop docs show `lastUpdated: 2026-12-11`) |
| Evidence labels | **[V]** verified in docs/source, **[L]** likely, needs prototype, **[U]** unknown |

Licensing notes marked *(recalled)* come from general knowledge and were **not** re-verified in this research; Phase 0 must confirm them (task V-00 in the roadmap: record every dependency license).

---

## 1. Decision Summary

| ID | Decision | Status |
|---|---|---|
| D-01 | Python 3.11+, single process, asyncio | Final |
| D-02 | Thin in-house LLM provider layer over OpenAI-compatible Chat Completions; no LangChain/LangGraph | Final |
| D-03 | Bounded tool-calling loop; two tool tiers (skills, primitives); POC exposes skills only | Final |
| D-04 | Browser automation: `agent-browser` via CLI subprocess with `--json`, behind `BrowserAdapter`; Playwright-over-CDP adapter held in reserve | Final, gated by V-01, V-12 |
| D-05 | Default browser mode: Jarvis-owned dedicated persistent profile, visible, CDP attach (Mode A). Mode B experimental. Mode C rejected on Windows | Final for A; B/C pending V-03/V-04 |
| D-06 | Desktop automation: `agent-desktop` via CLI behind `DesktopAdapter`, Phase 7 | Final choice; behavior pending V-10 |
| D-07 | MCP not used in v1 | Final |
| D-08 | Voice: push-to-talk first, openWakeWord `hey_jarvis` second; faster-whisper STT; Windows SAPI TTS; half-duplex | Final choice; tuning pending V-07..V-09 |
| D-09 | Approval is deterministic phrase matching on owner channel; never LLM judgement | Final |
| D-10 | Two-phase consequential skills (`prepare`, then approved `commit`) bound by content hash | Final |
| D-11 | Append-only JSONL ledger and audit log; no database | Final |
| D-12 | Config: TOML (`tomllib`) + `.env`; pydantic v2 models | Final |
| D-13 | In the POC the LLM never receives page content | Final |
| D-14 | Domain allowlist enforced by Jarvis (agent-browser's own allowlist is unavailable in attach/profile modes) | Final |
| D-15 | Live tests only against the "Message yourself" chat | Final |
| D-16 | Kill switch: global hotkey + CLI command + voice phrase | Final |

---

## 2. Browser Automation: Agent Browser

### 2.1 What it is [V]

`agent-browser` (Vercel Labs, Apache-2.0) is a native **Rust CLI** that gives an AI agent a browser it can drive one command at a time. `snapshot` returns the page as compact text with a **ref** (`@e1`) per element; the agent acts on a ref, re-reads, and repeats. A **background daemon** (started by the first command) controls the browser over the **Chrome DevTools Protocol**; each `--session` gets its own daemon and browser. Native binaries ship for **Windows x64**, macOS (ARM64, x64), Linux. Install: `npm install -g agent-browser` then `agent-browser install` (downloads Chrome for Testing), or `npx agent-browser ...`. Sources: [README](https://github.com/vercel-labs/agent-browser), [docs](https://agent-browser.dev).

Relevant capabilities **[V]**: `open`, `snapshot` (`-i` interactive only, `-c` compact, `-d` depth, `-s` CSS-selector scope, `--json`), `click`, `fill`, `type`, `press`, `keyboard`, `hover`, `find role ... --name ...` (semantic locators), `wait`, `screenshot`, `get url/text`, `tab`, `frame`, `dialog`, `diff snapshot` (line-level accessibility-tree diff against the previous snapshot), `state save/load`, `session`, `profiles`, `connect`, `batch`, `mcp`, and security controls (`--action-policy`, `--confirm-actions`, `--content-boundaries`, `--allowed-domains`).

### 2.2 Answers to the 13 specific questions

| # | Question | Answer | Evidence |
|---|---|---|---|
| 1 | Connect to an already-running Chrome? | **Yes**, via CDP: `agent-browser connect 9222` / `--cdp 9222` / `--auto-connect`. `connect` waits up to 2 s for the port. | **[V]** [cdp-mode](https://agent-browser.dev/cdp-mode) |
| 2 | Connect to an already-running Brave? | Mechanically Brave is Chromium and agent-browser lists Brave among supported browsers for **profile reuse** and **executable discovery**. Attaching to a running Brave over CDP has **no explicit documentation** in agent-browser. Third-party docs reference `brave://inspect/#remote-debugging`. | Profile reuse/executable: **[V]** [sessions](https://agent-browser.dev/sessions), [chrome engine](https://agent-browser.dev/engines/chrome). Brave CDP attach: **[L]** (V-02, V-03) |
| 3 | Control the browser I am currently using? | **Only if it exposes CDP.** Chrome 136+ ignores `--remote-debugging-port` when run against the **default** user data dir; a non-default `--user-data-dir` is required. The sanctioned route for the real profile is the `chrome://inspect/#remote-debugging` toggle plus Chrome 144+'s permission prompt, then `--auto-connect`. | **[V]** [Chrome blog](https://developer.chrome.com/blog/remote-debugging-port), [CDP mode](https://agent-browser.dev/cdp-mode), [Chrome DevTools frontend docs](https://chromium.googlesource.com/devtools/devtools-frontend/+show/main/for_agents/docs/advanced-usage.md) |
| 4 | Preserve existing logins/cookies? | Three ways: (a) attach to the live browser (Mode B) - keeps everything; (b) `--profile <name>` copies a Chrome profile to a temp dir (read-only snapshot) - **but on Windows copied cookies reportedly do not decrypt** (App-Bound Encryption tied to original data dir); (c) a **persistent profile directory** that Jarvis logs into once (Mode A) - preserves cookies, localStorage, IndexedDB, service workers, cache. | (a) **[V]**; (b) copy mechanism **[V]**, decryption failure **[L]** secondary source [browser-use PR](https://github.com/browser-use/desktop/pull/419), V-04; (c) **[V]** [sessions](https://agent-browser.dev/sessions) |
| 5 | Access existing tabs? | Yes when attached via CDP: `tab`/`tab list`; each session binds to a tab by CDP target id; `--pin-tab` makes the binding strict (`tab_gone`/`tab_locked` errors). | **[V]** [sessions](https://agent-browser.dev/sessions) |
| 6 | See the browser while Jarvis controls it? | Yes: `--headed` (agent-browser launches visible) or attach to any visible browser. Headed and user-attached browsers are exempt from the daemon's default one-hour idle timeout. | **[V]** [sessions](https://agent-browser.dev/sessions), [chrome engine](https://agent-browser.dev/engines/chrome) |
| 7 | Requires CDP? | The default Chrome-family engine is driven over CDP. Alternative engines (Lightpanda, Obscura), iOS Simulator, and cloud providers exist but are irrelevant here. | **[V]** README |
| 8 | What must be enabled for CDP? | Launch the browser with `--remote-debugging-port=<port>` **and** a non-default `--user-data-dir` (Mode A), **or** enable `chrome://inspect/#remote-debugging` and approve the prompt (Mode B, Chrome 144+). | **[V]** |
| 9 | Launch a separate visible browser with a persistent profile? | Yes: `agent-browser --profile <path> --headed open <url>` (agent-browser launches it), or Jarvis launches the browser itself and attaches (preferred, see 2.4). | **[V]** |
| 10 | Does that profile stay logged into WhatsApp, Google, Vercel, Render between sessions? | The profile directory persists cookies/storage **[V]**. Whether each *site* honors the persisted session is a site property: WhatsApp Web linked-device sessions persist in IndexedDB/localStorage but WhatsApp can log the device out remotely; Google/Vercel/Render may re-challenge on a new device. **Unverified per-site**; V-01 tests this over several restarts. | **[V]** mechanism / **[U]** per-site |
| 11 | Limitations of copying/reusing browser profiles? | Chrome must be closed on Windows before `--profile <name>`; copy excludes caches; copy is read-only snapshot (original untouched); live sessions diverge after copying; cookie decryption on Windows likely fails (ABE); and Chromium holds a `SingletonLock` per user-data-dir so a second browser on the same dir is absorbed into the first instance and the debug port never binds. | **[V]** sessions doc; **[L]** ABE and lock behavior from third-party sources ([Hermes plugin doc](https://hermes-agent.nousresearch.com/marketplace/hermes-plugin-chrome-profiles)) |
| 12 | What happens when the browser closes/restarts? | CDP connection drops; subsequent commands fail until reconnected. With `--restore` + `--session`, agent-browser saves cookies/localStorage to `~/.agent-browser/sessions/` on close and periodically (default every 30 s) and restores on launch. With a Jarvis-owned persistent profile, the browser state itself survives. State files contain tokens in plaintext unless `AGENT_BROWSER_ENCRYPTION_KEY` (AES-256-GCM) is set. | **[V]** [sessions](https://agent-browser.dev/sessions) |
| 13 | Security implications of exposing CDP? | `--remote-debugging-port` exposes **full browser control on localhost to any local process**; agent-browser's own docs warn "only use on trusted machines". Chrome restricted it on default profiles because infostealers use it to extract cookies. Mitigation: dedicated profile, loopback only, short-lived browser where practical, no sensitive accounts in the Jarvis profile, audit log. | **[V]** [sessions](https://agent-browser.dev/sessions), [Chrome blog](https://developer.chrome.com/blog/remote-debugging-port) |

### 2.3 Important finding: security controls vs. attach modes [V]

agent-browser's `--allowed-domains` is **rejected** with `--cdp`, `--auto-connect`, `--profile`, `--restore`, `--state`, and raw Chrome args ([security](https://agent-browser.dev/security)). Jarvis therefore **implements its own domain allowlist** in the `BrowserAdapter` (check target host before `open`/`click`-navigations, verify `get url` after navigation, abort and close tab on violation). Action policy (`--action-policy`, `--confirm-actions`) and content boundaries are separate controls; whether they apply to CDP-attached sessions is task V-13.

### 2.4 Final browser decision

| Mode | Description | Verdict |
|---|---|---|
| **A. Jarvis profile (default)** | Jarvis starts Chrome or Brave itself with `--user-data-dir=<JarvisProfile> --remote-debugging-port=<port>`, visible, detached from Jarvis's lifetime; then `agent-browser connect <port>`. Owner logs in once. | **Adopt.** Works within Chrome 136+ rules; separate encryption key; browser outlives the agent-browser daemon; identical code path for Chrome and Brave binaries. |
| A′. agent-browser launches | `agent-browser --profile <path> --headed --executable-path <chrome-or-brave> open ...` | Fallback if A's launcher is problematic. Browser lifetime tied to daemon. |
| **B. Attach to daily browser** | Owner enables `chrome://inspect/#remote-debugging`, approves prompt; `--auto-connect` | **Optional, experimental**, off by default. Gives "use my real logged-in browser" literally, at the cost of prompts, loopback exposure of the real profile, and unverified Brave behavior. |
| C. Copy daily profile | `--profile Default` | **Reject on Windows** pending V-04 evidence. |

Honest summary for the owner: *you cannot, on current Chrome, simply turn on a debugging flag on the profile you already use and have Jarvis drive it without extra steps. You log into your key sites once in the Jarvis profile (a normal visible Chrome/Brave window), and that persists.*

### 2.5 Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| Playwright (Python) `connect_over_cdp` | Mature, rich API, Python-native, good async | No ref/snapshot ergonomics for LLMs by default; you build snapshot filtering yourself; heavier dependency | **Reserve adapter** if agent-browser fails V-gates |
| Selenium | Ubiquitous | Weaker for CDP attach and a11y snapshots | Reject |
| Chrome DevTools MCP / Playwright MCP | MCP-native | Extra protocol layer, less control over policy pipeline; Chrome DevTools MCP also needs chrome://inspect flow | Reject for v1 |
| WhatsApp unofficial libraries (whatsapp-web.js, Baileys) | No browser | Reverse-engineered protocols; higher account risk; breaks the "operate the real UI" vision | Reject |
| `whatsplay` (Playwright + WhatsApp Web selectors) | Shows data-testid/aria-label selectors exist | Third-party selectors that rot; its own persistent profile; not the architecture we want | Reference only for selector ideas |
| Computer-vision-only control | UI-agnostic | Slow, costly, brittle for text-heavy UIs | Fallback (Phase 8) |

### 2.6 Windows compatibility, licensing, performance, complexity

- Windows x64 native binary **[V]**; Node.js only to install. Build-from-source needs Node 24+, pnpm 11+, Rust (not needed for us).
- **Apache-2.0** **[V]**.
- Performance: daemon keeps the browser open "so each step is one short shell call" **[V]**. Per-command process spawn overhead on Windows is unmeasured (V-12); `batch` exists to amortize.
- Integration complexity: **low-medium**. Parse `--json` output; map errors; manage subprocess lifetime and cancellation.
- Risk: fast-moving project (858 commits, 175 open issues at research time); pin the version and verify `--json` schemas in tests.

---

## 3. Desktop Automation: Agent Desktop

### 3.1 What it is [V]

[`agent-desktop`](https://agent-browser.dev/desktop) (Vercel Labs, Apache-2.0, npm `agent-desktop`): a CLI and C library that reads the **OS accessibility tree** of desktop apps and returns JSON; every actionable element gets a **ref**; the loop is snapshot → act → re-read. It is "a tool that agents call", has **no model inside**, "does not automate web pages", and "cannot see a UI that publishes no accessibility tree" since it "does not match pixels". 61 commands, same names on all platforms; four (`key-down`, `key-up`, `mouse-down`, `mouse-up`) fail closed everywhere.

Windows: requires **Windows 10 1809+** (x64/ARM64), run in the **signed-in user's interactive desktop**; uses **UI Automation**; no grant dialog, access governed by integrity level (elevated target windows need an elevated terminal; elevated and non-elevated runs cannot share a state root). Headless by default: "ref actions are semantic UIA calls" without moving the pointer or taking focus, **except** `type`, `right-click`, `double-click`, `triple-click`, `focus`, and popups that need physical input, which require `--headed`. `set-value` is the semantic write alternative. A covered window can be driven headless; minimized controls report offscreen. Sandboxes are not available on Windows yet.

Caveat **[V]** from the docs themselves: *"The Windows behavior here is checked against the Windows adapter, its tests, and the Windows skill; it was not run for these docs."* So Windows behavior is **[L]** until V-10.

### 3.2 Distinguishing the three concepts

| Concept | What it is | Relation |
|---|---|---|
| **agent-browser** | Browser automation CLI over CDP | Operates web pages |
| **agent-desktop** | Desktop accessibility CLI over UIA/AX/AT-SPI | Operates native app controls, browser *chrome* and OS dialogs; not web page content |
| **MCP** | A protocol for exposing tools to AI apps | Neither product requires it; `agent-browser mcp` is an optional wrapper |

Vercel's own guidance: use browser automation for web pages and desktop automation for native controls; for Chromium/Electron apps you launch, `agent-desktop launch --cdp` can open a DevTools port that agent-browser connects to ([Vercel guide](https://vercel.com/i/browser-vs-desktop-automation)).

### 3.3 Integration recommendation

A separate `DesktopAdapter` interface, with `AgentDesktopCliAdapter` implemented in Phase 7. Same locator philosophy as the browser adapter (role + name + scope, fresh refs per action). No code sharing beyond shared contract types. Desktop skills are added only after the POC passes.

### 3.4 Alternatives

| Option | Notes | Verdict |
|---|---|---|
| `pywinauto` / `uiautomation` (Python UIA wrappers) | Python-native, mature; more code to maintain | Fallback if agent-desktop misses controls |
| `pyautogui` | Coordinates and keystrokes; blind | Last-resort input only |
| Screenshot + VLM computer use | Handles inaccessible UIs; slow/costly | Phase 8 fallback |

---

## 4. Voice Stack

### 4.1 Wake word: openWakeWord

- **[V]** Open-source, pre-trained English models including **"hey jarvis"**; Python API (`Model(wakeword_models=["hey jarvis"])`); default threshold 0.5 with per-environment tuning advised; optional Silero VAD gating (`vad_threshold`); 16-bit 16 kHz PCM input ([repo](https://github.com/dscripka/openWakeWord)).
- **[V]** On **Windows the ONNX runtime is used** (no modern tflite wheels) ([releases](https://github.com/dscripka/openwakeword/releases)).
- **[V] Licensing:** code is Apache-2.0; the **pre-trained models are CC BY-NC-SA 4.0 (non-commercial)** because of training-data licensing ([model card](https://huggingface.co/davidscripka/openwakeword)). Fine for a personal, non-commercial assistant; **blocks commercial redistribution** unless you train your own model.
- **[L]** Third-party experience reports "varying results at distance" for hey_jarvis ([pub.dev package notes](https://pub.dev/packages/wake_word_flutter)); the project itself targets <5% false-reject and <0.5/hour false-accept *with threshold tuning*. Hence PTT first (V-08).

| Alternative | Pros | Cons |
|---|---|---|
| Picovoice Porcupine | Strong accuracy, small | Commercial licensing/access key, custom words need console |
| Whisper-always-on | Simple | Wasteful; no wake semantics; privacy/CPU |
| Windows speech recognition | Built-in | Not a programmable always-listening wake service **[L]**; **Win+H voice typing must not be assumed to be an API** |
| Push-to-talk | Simplest, most reliable | Needs a hand | 

**Decision:** PTT hotkey (Phase 2a) + openWakeWord `hey_jarvis` (Phase 2b), behind `WakeWordDetector`.

### 4.2 Speech-to-text: faster-whisper

- **[V]** CTranslate2 reimplementation of Whisper; FFmpeg not required (PyAV bundles decoding); CPU `int8` supported; GPU needs CUDA 12 + cuDNN 9 libraries (on Windows via NVIDIA installers or Purfview's standalone libs); batched inference; Distil-Whisper checkpoints compatible; published benchmark: small model on CPU about 1m42s for 13 minutes of audio at int8 (about 7.6× real-time on that hardware) ([repo](https://github.com/SYSTRAN/faster-whisper), [PyPI](https://pypi.org/project/faster-whisper)).
- License: MIT *(recalled)*. Whisper weights MIT *(recalled)*.
- **Model plan:** start with `small.en` or `base.en` on CPU `int8`; try `distil-*` if GPU available; evaluate on the owner's voice (V-09). Pass an `initial_prompt` containing the contact names; the library also supports hotwords *(recalled; verify in V-09)*.
- **Alternatives:** Windows Speech APIs (WinRT `SpeechRecognizer`/SAPI recognition) - lower accuracy on open vocabulary **[L]**, more Windows-specific plumbing, not researched in depth; `whisper.cpp` - similar speed on CPU, C++ bindings; cloud STT (Deepgram, OpenAI) - better accuracy possible but leaves the machine; keep as optional provider behind the same interface.

**Decision:** local faster-whisper, replaceable.

### 4.3 Text-to-speech

| Option | License | Offline | Windows | Notes |
|---|---|---|---|---|
| **Windows SAPI5 via `pyttsx3`** | MPL-2.0 | Yes | Native | Simplest. A third-party note reports a `pyttsx3 2.99` SAPI5 bug where only the first `runAndWait()` produces audio ([md-tts](https://github.com/jmponcebe/md-tts)) → V-07 |
| SAPI directly (PowerShell `System.Speech` subprocess or `pywin32` COM) | n/a | Yes | Native | Out-of-process speech is trivially cancellable by killing the process |
| Piper (`piper-tts` ≥1.3 at `OHF-Voice/piper1-gpl`) | **GPL-3.0** | Yes | pip wheel | Better voices; GPL obligations only matter if you distribute; fine for personal use |
| edge-tts | LGPL-2.1 | **No** (calls Microsoft service) | Yes | Good voices, but sends text to a cloud service |
| Kokoro | Apache-2.0 (per index table) | Yes | Heavier | Optional quality upgrade later |

**Decision:** `TextToSpeech` interface; default `SapiTTS` implemented as in-process `pyttsx3` **if** V-07 passes the multi-utterance and stop tests, otherwise as out-of-process SAPI. Piper is the first quality upgrade.

### 4.4 Voice activity detection

Silero VAD (bundled with openWakeWord as optional **[V]**; faster-whisper also documents a VAD filter) for end-of-speech detection; a simple energy-based fallback for tests. Implementation choice recorded in the stage that builds `Recorder`.

---

## 5. LLM Layer

### 5.1 Provider facts [V]

- **OpenRouter:** OpenAI-compatible; tool calling via `tools`, `tool_choice` (`auto|none|required|{function}`), `parallel_tool_calls`; models filtered by `supported_parameters=tools`; per-endpoint `tool_choice` support flags; tool-call error rates surfaced per model ([tool calling](https://openrouter.ai/docs/guides/features/tool-calling), [models API](https://openrouter.ai/docs/guides/overview/models)). The `tools` parameter must be sent on every request in the loop.
- **NVIDIA API (build.nvidia.com):** OpenAI-compatible `https://integrate.api.nvidia.com/v1/chat/completions`, `Authorization: Bearer $NVIDIA_API_KEY`, `tools`, `tool_choice`, `parallel_tool_calls` ([API reference](https://build.nvidia.com/nim/nemotron-3.5-bolt-e4b/apireference)); NIM docs describe OpenAI-compatible tool calling with parser caveats on self-hosted backends ([NIM tool calling](https://docs.nvidia.com/nim/large-language-models/latest/advanced-use-cases/tool-calling-and-mcp.html.md)). A third-party integration notes some NIM-hosted open models accept only a single system message ([docker-agent provider note](https://docs.docker.com/ai/docker-agent/providers/nvidia.md)).
- **Model quality varies; tool-call reliability varies per model and per upstream provider.** Do not hard-code a "best" model. Phase 2 includes an evaluation (V-11) over a golden prompt set, producing a ranked shortlist in config.

### 5.2 Direct API vs. frameworks

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| **Direct, thin provider layer + own loop** | Minimal dependencies; full control of safety gates; ~one file per provider; easy tests with fakes | Must write retry/normalization (small) | **Adopt** |
| LangChain | Many integrations | Heavy abstraction; churn; hides the exact point where policy/approval must intervene | Reject |
| LangGraph | Durable graph execution, checkpoints, human-in-the-loop primitives | Introduces graph concepts and persistence for a flow of ~6 steps; real value appears for long-running, resumable, branching workflows | **Defer.** Trigger to reconsider: tasks that must survive process restarts, or complex multi-branch plans (Phase 8+) |
| LiteLLM-style gateway | One interface for many providers | Another dependency/proxy; OpenRouter already provides the multiplexing | Optional later |
| Pydantic AI / Agents SDKs | Structured outputs, tool loops | Overlaps with our executor/policy pipeline | Not needed |

**Decision:** Python client over the `openai` SDK **or** `httpx` (implementer's choice, recorded in an ADR) with `base_url` configuration; internal neutral message/tool types; no framework.

### 5.3 Why two-phase tools instead of an LLM "plan" step

A separate planner multiplies LLM calls and failure points. The loop already plans one step at a time with fresh evidence, which is what we want for dynamic UIs.

---

## 6. Orchestration, Config, Logging, Testing Tools

| Area | Choice | Alternatives | Rationale |
|---|---|---|---|
| Models/validation | **pydantic v2** | dataclasses + jsonschema | One definition → runtime validation + JSON Schema for tool specs |
| Config | **`tomllib` + `.env`** (python-dotenv) | YAML, pydantic-settings | stdlib TOML; simple |
| Logging | stdlib `logging` + JSON formatter; separate JSONL audit writer | structlog, loguru | Fewer dependencies; adequate |
| Fuzzy matching | `rapidfuzz` | difflib | Speed/quality for name matching |
| Audio I/O | `sounddevice` | PyAudio | Maintained, wheels on Windows (verify) |
| Global hotkeys | `keyboard` or `pynput` | Win32 `RegisterHotKey` via ctypes | Decide in V-15 (admin/elevation behavior) |
| HTTP | `httpx` | requests | async |
| Tests | `pytest`, `pytest-asyncio`, `pytest-timeout`, `syrupy` (optional snapshots) | unittest | Standard |
| Lint/type | `ruff`, `mypy` (or pyright) | flake8 | Standard |
| Packaging | `pyproject.toml` with `uv` or `pip` | poetry | Simple |

---

## 7. MCP Decision

Not used in v1 (see ARCHITECTURE.md §17). `agent-browser mcp` exists **[V]** if later desired. The `ToolRegistry` supports a future `ToolProvider` plugin.

---

## 8. Decision Matrix

Scores 1 (poor) to 5 (excellent). Weights reflect the POC: reliability and simplicity dominate.

| Criterion (weight) | agent-browser (CDP) | Playwright (CDP) | agent-desktop | pywinauto | openWakeWord | PTT | faster-whisper | Win SAPI STT | SAPI TTS | Piper | Direct LLM layer | LangGraph |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Fit to requirement (3) | 5 | 4 | 5 | 4 | 4 | 5 | 5 | 2 | 4 | 4 | 5 | 3 |
| Windows maturity (3) | 4 | 5 | 3 (**[L]**) | 5 | 4 | 5 | 4 | 5 | 5 | 4 | 5 | 5 |
| LLM-friendliness (2) | 5 | 3 | 5 | 2 | n/a | n/a | n/a | n/a | n/a | n/a | 4 | 4 |
| Simplicity (3) | 4 | 3 | 4 | 3 | 3 | 5 | 4 | 3 | 5 | 3 | 5 | 2 |
| Licensing for personal use (1) | 5 | 5 | 5 | 4 | 3 (NC models) | 5 | 5 | 5 | 5 | 3 (GPL) | 5 | 5 |
| Replaceability (2) | 4 | 4 | 4 | 4 | 4 | 5 | 5 | 4 | 5 | 5 | 5 | 3 |
| **Weighted total (/70)** | **62** | 55 | **59** | 52 | 50 | 66 | 60 | 49 | 63 | 52 | 68 | 49 |

Totals are Σ(weight × score) over the six criteria (max 70); "n/a" cells were scored 3 (neutral) in the totals; the PTT column uses 5/5/3/5/5/5. Weights sum to 14. Columns compare *within* a category (browser: agent-browser vs Playwright; desktop: agent-desktop vs pywinauto; wake: openWakeWord vs PTT; STT: faster-whisper vs Win SAPI STT; TTS: SAPI vs Piper; orchestration: direct layer vs LangGraph). Cross-category comparison is meaningless. The scores support the choices; they do not replace Phase 0 validation. Note that PTT outscores openWakeWord, which is exactly why PTT ships first.

---

## 9. Dependency Inventory (initial)

| Package | Purpose | Phase | License | Verified? |
|---|---|---|---|---|
| `agent-browser` (npm) | Browser CLI | 4 | Apache-2.0 | **[V]** |
| `agent-desktop` (npm) | Desktop CLI | 7 | Apache-2.0 | **[V]** |
| `openwakeword` | Wake word | 2 | code Apache-2.0; models CC BY-NC-SA 4.0 | **[V]** |
| `faster-whisper` | STT | 2 | MIT | *(recalled)* |
| `pyttsx3` | SAPI TTS | 2 | MPL-2.0 | **[V]** (index table) |
| `sounddevice` | Audio | 2 | MIT | *(recalled)* |
| `openai` or `httpx` | LLM HTTP | 3 | Apache-2.0 / BSD | *(recalled)* |
| `pydantic`, `rapidfuzz`, `python-dotenv` | Core | 1 | MIT / MIT / BSD | *(recalled)* |
| `pytest`, `pytest-asyncio`, `ruff`, `mypy` | Dev | 1 | permissive | *(recalled)* |

---

## 10. References

1. agent-browser repository: https://github.com/vercel-labs/agent-browser
2. agent-browser CDP mode: https://agent-browser.dev/cdp-mode
3. agent-browser sessions/profiles/persistence: https://agent-browser.dev/sessions
4. agent-browser snapshots: https://agent-browser.dev/snapshots ; diffing: https://agent-browser.dev/diffing
5. agent-browser security: https://agent-browser.dev/security
6. agent-browser Chrome engine page: https://agent-browser.dev/engines/chrome
7. agent-desktop overview: https://agent-browser.dev/desktop ; Windows page: https://agent-browser.dev/desktop/platforms/windows ; Windows skill: https://raw.githubusercontent.com/vercel-labs/agent-desktop/main/skills/agent-desktop-windows/SKILL.md
8. Vercel, browser vs desktop automation: https://vercel.com/i/browser-vs-desktop-automation
9. Chrome, changes to remote debugging switches: https://developer.chrome.com/blog/remote-debugging-port
10. Chrome DevTools frontend agent docs (chrome://inspect remote debugging, loopback warning): https://chromium.googlesource.com/devtools/devtools-frontend/+show/main/for_agents/docs/advanced-usage.md
11. Third-party corroboration: Hermes Chrome-profiles plugin doc https://hermes-agent.nousresearch.com/marketplace/hermes-plugin-chrome-profiles ; trycua issue https://github.com/trycua/cua/issues/2916 ; browser-use PR https://github.com/browser-use/desktop/pull/419 ; OpenClaw existing-session docs https://docs.openclaw.ai/tools/browser/existing-session.md
12. Brave remote-debugging setting PR (2019, may be outdated): https://github.com/brave/brave-core/pull/4044
13. openWakeWord: https://github.com/dscripka/openWakeWord ; models/license: https://huggingface.co/davidscripka/openwakeword
14. faster-whisper: https://github.com/SYSTRAN/faster-whisper ; https://pypi.org/project/faster-whisper
15. TTS library overview: https://exa.ai/exapedia/python-text-to-speech-libraries.md ; Piper: https://github.com/OHF-Voice/piper1-gpl
16. OpenRouter tool calling: https://openrouter.ai/docs/guides/features/tool-calling
17. NVIDIA API reference: https://build.nvidia.com/nim/nemotron-3.5-bolt-e4b/apireference ; NIM tool calling: https://docs.nvidia.com/nim/large-language-models/latest/advanced-use-cases/tool-calling-and-mcp.html.md
18. WhatsApp Web automation reference (selector ideas only): https://pypi.org/project/whatsplay/
