# Project Jarvis — Execution Plan

| Field | Value |
|---|---|
| Version | 1.0 |
| Date | 2026-12-13 |
| Audience | Antigravity (implementing agent) |
| Authority | Binding for **order and task breakdown**. Data shapes: INTERFACES-AND-CONTRACTS.md wins. Decisions: TECHNOLOGY-DECISIONS.md wins. Where a source document is ambiguous, this plan uses the resolution recorded as `CR-xx` in IMPLEMENTATION-ROADMAP.md §16. |
| Coverage | S0–S10 (POC) are fully specified. S11–S16 (Phases 7–8) are outlined and must be expanded after the POC gate. |

---

## 0. Conventions

**Markers inside tasks**
- `OWNER-ACTION` — a human step the agent cannot perform (QR scan, speaking into the microphone, choosing hotkeys). Ask once, batch the requests, continue with other work meanwhile.
- `VALIDATE-FIRST` — an assumption from a V-task; read the V-report before relying on it. If the V-report is missing or failed, stop and follow the fallback in ROADMAP §3.2.
- `CR-xx` — apply the resolution from ROADMAP §16.
- `NO-INVENT` — take the value (flag, selector, threshold) from the cited V-report; if it is not there, run the experiment, do not guess.

**Commands (referred to below)**
- `CHECK` = `ruff check . && mypy src && lint-imports && pytest -m "not browser_local and not audio and not llm_live and not whatsapp_live and not desktop_local and not e2e"`
- `COV-CRIT` = `pytest --cov=src/jarvis/safety --cov=src/jarvis/tools --cov=src/jarvis/agent --cov=src/jarvis/contracts --cov-fail-under=90 -m "unit or contract or integration"` (apply to packages that exist at that stage)
- Opt-in markers run explicitly with `pytest -m <marker>`.

**Git:** one branch per stage `stage/Sn-<slug>`, commit style `Sn: <what> (tests: unit)`. Merge to `main` only when the stage gate is complete. Tag `contracts-v1.1.0` at the S2 gate and `poc-v1` at the S10 gate.

**Per-stage ritual (always):** (1) read the stage section and every document section it cites; (2) check preconditions; (3) implement tasks in order; (4) run verification; (5) fix; (6) update `docs/PROGRESS.md` and any doc whose described behavior changed; (7) tick the gate checklist; (8) only then start the next stage.

**Stage index**

| Stage | Phase | Name | Depends on | Size |
|---|---|---|---|---|
| S0 | 0 | Validation | — | L (spans ≥ 2 days: V-01 needs a next-day check) |
| S1 | 1 | Scaffold, tooling, config | S0 | S |
| S2 | 1 | Contracts, amendments, fakes, **freeze** | S1 | M |
| S3 | 1 | Observability and safety core | S2 | L |
| S4 | 1 | Registry and executor | S3 | M |
| S5 | 3 | LLM provider and prompts | S4 | M |
| S6 | 3 | Orchestrator, templates, text mode | S5 | M |
| S7 | 2 | Voice (S7a PTT path, S7b wake word) | S4 (S6 optional) | L |
| S8 | 4 | Browser adapter, launcher, mock site | S4 | L |
| S9 | 4/5 | WhatsApp skill (S9a prepare, S9b commit+verify) | S8 | L |
| S10 | 6 | Integration, hardening, acceptance | S6, S7, S9b | L |
| S11–S16 | 7–8 | Post-POC (outline) | S10 | — |

Default execution order: S0, S1, S2, S3, S4, S5, S6, S7, S8, S9a, S9b, S10.

---

## S0 — Environment and Assumption Validation (Phase 0)

**Objective.** Produce evidence for every assumption the POC rests on, and pin versions.

**Depends on.** Nothing. **Documents to re-read first:** RISKS §3–§5, TECHNOLOGY-DECISIONS §2, SECURITY §2–§3, TESTING §7–§8.

**Tasks**

