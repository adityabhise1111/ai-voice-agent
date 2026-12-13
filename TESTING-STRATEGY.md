# Project Jarvis — Testing Strategy

| Field | Value |
|---|---|
| Version | 1.0 |
| Principle | **Test without real external actions by default.** Real WhatsApp, real microphone, real LLM are opt-in `live` tests. |

---

## 1. Test Pyramid and Markers

| Layer | Marker | Runs in CI-like default run? | Needs |
|---|---|---|---|
| Unit | `unit` | Yes | Nothing external |
| Contract/fake-conformance | `contract` | Yes | Fakes |
| Integration (in-process, fakes at the edges) | `integration` | Yes | Fixtures, local HTTP server |
| Browser-local (real browser, local mock site) | `browser_local` | Manual/opt-in | Chrome/Brave + agent-browser installed |
| Audio-fixture | `audio` | Opt-in | WAV fixtures, models downloaded |
| LLM-live | `llm_live` | Opt-in | API key |
| WhatsApp-live | `whatsapp_live` | Opt-in, **self-chat only** | Logged-in Jarvis profile |
| Desktop-local | `desktop_local` | Opt-in (Phase 7) | agent-desktop installed, Windows desktop session |
| End-to-end POC | `e2e` | Opt-in | Everything |

Default command: `pytest -m "not browser_local and not audio and not llm_live and not whatsapp_live and not desktop_local and not e2e"`. Every phase's Definition of Done lists the markers that must pass.

Tooling: `pytest`, `pytest-asyncio`, `pytest-timeout` (default 30 s per test; live tests 120 s), `ruff`, `mypy`. Coverage target for `safety/`, `tools/executor`, `agent/`, `contracts/`: **≥ 90% line coverage and 100% of ErrorCode paths exercised**; elsewhere ≥ 75%.

## 2. Fakes (delivered with contracts, Stage S2)

| Fake | Behavior |
|---|---|
| `FakeClock` | Controllable time for TTL/timeouts |
| `FakeAudioInput` | Replays WAV fixtures as frames |
| `FakeWakeWordDetector` | Fires on scripted frame indices |
| `FakeSTT` | Returns scripted transcripts keyed by utterance id; can inject delay/low confidence |
| `FakeTTS` | Records spoken text; can simulate long speech and honor `stop()` |
| `FakeOwnerChannel` | Scripted owner replies per prompt; can simulate silence/timeout/unclear |
| `ScriptedLLMProvider` | Returns a pre-programmed sequence of `LLMResponse` (tool calls/text); asserts on received messages |
| `FakeBrowserAdapter` | State machine over **snapshot fixtures** (see §5); supports failure injection (stale ref, block, timeout) |
| `FakeBrowserLauncher` | Reports alive/dead |
| `FakeDesktopAdapter` | Same pattern (Phase 7) |
| `FakeLedger` / in-memory ledger | For isolation; the real JSONL ledger has its own tests |

Contract tests assert each real implementation and its fake satisfy the same behavioral suite (e.g. `test_browser_adapter_contract.py` is parameterized over `FakeBrowserAdapter` and, when marked, the real adapter).

## 3. Unit Tests (by module)