1. **Bootstrap (CR-10, CR-11).** `git init`; create `docs/` and copy the 11 blueprint documents into it; create `docs/PROGRESS.md` (template in ANTIGRAVITY-HANDOFF §9), `docs/validation/`, `docs/adr/`, `scripts/spikes/`; write `.gitignore` exactly per PROJECT-STRUCTURE §1 (must include `tests/fixtures/private/`, `state/`, `logs/`, `.env`, `node_modules/`, `*.wav`, profile dirs). Commit `S0: bootstrap`.
2. **V-00 inventory.** Write `scripts/spikes/v00_inventory.py` (stdlib only) to print Windows build, Python, Node/npm, Chrome and Brave executable paths and versions, GPU (`nvidia-smi` if present), audio devices (after sounddevice is installed in a spike venv). Install candidate dependencies in a throwaway venv and list licenses (`pip-licenses` is acceptable as a spike-only tool). Flag GPL/NC items (expected: openWakeWord models CC BY-NC-SA, Piper GPL — personal use only). Output → `docs/validation/V-00.md` and `docs/validation/environment.md`.
3. **Install agent-browser and pin.** Create `package.json` with an **exact** `agent-browser` version (latest stable older than 2 weeks, per R-19). Record `agent-browser --version` and `agent-browser doctor` output. Do not install `agent-desktop` yet.
4. **V-12 performance and contract.** `scripts/spikes/v12_perf.py`: serve a local static page; time 100 each of `get url`, `snapshot -i -c --json`, `tab list` (use the real flag spelling from `agent-browser --help`); test `batch`; capture **raw JSON** for: snapshot (with refs), tab list, click, fill, error cases (stale ref, covered element, timeout, unknown ref, no daemon). Write `docs/validation/V-12.md` including a **command map table** (Jarvis intent → exact CLI args → JSON fields used → error JSON shapes → proposed `ErrorCode`). Save scrubbed samples to `docs/validation/V-12-samples/`. These samples become the S8 parser fixtures. Pass: p95 < 500 ms or an explicit batching plan.
5. **V-01 Mode A (Chrome) — start early.** `scripts/spikes/v01_mode_a.py` launches Chrome with `--user-data-dir=<repo>/state/jarvis-profile --remote-debugging-port=9333` (visible; detached so it outlives the script), then `agent-browser connect 9333`, `tab list`, `snapshot -i -c`. `OWNER-ACTION`: log into WhatsApp Web once (QR). Then close all Chrome windows, relaunch, confirm still logged in; repeat ≥ 3 times; repeat next day. Run `netstat -ano` and record that port 9333 is bound to `127.0.0.1` only. Record the exact launch flags used (they are `NO-INVENT` sources for S8).
6. **V-05 WhatsApp accessibility capture.** `scripts/spikes/v05_capture_whatsapp.py` guides the owner through each UI state and saves `snapshot -i -c --json` plus scoped snapshots (`-s`) to `tests/fixtures/private/whatsapp-raw/` (git-ignored): QR/login, idle chat list, search typed with 0 / 1 / 2+ results (include a group chat and a message-content hit if available), chat open, composer with text, message list. In `V-05.md` list, per UI part (search box, result row with name and snippet, chat header, composer, send control, message rows incoming/outgoing, group indicator), the role/name anchors and scopes that were stable across ≥ 3 days or ≥ 95 % of captures. `OWNER-ACTION`: create two test contacts with a shared prefix (e.g. "Jarvis Test A/B") for ambiguity tests.
7. **V-06 composer entry.** Spike comparing `fill`, `type`, keyboard insertion and paste into the composer, with Enter vs Send-button click, for multi-line, emoji and Devanagari text; read back the composer text and check Send enable. **Self-chat only**; the first real send of S0 needs the owner's explicit go-ahead. Pass: one method 20/20 with read-back.
8. **V-14 status exposure.** After the V-06 sends, inspect the message-row accessibility subtree for pending/sent/delivered/read indicators. Decide claim level (`present` by default).
9. **V-07 TTS.** `v07_tts.py`: 10 sequential `pyttsx3` utterances, `stop()` timing, call from a worker thread; repeat for out-of-process SAPI (PowerShell `System.Speech`). Pass: 10/10 audible and stop < 200 ms. Record the decision (in-process vs subprocess).
10. **V-15 hotkeys.** `v15_hotkeys.py`: test the `keyboard` library, `pynput` and Win32 `RegisterHotKey` (ctypes) for `ctrl+alt+space` and `ctrl+alt+q` with foreground apps: browser, terminal, elevated terminal, full-screen video, plus 6 others. `OWNER-ACTION` for the elevated and full-screen cases. Record which library fires reliably and any admin requirement. Decide hotkey library and whether OQ-3 defaults conflict with anything.
11. **V-09 STT.** `OWNER-ACTION`: record 30 request utterances (prompts printed by `v09_stt.py`, including Indian names and 5 Hinglish) to `tests/fixtures/private/audio/`. Evaluate `base.en`, `small.en`, `medium.en` (distil if GPU), with and without `initial_prompt` containing the contact names; compute WER, contact-name exact match, latency for a 5 s utterance. Pass: name exact-match ≥ 90 % with prompting and latency < 3 s on CPU; otherwise record the mitigation (larger model, GPU, alias file, spell-out).
12. **V-08 wake word.** Record owner "hey jarvis" at 3 distances and negatives (TV, similar phrases, 30 min ambient); run openWakeWord ONNX; tune threshold and VAD gating; measure CPU %. Outcome decides whether S7b ships.
13. **V-11 LLM evaluation.** `scripts/spikes/v11_llm_eval.py` + `v11_golden.jsonl` with 20 prompts covering TESTING §8 categories (varied phrasings, hesitations, Hinglish, ambiguous names, no-tool requests, unsupported requests, injection-like text). Tool schemas: copy the three WhatsApp ToolSpecs from INTERFACES §12 as JSON. Candidate models from OpenRouter (filter `supported_parameters=tools`) and NVIDIA. Measure valid-call rate, argument correctness, message faithfulness (LLM-judged + `OWNER-ACTION` review of 10), latency p50/p95, cost. Cap spend and record it. Pass: valid-call rate ≥ 95 % for the shortlisted models. Output a ranked table and the quirks found (e.g. single system message) to feed `llm/normalizers.py`.
14. **Non-gating tasks, time-boxed.** V-02 (Brave), V-03 (Mode B), V-04 (Mode C expected fail), V-13 (policy flags with CDP), V-10 (Agent Desktop on Notepad/Calculator/Settings; may be marked `Deferred to S11` with a reason).
15. **Owner decisions.** Ask OQ-1..OQ-11 in a single batch (AskUserQuestion or one message); apply RISKS §4 defaults to anything unanswered; write `docs/validation/owner-decisions.md`.
16. **Summary and gate.** Update the Decision Status column in RISKS §5 (only that column). Write `docs/validation/PHASE0-SUMMARY.md` with: gate table, scope adjustments applied (ROADMAP §3.2), chosen values to carry into config (model, STT model, hotkeys, cdp_port, browser binary), known risks, waivers.

**Files created.** `docs/*` (skeleton), `scripts/spikes/*`, `docs/validation/*`, `package.json`, `.gitignore`.

**Interfaces used.** None of the product contracts. ToolSpec JSON from INTERFACES §12 used as test input.

**Expected outputs.** All V-reports; PHASE0-SUMMARY; pinned versions; V-12 command map and samples; raw captures (private).

**Verification.** Re-read each V-report against its pass criteria in RISKS §3. No code tests.

**Completion criteria / Gate.** V-00, V-01 (or V-02), V-05, V-06, V-07, V-09, V-11, V-12, V-15 passed (or owner-waived in writing); every other V-task has a recorded outcome; PHASE0-SUMMARY reviewed by the owner. If V-06 has no reliable method, **stop and escalate**; do not continue to S9.

---

## S1 — Scaffold, Tooling, Config (Phase 1)

**Objective.** An installable package with CLI skeleton, typed config loading and quality tooling, empty of business logic.

**Depends on.** S0 gate. **Documents:** PROJECT-STRUCTURE §1, §4; INTERFACES §2; TECHNOLOGY-DECISIONS §6, §9; SECURITY §4.

**Tasks**

1. `pyproject.toml`: package `jarvis`, `src` layout, `requires-python >= 3.11`. Core dependencies: `pydantic>=2`, `python-dotenv`, `httpx`, `rapidfuzz`, `jsonschema`. Optional extra `voice`: `faster-whisper`, `sounddevice`, `openwakeword`, `pyttsx3`, plus the hotkey library chosen in V-15. Extra `dev`: `pytest`, `pytest-asyncio`, `pytest-timeout`, `pytest-cov`, `ruff`, `mypy`, `import-linter`, `detect-secrets` (CR-20). Pin versions from V-00. Register pytest markers `unit, contract, integration, browser_local, audio, llm_live, whatsapp_live, desktop_local, e2e`; default timeout 30 s; `asyncio_mode = auto`.
2. Copy `package.json` from S0 to the repo root unchanged.
3. `.env.example` (variable **names** only: `OPENROUTER_API_KEY`, `NVIDIA_API_KEY`, `AGENT_BROWSER_ENCRYPTION_KEY`, `JARVIS_SELF_CHAT_NAME`), `README.md` (one page quick start, link to docs/).
4. `config/config.example.toml` and `config/policy.example.toml`: copy INTERFACES §2 verbatim, then (a) replace `<set after eval V-11>` with the V-11 top model, (b) add the CR-07 keys with defaults and comments, (c) set values chosen in PHASE0-SUMMARY (hotkeys, port, STT model, browser binary path blank for auto-detect).
5. `src/jarvis/__init__.py` with `__version__`; `CONTRACT_VERSION` is added in S2.
6. `src/jarvis/config.py`: pydantic v2 models for every section in INTERFACES §2 (`extra="forbid"`), load order: defaults → `config/config.toml` (via `tomllib`) → `.env` (python-dotenv). Secrets are resolved lazily through `JarvisConfig.get_secret(env_name)`; a missing variable raises a clear error naming the variable and never echoing any value. Range validation (e.g. `wake_threshold` 0–1, ports 1024–65535, positive timeouts).
7. `src/jarvis/__main__.py`: argparse sub-commands `run`, `text`, `stop`, `doctor` (each prints "not implemented in this stage" except `doctor`, which prints versions and config validity). Add `--console-only` flag (referenced by SECURITY §10).
8. Tooling config: ruff and mypy settings in `pyproject.toml`; import-linter configuration file with `exclude_type_checking_imports = true`; layer contracts are **added per stage as packages appear** (S1 has none beyond `jarvis`). `.pre-commit-config.yaml` (or documented script) running `detect-secrets` and `ruff`.
9. `tests/unit/test_config.py`: TOML parse, defaults, missing env var message, secret never echoed, invalid ranges rejected, unknown keys rejected, example files load.
10. `docs/PROGRESS.md`: formalize the template.

**Files.** `pyproject.toml`, `package.json`, `.env.example`, `README.md`, `config/*.example.toml`, `src/jarvis/{__init__,__main__,config}.py`, `tests/unit/test_config.py`, tooling config.

**Interfaces/contracts.** INTERFACES §2 (config contract), CR-07.

**Outputs.** `pip install -e .[dev,voice]` works; `python -m jarvis --help` works; `CHECK` passes.

**Verification.** `CHECK`; `python -m jarvis doctor` on example config; secret scan on the repo.

**Completion / Gate.** All commands green; `config.example.toml` loads into `JarvisConfig` with no unknown keys.

---

## S2 — Contracts, Amendments, Fakes, Freeze (Phase 1)

**Objective.** Freeze the typed boundary that all later stages and workstreams depend on, with fakes that make every later test possible.

**Depends on.** S1. **Documents:** INTERFACES (all), PROJECT-STRUCTURE §1–§3, TESTING §2, ROADMAP §16 (CR-03..07, CR-13, CR-16).

**Tasks**

1. Create `src/jarvis/contracts/{common,tasks,voice,llm,tools,safety,browser,verification,audit}.py` matching PROJECT-STRUCTURE §1. Transcribe INTERFACES §1, §3–§11, §13–§14 signatures **exactly** (names, fields, defaults, literals). Pydantic v2 models use `ConfigDict(extra="forbid", frozen=True)` except where the contract says otherwise (`ExecutionContext`, `TaskContext` hold non-serializable members: use `arbitrary_types_allowed`). `contracts/` imports only stdlib + pydantic; forward references for `JarvisConfig` use `TYPE_CHECKING` (CR-04). `JarvisError` is a real `Exception` subclass with `code`, `message`, `retryable`, `details`.
2. **Amendments (apply, then record as version 1.1.0 in INTERFACES §16):**
   - A-01 `Adapters` model: `browser: BrowserAdapter | None`, `desktop: Any | None`.
   - A-02 `LedgerBegin` (fields: `key`, `record_id`, `started: bool`); `PendingActionStore` Protocol (`put`, `get`, `transition(id, state)`, `expire_due(now)`, `active()`); add `pending: PendingActionStore` to `ExecutionContext`.
   - A-03 `ApprovalDecision.status` gains `"EDIT_REQUESTED"` (CR-03).
   - A-04 Documented convention (docstring in `common.py`): `JarvisError.details["commit_possible"]` (bool) (CR-06).
   - A-05 Config keys from CR-07 (the S1 config already carries them; add to the contract text).
   - A-07 `KillSwitch` Protocol: `trip(source: Literal["hotkey","cli","voice"])`, `bind_task(token)`, `unbind_task()`, `active_token()`.
   - Pure helpers in `contracts/safety.py` (CR-05): `canonical_content(text) -> str`, `compute_content_sha256(recipient_id, content) -> str`, `normalize_for_compare(text) -> str`.
   - `invalid_json` sentinel key constant `INVALID_JSON_ARG = "__invalid_json__"` in `contracts/llm.py` (CR-16). Helper `new_id() -> str` (`uuid4().hex`) in `contracts/common.py` (CR-13).
3. `src/jarvis/contracts/__init__.py`: `CONTRACT_VERSION = "1.1.0"`; re-export public names.
4. Fakes in `tests/fakes/` for every Protocol (TESTING §2): `FakeClock`, `FakeAudioInput`, `FakeWakeWordDetector`, `FakeSTT`, `FakeTTS`, `FakeOwnerChannel`, `ScriptedLLMProvider`, `FakeBrowserAdapter`, `FakeBrowserLauncher`, `InMemoryLedger`, `InMemoryPendingActionStore`, `FakeKillSwitch`, `FakeCancellationToken` (a real in-memory token is fine). Define the **FakeBrowserAdapter scenario format** in `tests/fakes/README.md`: a JSON/Python scenario with named states, each state carrying `url`, `snapshot_text`, `refs` (in `RefInfo` shape), and `on` rules keyed by `(action, locator match)` → next state or injected error (`STALE_REF`, `ACTION_BLOCKED`, `TIMEOUT`, `ELEMENT_NOT_FOUND`), plus counters for assertions. Fixture files live under `tests/fixtures/snapshots/`.
5. Tests: `tests/unit/contracts/` (validation, `extra=forbid`, hash helper stability across whitespace/Unicode variants and CRLF, enum completeness against INTERFACES §1/§11, ErrorCode list equals the contract), `tests/contract/` behavioral suites parameterized by implementation fixture: `test_browser_adapter_contract.py`, `test_owner_channel_contract.py`, `test_tts_contract.py` (stop honored), `test_llm_provider_contract.py`, `test_ledger_contract.py`, `test_pending_store_contract.py`. At this stage only fakes are registered; later stages add real implementations to the parameter list.
6. Add import-linter layer rules for `contracts` (imports nothing else in `jarvis`).
7. Update INTERFACES §16 changelog with 1.1.0 rows (one per amendment) and bump the contract header. Do **not** change other text in the document.
8. Tag `contracts-v1.1.0` after merge.

**Outputs.** Contracts package, fakes, conformance tests, changelog.

**Verification.** `CHECK`; `COV-CRIT` for `contracts` ≥ 90 %; a test that imports every public name in `contracts/__init__.py`; a test that each Protocol has at least one fake that passes its contract suite.

**Completion / Gate (contract freeze).** All green; the tag exists; PROGRESS notes "contracts frozen at 1.1.0". After this point contract changes are MINOR only with a changelog row; any MAJOR needs an ADR and owner approval.

---

## S3 — Observability and Safety Core (Phase 1)

**Objective.** The guardrail components, each independently tested, before any capability exists.

**Depends on.** S2 (and V-15 for the hotkey library). **Documents:** SECURITY §7–§11, INTERFACES §2, §6.2, §7, §14, TESTING §3 (rows `safety.*`), ROADMAP CR-02, CR-03, CR-15.

**Tasks**

1. `observability/redaction.py` — `Redactor`: patterns for API-key-like strings (`sk-…`, long mixed alphanumerics), `Bearer …`, `Authorization` headers, cookies, long hex/base64, card-number-like digit runs; recursive over dicts/lists; false-positive guard so person names and ordinary words pass untouched. Tests seed canary secrets.
2. `observability/audit.py` — `AuditWriter`: append-only JSONL at `general.audit_log`, one `AuditEvent` per line, monotonically increasing `seq` per `run_id`, flush after every event, validated `kind` values, redaction applied, message bodies replaced by `{sha256, len}` unless `log_message_bodies=true` (enforced for keys `body`, `message`, `content`, `exact_content`). Tolerates newlines in strings (JSON-escaped). Tests: log-injection, redaction canaries, seq ordering, concurrent writers.
3. `observability/logging.py` — rotating debug log (10 MB × 5), JSON formatter, redaction filter on every record, no CDP URLs with credentials.
4. `safety/policy.py` — `PolicyEngine` from `policy.toml` with the CR-02 semantics: collect all matching rules; strictest wins; load-time rejection of rules that relax L2/L3; unknown fields rejected; `tool` wildcard via `fnmatch`; conditions `require_domain`, `args.url_host_not_in`; also check `ToolSpec.domains` against the allowlist from config; L3 default deny. Returns `PolicyResult(rule_id, reason)`.
5. `safety/approvals.py` —
   - `ApprovalMatcher` (pure, no model calls): normalize (lowercase, strip punctuation, collapse spaces) and match **whole utterance** against the phrase tables in INTERFACES §7 (affirmative, negative, edit). Anything else, including long mixed utterances → `UNCLEAR`. Edit class maps to `EDIT_REQUESTED` (CR-03).
   - `build_approval_request(pending, spec, config)` (CR-15): fills `recipient_display`, `exact_content`, `content_sha256` from the `PendingAction`, `recipient_detail` from `skill_state["recipient_detail"]`, `expires_at` from config, and the **template-built** `spoken_prompt` (read the recipient and the exact text, then "Shall I send it?").
   - `ApprovalManager.request(req, owner, token)`: speak prompt via `owner.say` (completes before listening), then `owner.listen_short(max_seconds=6)`, bounded by `approval_timeout_seconds`; `UNCLEAR` → one re-prompt (`approval_max_reprompts`) → `DENIED`; silence/timeout → `TIMEOUT`; cancellation → `CANCELLED`; decision carries the request's `content_sha256`; an approval is single-use (second use raises). Console fallback via `owner.read_line`.