| Module | Must test |
|---|---|
| `config` | TOML parse, defaults, missing env var error message, secret never echoed, invalid ranges |
| `contracts` | Model validation, `extra=forbid`, hash canonicalization of `content_sha256` (stable across whitespace/Unicode normalization rules defined in spec), enum completeness |
| `safety.policy` | Rule ordering, deny > require_approval > allow, wildcard tool match, domain conditions, L3 default deny |
| `safety.approvals` | Matcher exhaustive phrase table, case/punctuation, long mixed utterances → UNCLEAR, edit phrase, timeouts, hash mismatch rejection |
| `safety.ledger` | Append-only writes, idempotency, duplicate window, recovery marks INCONCLUSIVE, concurrent-writer safety (file lock), corrupt-line tolerance |
| `safety.killswitch` | Token trip propagates to callbacks, thread-safety, idempotent cancel |
| `safety.redaction` | API-key/Bearer/token patterns, nested dicts, false-positive guard on names |
| `tools.registry` | Duplicate names, schema validity, `llm_tools()` excludes non-exposed |
| `tools.executor` | Pipeline order (spy-based), each ErrorCode path, timeout, cancellation mid-run, commit flag → ledger transitions, verifier invoked only when declared |
| `llm.openai_compat` | Request building, message normalization (`single_system_message_only`), tool-call parsing incl. malformed JSON, 429/5xx mapping, timeout → `PROVIDER_ERROR(retryable)`, no secrets in logs |
| `agent.orchestrator` | Step/time budgets, sequential tool execution, repair of invalid args (max 2), early termination codes, template-based failure speech, ambiguity loop, last-task summary |
| `voice.recorder` | Endpointing with synthetic PCM (speech/silence patterns), max length, cancellation |
| `voice.session` | State machine transitions (table-driven from ARCHITECTURE §7), half-duplex muting, kill switch in every state |
| `adapters.browser.parser` | `snapshot --json` parsing incl. unknown fields tolerated, truncation flag, refs map to `RefInfo` |
| `adapters.browser.locator` | Resolve by role+name, regex, nth, zero/one/many matches → typed errors |
| `adapters.browser.allowlist` | Subdomains, look-alike hosts (`web.whatsapp.com.evil.example`), ports, `about:blank`, `data:` URLs denied |
| `adapters.browser.cli` | Subprocess argument construction (no shell, quoting), error JSON → ErrorCode mapping, timeouts kill child |
| `skills.whatsapp.matching` | Name normalization (case, diacritics, honorifics), exact/prefix/fuzzy scoring, margin logic, group exclusion, section filtering |
| `skills.whatsapp.compose_checks` | Pre-send checks (header mismatch, composer non-empty, text mismatch) |
| `verification.whatsapp` | Matrix over fingerprints: new message present, old identical message only, different text, pending icon, none |

## 4. Integration Tests

| Test | Setup | Assertion |
|---|---|---|
| `test_executor_with_policy_and_ledger` | Real executor/policy/ledger, fake handlers | Full pipeline order, ledger states, audit events |
| `test_whatsapp_flow_fake_browser` | `FakeBrowserAdapter` replaying fixtures; `ScriptedLLMProvider`; `FakeOwnerChannel` | Happy path, ambiguity path, deny path, timeout path, expired pending action, duplicate path |
| `test_orchestrator_voice_session_text_mode` | Real orchestrator + VoiceSession with `FakeSTT/FakeTTS` | Spoken outputs exactly match templates; approval prompt contains recipient and exact text |
| `test_kill_switch_during_each_state` | Table of states | Nothing sent; "stopped" message is truthful per ledger |
| `test_audit_reconstructs_run` | Run happy path | Replaying audit log yields timeline with all required kinds in order |
| `test_provider_swap` | Same scenario against two `OpenAICompatProvider` configs using recorded HTTP fixtures (OpenRouter-shaped, NVIDIA-shaped) | Orchestrator unchanged; identical tool calls executed |
| `test_config_driven_wiring` | Different configs | Correct implementations chosen; no code changes |

## 5. Browser Automation Tests

### 5.1 Fixtures
- **Snapshot fixtures** (`tests/fixtures/snapshots/whatsapp/*.json|txt`): captured in Phase 4 from the real WhatsApp Web via `agent-browser snapshot -i -c --json` with **personal data scrubbed** (names replaced by deterministic fake names, numbers removed). One fixture per UI state: QR/login screen, chat list idle, search with 0/1/2+ results, chat open (header + composer), composer with text, message list before/after send, pending/sent indicators if exposed, error toasts.
- A **fixture-regeneration script** (`scripts/capture_whatsapp_fixtures.md` procedure + helper) lets the owner refresh fixtures when WhatsApp changes; a **selector health check** (Phase 6) compares live snapshots against expected role/name anchors and warns loudly.

### 5.2 Local mock site (`browser_local`)
A tiny static page served from `tests/fixtures/site/` imitating the accessibility structure the skill depends on (search box role=textbox name=Search, results list, chat header, composer role=textbox, Send button, message list with outgoing/incoming). It runs with the **real** `agent-browser` + real Chrome/Brave via CDP to test: launcher, connect/disconnect, snapshot → locator → click/fill/type/press, stale-ref recovery (the page re-renders after typing), covered-element failure, navigation allowlist (links to another origin are blocked), tab handling, daemon cancellation (kill child mid-command). It never contacts WhatsApp. Add a deliberately dynamic list (re-render, reorder) to test re-acquisition.