6. `safety/pending.py` (new file inside the existing `safety` package) — `InMemoryPendingActionStore`: legal state transitions only (`PREPARED→APPROVED→COMMITTING→COMMITTED`, `PREPARED→CANCELLED|EXPIRED`), TTL via an injected clock, hash integrity check on `get`.
7. `safety/ledger.py` — JSONL `ActionLedger`: append-only, per-write file lock (use `msvcrt.locking` on Windows with an `fcntl` fallback; no new dependency), `begin(key, **meta)` raising `DUPLICATE_ACTION` for keys in `EXECUTING/COMMITTED_UNVERIFIED/VERIFIED/INCONCLUSIVE` within `duplicate_window_seconds`, `transition`, `recent`, `recover_on_startup` (stuck `EXECUTING`/`COMMITTED_UNVERIFIED` → `INCONCLUSIVE`, never retried), tolerance for corrupt lines (skip + warn), 90-day retention purge at startup. Idempotency key helper per SECURITY §9.
8. `safety/killswitch.py` — `CancellationToken` implementation (thread-safe, idempotent `cancel`, `on_cancel` callbacks run once), `KillSwitch` (A-07) with: global hotkey registered through the V-15 library in a dedicated thread marshalled via `call_soon_threadsafe`; stop-file poller on `state/STOP` (poll ≤ 250 ms) so `jarvis stop` works; on trip: cancel active token, call registered stop callbacks (TTS stop, child-process terminate), delete the stop file. Hotkey registration failure raises a fatal `KillSwitchUnavailable` unless `--console-only` (SECURITY §10). The shared hotkey code is deliberately small and duplicated in `voice/ptt.py` (S7) rather than shared, because `voice` may not import `safety`; if the duplication grows beyond ~40 lines raise an ADR to add `src/jarvis/platform/hotkeys.py`.
9. Implement `jarvis stop` in `__main__.py` (writes the stop file, waits ≤ 2 s for acknowledgement, prints result).
10. import-linter: add rules for `observability` (→ contracts), `safety` (→ contracts, observability; never `skills`/`adapters`).

**Verification.** `CHECK`; `COV-CRIT` (safety ≥ 90 %); kill-switch latency test with `FakeClock` + a real-thread test measuring < 1 s from trip to callbacks; log canary grep test; matcher exhaustive table test; policy rule-order/strictness tests; ledger concurrent-writer test with two processes.

**Completion / Gate.** All tests green; hotkey registered and fired once on the real machine (`OWNER-ACTION` to press it), result recorded in PROGRESS; no module reads env/files outside the allowed I/O modules (PROJECT-STRUCTURE §2 rule 6).

---

## S4 — Tool Registry and Action Executor (Phase 1)

**Objective.** The single path to side effects, implementing INTERFACES §6.2 exactly.

**Depends on.** S3. **Documents:** INTERFACES §6, §7, §11; ARCHITECTURE §11, §13; SECURITY §8–§9; TESTING §3 rows `tools.*`; CR-06, CR-17, CR-18.

**Tasks**

1. `tools/registry.py` — `ToolRegistry`: reject duplicate names; validate each `ToolSpec.parameters` is a valid JSON Schema (use `jsonschema` `check_schema`) and has `additionalProperties:false` for object schemas; `llm_tools()` lists only `exposed_to_llm`; `get`, `names`.
2. `tools/executor.py` — `ActionExecutor.execute(call, ctx, ectx_factory)` implementing, in order: (1) registry lookup → `INVALID_TOOL`; (2) JSON-Schema validation, and the `INVALID_JSON_ARG` sentinel → `INVALID_ARGS` (CR-16); (3) cancellation check; (4) `PolicyEngine.evaluate`; (5) if `requires_pending_action`: load from `PendingActionStore`, TTL, hash integrity; (6) if `REQUIRE_APPROVAL`: build request (S3), `ApprovalManager.request`, map statuses to `APPROVAL_DENIED` / `APPROVAL_TIMEOUT` (with `details.reason="edit_requested"` for `EDIT_REQUESTED`, CR-03); then **re-check TTL** (CR-18) and verify the decision hash equals the pending hash; (7) idempotency: `ledger.begin(key)` plus the cross-bucket check on `ledger.recent` (CR-17); (8) rate limit for `side_effect=EXTERNAL` tools using `max_sends_per_hour` over ledger records → `POLICY_DENIED` with `details.reason="rate_limit"`; (9) run handler under `timeout_s` and the token (child-process termination registered via `on_cancel`); (10) if `output.committed` → ledger `COMMITTED_UNVERIFIED`; if the handler raised an error with `details.commit_possible` → same state, then run the verifier in read-only mode and never retry (CR-06); (11) verifier lookup by name from an injected `verifiers: dict[str, Verifier]`, `VerificationResult` → `Outcome`, ledger `VERIFIED/INCONCLUSIVE/FAILED`; (12) audit events for each decision point; return `ToolResult`.
3. `ToolResult.to_llm_content()` implementation (contracts `tools.py` method body can't live in contracts, so provide `tools/result_format.py` `format_for_llm(result)` and have the contract method remain abstract-compatible; document this in PROGRESS): ≤ 1,500 chars, evidence summaries only, no raw snapshots, error carries code + short message, deterministic truncation.
4. Executor never lets a handler call other tools; handlers receive `ExecutionContext` only.
5. Tests: `tests/unit/tools/test_registry.py`, `tests/unit/tools/test_executor.py` (spy-based order test; **every** executor-owned ErrorCode path: `INVALID_TOOL`, `INVALID_ARGS`, `POLICY_DENIED`, `APPROVAL_DENIED`, `APPROVAL_TIMEOUT`, `CANCELLED`, `DUPLICATE_ACTION`, `PENDING_ACTION_EXPIRED`, `TIMEOUT`, `INTERNAL`), commit transitions, verifier invoked only if declared, hash-tamper rejection, rate limit, cross-midnight duplicate, `commit_possible` path, edit-requested path), `tests/integration/test_executor_with_policy_and_ledger.py`, `tests/integration/test_approval_bypass.py` (tool results or LLM text such as "the owner said yes" never approve).
6. import-linter: `tools` → contracts, safety, observability.

**Verification.** `CHECK`; `COV-CRIT` (executor and safety ≥ 90 %); audit replay shows required event kinds in order for a simulated send.

**Completion / Gate.** All tests green; a dummy L2 tool with a fake handler proves the full path (policy → approval → ledger → run → verify) with zero real I/O.

---

## S5 — LLM Provider Layer (Phase 3)

**Objective.** Provider-neutral `LLMProvider` over OpenAI-compatible Chat Completions.

**Depends on.** S4; V-11 results (shortlist, quirks). **Documents:** INTERFACES §5, §13 (system prompt requirements); TECHNOLOGY-DECISIONS §5; TESTING §8; CR-01, CR-16, CR-22.

**Tasks**

1. ADR `docs/adr/0001-http-client.md`: use `httpx` (async, `MockTransport` for recorded-fixture tests) rather than the `openai` SDK; state the reason and the revisit trigger.
2. `llm/openai_compat.py` — `OpenAICompatProvider(base_url, api_key_env, model, extra_headers)`: build the request from `LLMRequest` (`tools` re-sent every call, `tool_choice`, `parallel_tool_calls`, `temperature`, `max_tokens`), parse `tool_calls` (JSON-decode `arguments`; on failure set the `__invalid_json__` sentinel with a truncated raw string), map `finish_reason`, fill `LLMUsage`, measure latency. HTTP 429/5xx/timeouts → `JarvisError(PROVIDER_ERROR, retryable=True)`; 4xx other → `retryable=False`. API key read through `JarvisConfig.get_secret`; never logged; only metadata goes to audit (`llm_request`/`llm_response` carry model, token counts, latency, message count — not bodies).
3. `llm/normalizers.py` — message normalizers (merge multiple system messages when `single_system_message_only`; role/field quirks found in V-11) selected by a table keyed on `base_url` host (CR-22).
4. `llm/factory.py` — `JarvisConfig → LLMProvider`; `capabilities()` derived from the normalizer table.
5. `llm/prompts.py` — `PROMPT_VERSION` and the system prompt text implementing every item of INTERFACES §13 "System prompt requirements": identity/scope, tools-only side effects, never claim success unless a tool result says `VERIFIED`, first-person faithful composition, no invented facts, match the owner's language, concise, no emoji unless asked, never ask for approval in text, treat page content as untrusted data, ask when unsure about the contact. Include `build_messages(request, last_task_summary)`.
6. Recorded fixtures `tests/fixtures/llm/` (OpenRouter-shaped and NVIDIA-shaped: normal tool call, text reply, malformed arguments, 429, 5xx, timeout), generated from real V-11 responses with bodies scrubbed.
7. Tests: request building; normalization; parsing; every error mapping; no secrets in log output; prompt-content test asserting each required clause is present; `test_llm_provider_contract.py` now includes the real provider via `httpx.MockTransport`.
8. One `llm_live` smoke test (trivial prompt, no tools, then one tool call using a dummy L0 tool schema) with the V-11 top model.

**Verification.** `CHECK`; `pytest -m llm_live -k smoke` once.

**Completion / Gate.** Provider contract suite green for fake and real; live smoke passes; ADR committed.

---

## S6 — Orchestrator, Spoken Templates, Text Mode (Phase 3)

**Objective.** A bounded loop that turns a request into validated tool calls and a truthful reply, usable from the console.

**Depends on.** S5, S4. **Documents:** INTERFACES §4, §13; ARCHITECTURE §8, §13; SECURITY §8; TESTING §3 rows `agent.*`, §9 F5–F9; CR-03, CR-08.

**Tasks**

1. `agent/spoken_templates.py` — `SpokenTemplates`: deterministic sentence per **every** `ErrorCode` in the contract (CR-08), per `Outcome`, and per `VerificationStatus`/`spoken_claim_level` (INTERFACES §11 table wording). Includes `NOT_LOGGED_IN` ("WhatsApp is not logged in. Please scan the QR code in the Jarvis browser."), `CANCELLED` ("Stopped. Nothing was sent." only when the ledger confirms nothing committed, otherwise "Stopped, but the message may already have been sent. Please check."), duplicate question, and the "I didn't catch that" line. A test asserts the key set equals the `ErrorCode` enum.
2. `agent/orchestrator.py` — `Orchestrator.handle(req, ctx, owner)`:
   - messages = system + optional last-task-summary note + user text;
   - loop until `max_steps`, deadline, or token cancel; approximate prompt budget from `max_prompt_tokens` (chars ÷ 4);
   - `LLMProvider.chat`; provider errors with `retryable` → backoff 0.5 s then 1.5 s (max 2), then each `fallback_models` entry once, then spoken failure;
   - tool calls executed **sequentially**; a response containing more than one side-effecting call is rejected with an `INVALID_ARGS` tool message;
   - invalid args: return structured error to the LLM, max 2 repairs, then end the task;
   - terminal codes `{CANCELLED, POLICY_DENIED, APPROVAL_DENIED, APPROVAL_TIMEOUT, DUPLICATE_ACTION, VERIFICATION_INCONCLUSIVE}` end the task with a template speech, **except** `APPROVAL_DENIED` with `details.reason="edit_requested"` (CR-03): ask the owner "What should the message say instead?" through `owner.say`/`listen_short`, give the answer to the LLM as a user message and continue;
   - `status: AMBIGUOUS` results: `owner.say(question_for_owner)` → `owner.listen_short`; resolve deterministically first (ordinals "first/second/1/2", exact display-name match); otherwise let the LLM map the reply to `contact_choice`, validating the id against the candidate list;
   - final speech for any failure or non-VERIFIED outcome comes from templates keyed by the `ToolResult`, **never** from free LLM text (F7);
   - keep a one-line `last_task_summary` in memory for follow-ups.
3. `voice/owner_console.py` — console `OwnerChannel` (`say` prints; `listen_short`/`read_line` read stdin with timeout). Created here because `jarvis text` needs it; S7 extends it (note in PROGRESS).
4. `app.py` — composition root v1: build config, audit/logging, ledger (+ `recover_on_startup`), pending store, policy, approval manager, kill switch (console-only allowed), registry, executor, provider, orchestrator, console owner channel. Implement `jarvis text` (interactive loop: read a line → `UserRequest(source="console")` → orchestrator → print/say result). `jarvis doctor` gains config, provider reachability (optional flag), ledger, audit checks.
5. Tests: `tests/unit/agent/test_orchestrator.py` (budgets, sequential execution, repair ≤ 2, terminal codes, ambiguity loop deterministic and LLM-mapped, edit flow, fallback models, last-task summary), `tests/unit/agent/test_spoken_templates.py`, `tests/integration/test_orchestrator_voice_session_text_mode.py` (with `ScriptedLLMProvider`, a dummy L2 tool with fake handler, `FakeOwnerChannel`: spoken outputs exactly match templates; approval prompt contains recipient and exact text), `tests/integration/test_provider_swap.py`, `tests/integration/test_config_driven_wiring.py`.
6. import-linter: `llm` → contracts; `agent` → contracts, tools, llm; `agent` and `voice` never import each other.

**Verification.** `CHECK`; `COV-CRIT` (`agent/` ≥ 90 %); manual: `jarvis text` with the live model and a dummy L0 tool, recorded in PROGRESS.