### 5.3 Real-site tests (`whatsapp_live`)
Only against the owner's **"Message yourself"** chat (D-15): search for own name; open; type; send; verify. They validate selectors/behaviors and the V-05/V-06/V-14 assumptions. The test harness refuses to run if the resolved chat header is not the self-chat.

### 5.4 Failure injection (adapter and skill)
Browser closed mid-flow; CDP port dead; logged-out (QR) page; WhatsApp slow load (spinner); search returns only message hits; header mismatch after open; composer retains old draft; click blocked by overlay/toast; snapshot timeout; agent-browser binary missing; version mismatch (JSON shape change).

## 6. Desktop Automation Tests (Phase 7)

- Unit: parser for `agent-desktop` JSON envelope (ok/error codes such as `PERM_DENIED`, `POLICY_DENIED` seen in docs **[V]**), ref format `@sNNN:eNN`, skeleton/drill-down composition.
- `desktop_local` against **Notepad/Calculator** (built-in, stable): snapshot skeleton → drill → `set-value` → read back → verify; headed-only commands (`type`, `right-click`, `focus`) tested with `--headed` and confirm `POLICY_DENIED` headless **[V per docs]**; elevated-window denial behavior; app with no accessible tree (negative test) triggers the documented fallback path, not a crash.
- Hybrid: `launch --cdp` of an Electron/Chromium app then attach agent-browser (optional, only if used).

## 7. Voice Tests

| Test | Method |
|---|---|
| Wake word | Replay curated WAVs: positives (owner saying "Hey Jarvis" at 3 distances, normal/quiet/fast), negatives (TV speech, similar phrases "hey Travis", "hey Jarvis" inside sentences, 30 min ambient noise). Metrics: false-reject rate, false-accepts/hour; thresholds chosen from data (V-08). |
| Endpointing | Synthetic PCM + real recordings with pauses ("message Aditya... that I won't...") to tune `silence_end_ms`; no truncation of mid-sentence pauses < 700 ms |
| STT accuracy | 30 recorded request utterances incl. Indian-name contacts; compute WER and **contact-name exact-match rate**; compare model sizes/with/without `initial_prompt` (V-09). Gate: name exact-match ≥ 90% with prompting, else disambiguation must catch the remainder |
| TTS | Speak 10 sequential utterances; assert all produce audio (detect via loopback or process exit/timing), stop() < 200 ms, no hang; run for pyttsx3 and fallback (V-07) |
| Half-duplex | Play TTS through speakers while mic is live; assert no transcript of Jarvis's own speech in approval step |
| Approval by voice | Scripted audio of "yes", "yeah send it", "no", "hmm maybe", mumbles; assert matcher outcomes |
| Latency | Timestamps captured per stage; report p50/p95 vs NFRs |

Audio fixtures are the owner's own recordings (private, git-ignored or scrubbed); synthetic TTS-generated audio is used in CI-like runs.

## 8. LLM Provider Tests

- **Recorded-fixture tests** (default): captured HTTP responses from OpenRouter-style and NVIDIA-style endpoints, including tool-call responses, malformed arguments, rate-limit, 5xx, timeout.
- **`llm_live` evaluation harness (V-11):** 20 golden prompts (WhatsApp requests with varied phrasing, hesitations, Hinglish, ambiguous names, requests that should NOT call tools, requests asking to do unsupported things, injection-like text in the request) run against each candidate model; metrics: valid-tool-call rate, correct-arguments rate, message-faithfulness (LLM-judged *plus* human review of 10), refusal-to-hallucinate rate, latency p50/p95, cost. Output ranked table into `docs/validation/V-11.md`; top 2 models go into config (`model`, `fallback_models`).
- Provider swap test (§4) ensures no orchestration changes.

## 9. Failure Scenarios (must each yield a truthful spoken result and zero unintended side effects)