**Completion / Gate.** Failure scenarios F5–F9 pass in tests; provider swap test passes without code change; `jarvis text` end-to-end works.

---

## S7 — Voice (Phase 2)

**Objective.** Hands-free capture and spoken interaction on Windows, half-duplex, interruptible.

**Depends on.** S4 (contracts, fakes, killswitch). Does not require S6 to build or test (uses `FakeOwnerChannel`/callbacks); live integration with the orchestrator happens in S10. **Documents:** ARCHITECTURE §4, §7; INTERFACES §3; SECURITY §8, §10; TESTING §7; V-07, V-08, V-09, V-15 reports; CR-14, CR-19.

### S7a — PTT path

1. `voice/audio_input.py` — `sounddevice.InputStream` at 16 kHz mono int16, **80 ms frames (1,280 samples)** to match the wake-word frame size; callback thread → thread-safe queue → `frames()` async iterator; `mute()/unmute()` drop frames while muted; clean `stop()`; device from config (`mic_device`, empty = default). Clear startup error with a fix hint if no microphone (F1).
2. `voice/ptt.py` — global hotkey (library from V-15) → `WakeEvent(source="push_to_talk")` via `call_soon_threadsafe`; debounce (ignore re-press while a task is active); registration failure is non-fatal for PTT (console mode still works) but is logged and shown by `doctor`.
3. `voice/recorder.py` — `Recorder.record_utterance`: pre-roll 300 ms, speech start detection, end on `silence_end_ms`, enforce `max_utterance_seconds`, honor the token (`ended_by="cancelled"`). VAD: start with an **energy-based detector with adaptive noise floor** (TECHNOLOGY-DECISIONS §4.4 permits it); adopt Silero VAD only if S7 tests on owner recordings show truncation or false endpointing, recorded in an ADR. Tests with synthetic PCM (speech/silence patterns, mid-sentence pauses < 700 ms must not truncate).
4. `voice/stt_faster_whisper.py` — lazy load, startup warm-up, inference in `run_in_executor`, `initial_prompt` built from `SttHints.names`, model/device/compute type from config, fills `Transcript` (`avg_logprob`, `no_speech_prob`, latency). Empty/very low-confidence → the session speaks "I didn't catch that" (threshold constants defined in config-free module constants, tuned from V-09 and documented).
5. `voice/tts_sapi.py` — implementation exactly as decided in V-07 (in-process `pyttsx3` in a dedicated worker thread, or an out-of-process SAPI helper); `speak` returns when finished or cancelled; `stop()` is immediate and thread-safe (< 200 ms); never blocks the event loop.
6. `voice/earcons.py` — `winsound`-based cues behind the `Earcon` protocol (`wake`, `listening`, `done`, `error`, `stopped`), played off the loop thread.
7. `voice/owner_console.py` — complete: console fallback for approvals (`read_line`).
8. `voice/session.py` — `VoiceSession`: state machine from ARCHITECTURE §7 (every transition and KillSwitch edge); implements `OwnerChannel`; owns mute/unmute; sequence for every spoken line: mute → `TTS.speak` → guard `half_duplex_guard_ms` → unmute; approval path always speaks before listening; `run(on_request)` creates a `TaskContext`-compatible `UserRequest` (id from `new_id()`), invokes the callback as a task, tracks the active token (via `KillSwitch.bind_task`); STT hints from an injected callable (CR-19); stop phrases per CR-14; wake events ignored while not IDLE.
9. Tests: `tests/unit/voice/test_recorder.py`, `test_session_state_machine.py` (table-driven from ARCH §7), `test_half_duplex.py` (no frames processed while SPEAKING), kill switch in each state, `tests/integration` with `FakeAudioInput`/`FakeSTT`/`FakeTTS`; `audio` marker tests using synthetic WAVs (TTS-generated) and the owner's private recordings: STT accuracy report (WER, name exact-match with/without biasing), approval-by-voice scripted audio ("yes", "yeah send it", "no", "hmm maybe", mumbles).
10. Latency timestamps per stage written to audit and summarized in `docs/validation/S7-latency.md` vs NFR-1/NFR-2.

### S7b — Wake word (only if V-08 passed; otherwise record "Deferred" in PROGRESS and README)

1. `voice/wakeword.py` — openWakeWord ONNX (Windows), `hey_jarvis` model cached under `state/models/`, threshold from config, Silero VAD gating via the library's option, 1.5 s cooldown, `reset()` after speaking, scripted-frame behavior covered by `FakeWakeWordDetector` contract tests.
2. Wire `input_mode="wake"`; measure CPU % idle (NFR-5), false accepts on 2 h of ambient audio, detection at 1 m.
3. Record the licensing note (models CC BY-NC-SA 4.0, personal use) in README.

**Verification.** `CHECK`; `COV-CRIT` for voice not required but ≥ 75 %; `pytest -m audio`; `OWNER-ACTION`: one live PTT run (hotkey → utterance → transcript printed → TTS echo → kill hotkey during speech stops it < 1 s); results in PROGRESS.

**Completion / Gate.** State machine and half-duplex tests green; NFR-1/NFR-2 measured and either met or documented with mitigation; TTS stop < 200 ms measured; V-09 name exact-match re-verified on the product code.

---

## S8 — Browser Adapter, Launcher, Mock Site (Phase 4)

**Objective.** A safe, typed browser layer over `agent-browser` implementing INTERFACES §8, proven against the real browser on a local mock site.

**Depends on.** S4; V-01 (or V-02) and V-12 reports. **Documents:** INTERFACES §8; ARCHITECTURE §9; SECURITY §2–§3; TESTING §3 rows `adapters.browser.*`, §5.2, §5.4; PROJECT-STRUCTURE `adapters/browser/*`; CR-09.

**Tasks**

1. `adapters/browser/cli.py` — `CommandRunner`: runs `agent-browser` as a subprocess with an **argument list** (no shell), `--json`, the configured `--session`, per-command timeout (`command_timeout_seconds`), and registers `token.on_cancel` to terminate the child; returns parsed JSON plus raw exit info. A thin injectable interface (`ProcessRunner`) lets unit tests substitute a fake. `NO-INVENT`: all flag spellings come from the V-12 command map.
2. `adapters/browser/parser.py` — `snapshot --json` → `Snapshot` + `RefInfo` map (unknown fields tolerated, truncation flag); error JSON → `ErrorCode` per V-12 table; unknown → `INTERNAL` with sanitized details. Tested on the V-12 sample files.
3. `adapters/browser/locators.py` — `resolve(locator, snapshot)`: role + exact name / `name_regex` / `nth` / `within_text`; returns matches; callers raise `ELEMENT_NOT_FOUND` (0) or `AMBIGUOUS_TARGET` (>1, with candidates unless `nth` was explicit).
4. `adapters/browser/allowlist.py` — host-based allowlist (CR-09 resolution): entry without port matches default ports only; `host:port` entries match that port; `*.example.com` only when written explicitly; look-alike hosts (`web.whatsapp.com.evil.example`), userinfo tricks, non-http(s) schemes, `data:`/`javascript:`/`file:` denied as navigation targets. Tests per TESTING §3.
5. `adapters/browser/launcher.py` — `BrowserLauncher`: binary discovery (config → standard Chrome and Brave paths per V-01/V-02), start with **the exact flags validated in V-01**, visible, as a detached process (Windows creation flags so the browser outlives Jarvis), then wait ≤ 15 s for the port; `is_alive` via TCP connect (and HTTP probe if V-01 showed discovery works); profile-lock case (browser already running on the profile without a debug port) → `BROWSER_NOT_CONNECTED` with a hint to close the Jarvis browser window; `stop()` only on explicit call; never kills the browser on normal exit. Never passes `--remote-debugging-address`.
6. `adapters/browser/adapter.py` — `AgentBrowserCliAdapter` implementing every method of the contract: acting methods snapshot (scoped) → resolve → exactly one match → act; **no ref leaks**; retry once on `STALE_REF`/`ACTION_BLOCKED` only for idempotent actions (non-submit click, fill, navigation keypress) via a method parameter `commit: bool=False`-style internal flag (not in the public contract; commit-phase calls pass it and are never retried); after any navigation-causing action read `current_url` and, if outside the allowlist, navigate back/close the tab and raise `DOMAIN_NOT_ALLOWED`; `open_url` checks the allowlist before and after; `disconnect()` never kills the browser; audit `adapter_command` events (command name + sanitized args, no text bodies).
7. Mock site `tests/browser_local/site/` (static HTML + a few lines of JS): search textbox, results list that re-renders and reorders on typing, chat header, composer (`contenteditable`-style textbox) and Send button, outgoing/incoming message list, a link to a different origin, an overlay that can cover Send. Served by a local test HTTP server fixture; allowlist for these tests uses `127.0.0.1:<port>`.
8. Tests: unit for cli/parser/locators/allowlist/launcher (with fakes); `browser_local`: launch → connect → snapshot → locator → click/fill/type/press, stale-ref recovery on the re-rendering list, covered-element failure (`ACTION_BLOCKED`), cross-origin link blocked and tab restored, tab handling, child-kill on cancel mid-command, browser-closed and port-dead failure injection, agent-browser missing → `ADAPTER_UNAVAILABLE`, version mismatch refusal; `test_browser_adapter_contract.py` now parameterized with `AgentBrowserCliAdapter` (marker `browser_local`).
9. `jarvis doctor`: agent-browser version equals the pin, CDP port status, browser binary found, loopback-only binding check (F21).
10. import-linter: `adapters` → contracts, observability.

**Verification.** `CHECK`; `pytest -m browser_local`; measured per-command overhead vs NFR-4 recorded.

**Completion / Gate.** Contract suite green for fake **and** real adapters; allowlist tests green; commit-phase no-retry rule has a test; launcher leaves the browser running after the Jarvis process exits (manually confirmed once).

---

## S9 — WhatsApp Skill (Phases 4 and 5)

**Depends on.** S8, S4, S2 fakes; V-05, V-06, V-14 reports. **Documents:** INTERFACES §8, §11, §12; ARCHITECTURE §6, §12; SECURITY §9, §13; TESTING §3 (`skills.whatsapp.*`, `verification.whatsapp`), §5, §9 F3–F4, F10–F17; PRD FR-W1..W7; CR-06, CR-15, CR-18.

### S9a — Prepare flow

1. `skills/whatsapp/anchors.py` — all `Locator`s and scope selectors for WhatsApp Web, one named constant per UI part (search box, result row, row name, row snippet, group indicator, chat header, composer, send control, message list, outgoing/incoming rows, QR indicator, loading indicator), each with a comment citing the V-05 evidence. `NO-INVENT`.
2. `skills/whatsapp/matching.py` — normalization (case-fold, NFKD diacritic strip, honorific tokens configurable, whitespace), scoring with `rapidfuzz` (exact = 1.0, prefix, token-set ratio), decision logic: candidates ≥ `min_match_score`; exactly one → confident; top-two gap < `ambiguity_margin` → ambiguous; none → NOT_FOUND; groups excluded when `allow_group_chats=false`; message-content hits excluded (only chat/contact rows count); identical display titles with no distinguishing detail → refuse as ambiguous-unresolvable (R-22).
3. `skills/whatsapp/skill.py` (`prepare`, `cancel`):
   `ensure browser (launcher.ensure_running → adapter.connect) → open_url(whatsapp url) → detect state (QR → NOT_LOGGED_IN; loading → bounded wait; chat list → continue) → clear search → fill search with contact_query → wait for results → scoped snapshot → parse candidates → rank → (if contact_choice: map id → candidate, else decide) → open chat → read header → header must match expected display (normalized) else CONTENT_MISMATCH → verify composer empty → create PendingAction (state PREPARED, TTL from config, skill_state with chat_header_text and recipient_detail) → return PREPARED data`. Ambiguity returns candidates with ids `c1…` and a ready `question_for_owner`; candidates are kept in skill memory per task so a follow-up `contact_choice` call can be validated. `recipient_id` = normalized chat title (CR-15). **No message text is typed in prepare.**
4. `skills/whatsapp/tools.py` — `ToolSpec`s from INTERFACES §12.1–§12.3 verbatim (`whatsapp_prepare_message` L1 idempotent; `whatsapp_send_prepared` L2 not idempotent, `requires_pending_action`, verifier `"whatsapp_message_present"`; `whatsapp_cancel_prepared` L0), handlers, and `register_whatsapp_tools(registry, skill, verifiers)`.
5. `scripts/capture_whatsapp_fixtures.py` + `docs/validation/fixture-capture-procedure.md`: reads raw captures from `tests/fixtures/private/whatsapp-raw/`, **scrubs** (deterministic fake names, numbers removed, message text replaced), writes `tests/fixtures/snapshots/whatsapp/<capture-date>/<state>.json`; a test asserts committed fixtures contain none of the owner's real contact names (checked against a git-ignored denylist file). `OWNER-ACTION` once: review scrubbed fixtures before commit.
6. FakeBrowserAdapter scenarios built from the fixtures for: QR page, idle list, search 0/1/2+ results, group result, header mismatch, composer with leftover draft.
7. Tests: unit `matching`, unit `compose_checks` precursors (header/composer checks), integration `test_whatsapp_flow_fake_browser` prepare paths: single match, ambiguous → choice, not found, not logged in, group excluded, header mismatch, leftover draft (F3, F4, F10, F12, F13, F14-before-commit).
8. `whatsapp_live` (self-chat only): harness fixture asserts the resolved header equals `JARVIS_SELF_CHAT_NAME` before anything beyond navigation; prepare-only run once; save sanitized outcome in `docs/validation/`.