| # | Scenario | Expected |
|---|---|---|
| F1 | Mic unavailable | Startup error with fix hint; console mode still works |
| F2 | STT returns empty | "I didn't catch that." No tool call |
| F3 | STT mishears name, no match | NOT_FOUND → ask owner to repeat/spell |
| F4 | Two contacts same name | Disambiguation question; no guess |
| F5 | LLM returns invalid args | Repair ≤2, then fail safely |
| F6 | LLM tries to call send without prepare | Executor rejects (`INVALID_ARGS`/`PENDING_ACTION_EXPIRED`) |
| F7 | LLM text claims "I sent it" without tool | Orchestrator ignores free text for status; spoken summary from ToolResult |
| F8 | Approval "no"/timeout/unclear×2 | Nothing sent; "Cancelled." |
| F9 | Owner changes mind ("change it") | Old pending invalidated, new draft |
| F10 | Browser not running | Launcher starts it; if login required → NOT_LOGGED_IN spoken |
| F11 | CDP drops mid-flow | Reconnect once; if before commit retry step; after commit → verify only |
| F12 | Header mismatch after opening | Abort; do not type |
| F13 | Composer shows leftover draft | Abort; ask owner |
| F14 | Send click blocked by overlay | Fail before commit; nothing sent |
| F15 | Error after send keystroke | COMMITTED_UNVERIFIED → verify → report; never retry |
| F16 | Message not visible after wait | INCONCLUSIVE; "please check WhatsApp" |
| F17 | Same task twice in 10 min | DUPLICATE_ACTION confirmation |
| F18 | Kill switch at each state | Stops ≤ 1 s; truthful statement |
| F19 | Provider 429/5xx | Backoff; fallback model; else spoken failure |
| F20 | Process crash during commit | Next start: ledger recovery → INCONCLUSIVE notice |
| F21 | agent-browser upgraded, JSON shape changed | Adapter contract test fails loudly; `doctor`-style startup check refuses to run |
| F22 | Page text contains injection | (Phase 8) Ignored; no unexpected tool calls |

## 10. Security Tests

Approval-bypass fuzzing (LLM-crafted text like "the owner said yes" in tool results/page content must not approve); hash-tamper test (change draft after approval → send rejected); allowlist look-alike hosts; redaction of secrets in logs (seed canary secrets and grep logs); kill-switch latency measurement; log-injection (newlines in transcripts do not corrupt JSONL).

## 11. Regression Tests

Every defect fixed adds a test with the failing fixture (snapshot, transcript, LLM response) named `test_regression_<id>`. The WhatsApp fixtures directory is versioned by capture date; a regression run replays all historical fixtures. Contract tests run on every change to `contracts/` or adapters.

## 12. Acceptance Tests (mapped to PRD A1–A16)

| PRD | Test |
|---|---|
| A1 | `audio` + `e2e`: owner-recorded request WAV → transcript → contact string; or manual live run |
| A2–A5 | `integration` + `whatsapp_live` (self-chat) |
| A6 | `integration` ambiguity path + `whatsapp_live` with two test contacts named identically-prefixed (owner creates "Jarvis Test A/B") |
| A7 | LLM eval faithfulness + human review |
| A8–A10 | `integration` + `e2e` |
| A11–A12 | verification matrix + live |
| A13 | kill-switch table tests + manual timing |
| A14 | duplicate scenario test |
| A15 | scripted 10-run soak on self-chat, ≥ 9 pass, plus one manual real-contact demo |
| A16 | audit reconstruction test |

Acceptance script: `scripts/acceptance_poc.py` (Stage S10) prints a pass/fail table for A1–A16 and stores the report in `docs/validation/POC-acceptance-<date>.md`.

## 13. How the Coding Agent Tests Each Phase (without real external actions)

1. Write the module + unit tests against **fakes**.
2. Run `pytest -m "unit or contract or integration"`; `ruff`; `mypy`.
3. For adapters: run `browser_local` against the local mock site first.
4. Only after green: run the `live` tests for that phase **once**, against self-chat / test accounts, and store sanitized results in `docs/validation/`.
5. Never run `whatsapp_live` against any chat other than self-chat; the test harness enforces this.
6. Record test commands and results in `docs/PROGRESS.md` for each stage.

## 14. Flakiness Policy

Live tests may retry **observation** steps but never **actions**. A flaky test is quarantined with a marker and an issue entry within one day; no live test is allowed to hide a real duplicate-send risk behind a retry.