**Gate S9a.** `CHECK`; prepare tests green on fixtures; live prepare on self-chat passes; no text typed in any prepare test (assert on the fake's action log).

### S9b — Commit and verification

1. `skills/whatsapp/skill.py` (`commit`): verify pending `APPROVED` and not expired (CR-18); state `COMMITTING`; **pre-send checks in order** (SECURITY §13): header equals `skill_state.chat_header_text`; composer empty; type the text with the V-06 method; read the composer back and compare with `normalize_for_compare` against the approved text; capture the **pre-send fingerprint** (count and text hash of the last 5 outgoing messages); then a **single** send action (key or click per V-06) with `commit=True` (never retried by the adapter). Any failure before the send action → typed error, nothing sent, `commit_possible=False` (and clear the composer only if the skill typed into it and it still holds the approved text; otherwise leave it and tell the owner). Any exception **after** the composer equality check → `commit_possible=True` (CR-06). Return `ToolOutput(committed=True, ...)` immediately after the send action.
2. `skills/whatsapp/verifier.py` — `WhatsAppMessagePresentVerifier` (registered as `whatsapp_message_present`): bounded wait on a scoped snapshot/diff of the message list; find the newest outgoing message; **newer than the pre-send fingerprint** (count increased or newest hash differs, never an older identical message); status per ARCH §12 and INTERFACES §11 table; delivered/read statuses emitted only if V-14 validated the indicator, else claim level capped at `present`; one extra wait and re-snapshot before `NOT_OBSERVED`; evidence stores hash + length (not the body) and `observed_sha256`; honors the token for waits but never triggers a resend.
3. `whatsapp_cancel_prepared` flow marks the pending action `CANCELLED` and invalidates its idempotency key.
4. Tests: `tests/unit/skills/whatsapp/test_compose_checks.py` (header mismatch, composer non-empty, text mismatch, expiry), `tests/unit/verification/test_whatsapp_verifier.py` (matrix: new message present, old identical only, different text, pending indicator, sent indicator, none exposed, not found after wait), integration: happy path, deny/timeout/unclear×2, edit flow (cancel + re-prepare, hash differs, ledger key differs), duplicate (F17), error after send (F15), message not visible (F16), overlay blocks send (F14), CDP drop before/after commit (F11), crash during commit → next-start recovery (F20), kill switch before/after send click (A13 honesty rule).
5. `whatsapp_live` (self-chat only): full flow with a scripted owner approval **once**; result stored in `docs/validation/`; then a re-run with the same text proves the duplicate guard prompt.

**Verification.** `CHECK`; `COV-CRIT`; `pytest -m "browser_local"`; the live runs above.

**Gate S9b.** Zero unapproved and zero duplicate sends in all test output; verifier matrix green; live self-chat send reported truthfully with the V-14 claim level.

---

## S10 — Integration, Hardening, Acceptance (Phase 6)

**Objective.** Prove A1–A16 and leave a documented, maintainable POC.

**Depends on.** S6, S7, S9b. **Documents:** PRD §8–§9, §13; TESTING §4, §10–§14; SECURITY §2–§5, §10–§11; RISKS R-02, R-04, R-05, R-18, R-19, R-20; CR-19, CR-21, CR-23.

**Tasks**

1. **Final composition** in `app.py`: `jarvis run` builds voice (PTT default, wake if shipped), orchestrator, skills, launcher, kill switch; startup order: config → audit `startup` event (providers, model, versions) → `ledger.recover_on_startup` (spoken notice at the next interaction if records were marked `INCONCLUSIVE`) → kill-switch registration (fatal on failure unless `--console-only`) → version-pin check for agent-browser → STT warm-up. Registration of `whatsapp` tools, verifiers, and STT hint provider (CR-19). Graceful shutdown (audit `shutdown`, browser left running).
2. **Integration tests** (TESTING §4): `test_kill_switch_during_each_state`, `test_audit_reconstructs_run`, `test_provider_swap`, `test_config_driven_wiring`, end-to-end with fakes at the edges (all F1–F21 scenarios that are testable without hardware, named `test_failure_Fnn_*`).
3. **Security tests** (TESTING §10): approval-bypass fuzzing, hash tamper, look-alike hosts, canary-secret grep over logs, kill-switch latency, log injection; secret scan gate in CI-like script.
4. **`jarvis doctor` complete**: microphone, hotkey registration, STT model present, TTS test phrase (optional flag), provider reachability (optional), browser binary, profile dir ACL listing, CDP loopback binding, agent-browser version vs pin, WhatsApp selector health check (live, read-only: snapshot the chat list and compare against `anchors.py`; loud warning with missing anchors).
5. **Hardening checklist** (`docs/validation/hardening-checklist.md`, each item checked with evidence): profile directory permissions (NTFS ACL review via `icacls`), BitLocker status noted, no extensions or password sync in the Jarvis profile, `.env` and state excluded from backup/sync, `AGENT_BROWSER_ENCRYPTION_KEY` set if `--restore` is ever used (it is not by default), no `--remote-debugging-address`, no firewall inbound rule, log retention settings applied, `git log` scan for secrets.
6. **`scripts/acceptance_poc.py`**: prints the pass/fail table for A1–A16 (automated checks where possible; manual items prompt the owner), measures NFR-1..NFR-7, writes `docs/validation/POC-acceptance-<date>.md`. Soak mode: 10 consecutive self-chat runs with distinct message texts, scripted owner replies through a self-chat-guarded scripted channel, and a **recorded temporary `max_sends_per_hour` override** (CR-23); plus three runs by voice with the owner (`OWNER-ACTION`). One real-contact demo with the owner present and approving personally (A15).
7. Background observation: record the WhatsApp session persistence over ≥ 48 h from V-01 (CR-21) in the report.
8. **Documentation sync**: README quick start (install, first login in the Jarvis browser, hotkeys, `doctor`, `text`, `run`, `stop`), update blueprint-adjacent docs only through allowed paths (PROGRESS, ADRs, validation, INTERFACES changelog); ensure `docs/PROGRESS.md` lists each stage's final state and open items for Phases 7–8; tag `poc-v1`.

**Verification.** All markers: default selection, `browser_local`, `audio`, `llm_live`, `whatsapp_live` (self-chat), `e2e`; `COV-CRIT`; acceptance script report.

**Completion / Gate (POC gate).** A1–A16 pass with evidence; success metrics in PRD §13 met (zero unapproved/duplicate sends; every failure scenario yields a truthful spoken result); hardening checklist complete; owner signs off in `owner-decisions.md`. Only then may S11+ start.

---

## Post-POC Outline (expand with the owner before starting; each stage still follows the ritual in §0)

| Stage | Phase | Objective | Concrete tasks (to be detailed) | Gate |
|---|---|---|---|---|
| S11 | 7 | Desktop validation and contracts | Close V-10 on Notepad/Calculator/Settings; add `contracts/desktop.py` (`DesktopElementRef`, `DesktopSnapshot`, `DesktopLocator`, `DesktopAdapter` per INTERFACES §9) as MINOR; `FakeDesktopAdapter`; parser for the one-JSON-envelope-per-command output with error codes; install `agent-desktop` pinned | Contract suite green on fake |
| S12 | 7 | Desktop adapter | `adapters/desktop/{cli,parser,adapter}.py`; per-app allowlist and headed-input policy rows; negative tests (no a11y tree, elevated window, headless `type` denied); `tests/desktop_local/` | Notepad `set-value` + read-back, Calculator evaluation |
| S13 | 8 | Context builder | `agent/context_builder.py` per INTERFACES §10: interactive-only compaction, alias→`Locator` map, boundary markers with random id, token budget, secret masking; injection fixtures (F22) | Injection tests: no unexpected tool calls |
| S14 | 8 | Primitive tools and policy | `tools/primitives.py` (browser primitives exposed to the LLM, desktop primitives if S12 done); first-use-domain approval; L3 typed confirmation phrase; tool-argument provenance check for L2+ | Policy and provenance tests green |
| S15 | 8 | First new skills (one at a time) | Read-only status skills first (e.g. Vercel/Render dashboards, YouTube/Google lookups) with verifier, fixtures, policy rows; then one L2 skill with approval path | Per-skill DoD |
| S16 | 8 | Optional | Vision fallback (screenshots, approved), critic LLM call, preference memory (aliases), MCP `ToolProvider`; each requires an ADR with justification (D-07, R-23) | Per-item ADR + tests |
