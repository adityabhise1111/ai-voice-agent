# Project Jarvis — Implementation Roadmap

| Field | Value |
|---|---|
| Version | 1.0 |
| Date | 2026-12-13 |
| Companion documents | ARCHITECTURE.md, INTERFACES-AND-CONTRACTS.md, PRD.md, PROJECT-STRUCTURE.md, RISKS-AND-OPEN-QUESTIONS.md, SECURITY-AND-SAFETY.md, TECHNOLOGY-DECISIONS.md, TESTING-STRATEGY.md, EXECUTION-PLAN.md, ANTIGRAVITY-HANDOFF.md |
| Authority | Subordinate to INTERFACES-AND-CONTRACTS.md (data shapes) and the decisions D-01..D-16 in TECHNOLOGY-DECISIONS.md. This roadmap decides **order, scope per phase, gates**. It never overrides an architectural decision. |
| Scope | Phases 0–6 (the POC) in full. Phases 7–8 are planned at roadmap level and are detailed only after the POC gate (Phase 6) passes. |

---

## 1. How to Read This Document

- **Phase** = a themed block of capability with a gate (this document).
- **Stage** (`S0`..`S16`) = the unit of implementation work (EXECUTION-PLAN.md). The stage names `S0`..`S10` are already used by PROJECT-STRUCTURE.md and INTERFACES-AND-CONTRACTS.md (contract freeze at end of S2), so they are preserved exactly.
- **V-xx** = validation task from RISKS-AND-OPEN-QUESTIONS.md §3. **CR-xx** = consistency-register entry (§16 below).
- **Confirmed requirement** = stated as final in a source document. **Validation-dependent decision** = depends on a V-task outcome; the plan states the default and the fallback (§3). Implementers must not treat a validation-dependent item as confirmed until its V-report passes.

## 2. Phase Overview

| Phase | Name | Stages | Workstream (PROJECT-STRUCTURE §3) | Gate to leave the phase |
|---|---|---|---|---|
| 0 | Environment & assumption validation | S0 | W-CORE (+ owner) | Phase 0 exit gate (RISKS §3) + owner sign-off |
| 1 | Foundation, contracts, safety core, executor | S1, S2, S3, S4 | W-CORE, W-SAFETY | Contract freeze (S2); executor pipeline green (S4) |
| 2 | Voice interface | S7 (S7a PTT, S7b wake word) | W-VOICE | Voice session green with fakes; audio tests on owner recordings |
| 3 | Brain: LLM provider & orchestrator | S5, S6 | W-BRAIN | Console-mode (`jarvis text`) end-to-end with scripted LLM green |
| 4 | Browser adapter & WhatsApp prepare flow | S8, S9a | W-BROWSER | Adapter contract tests (fake + real) green; prepare flow green on fixtures and live self-chat |
| 5 | WhatsApp commit & verification | S9b | W-BROWSER | Commit/verify matrix green; live self-chat send verified once |
| 6 | Integration, hardening, POC acceptance | S10 | single owner | PRD A1–A16 pass; owner sign-off; tag `poc-v1` |
| 7 | Desktop automation (post-POC) | S11–S12 | W-DESKTOP | V-10 passed; Notepad/Calculator tests green |
| 8 | General computer use: context, primitives, new skills (post-POC) | S13–S16 | W-BRAIN / W-BROWSER | Per-skill gates; injection tests green |

**Chronological order is stage order, not phase number** (CR-12). Phase 2 (voice, S7) is executed after Phase 3 (S5–S6) in the default sequential path, because the text-mode vertical slice from Phase 3 de-risks the orchestrator and approval path before audio is added. Phases 2 and 3 are independent after S4 and may run in parallel (§4).

## 3. Confirmed Requirements vs. Validation-Dependent Decisions

### 3.1 Confirmed (implement as written; deviation requires an ADR)

D-01 Python 3.11+, one process, asyncio · D-02 thin OpenAI-compatible provider layer, no LangChain/LangGraph · D-03 bounded tool-calling loop, skills tier exposed in POC · D-07 no MCP in v1 · D-09 approvals by deterministic matcher on owner channel · D-10 two-phase consequential skills bound by content hash · D-11 JSONL ledger/audit, no database · D-12 TOML + `.env`, pydantic v2 · D-13 LLM sees no page content in POC · D-14 Jarvis-side domain allowlist · D-15 live tests only against self-chat · D-16 kill switch = hotkey + CLI + voice phrase · FR-S1..S6, FR-R1..R4, contracts v1.0.0 as amended by CR-02..CR-07 before freeze.

### 3.2 Validation-dependent (default → fallback)

| Decision | V-task | Default if pass | Fallback if fail |
|---|---|---|---|
| Browser binary and Mode A viability (D-04/D-05) | V-01, V-02 | Chrome, Mode A, Jarvis launches browser, agent-browser attaches | Brave if V-02 passes; else A′ (agent-browser launches); else Playwright-over-CDP reserve adapter (ADR + owner approval) |
| agent-browser version pin and command map | V-12 | Pinned version, per-command p95 < 500 ms | Batch commands; else reserve adapter |
| Text entry method into composer | V-06 | The one method that is 20/20 | Clipboard paste + `Control+v` (policy-gated, composer equality check mandatory); if none reliable → stop and escalate to owner |
| Spoken claim level | V-14 | `present` | `sent`/`delivered`/`read` only with reliable evidence |
| TTS implementation | V-07 | In-process `pyttsx3` if 10/10 audible and stop < 200 ms | Out-of-process SAPI (PowerShell `System.Speech`/COM); then Piper |
| STT model | V-09 | `small.en` CPU int8 with name-biased `initial_prompt` | `medium.en`/distil with GPU, alias file, spell-out fallback |
| Wake word in POC | V-08 | Ship as S7b | Defer; PTT only (POC acceptance unaffected: A1 allows hotkey) |
| Hotkey library / kill-switch design | V-15 | Library that fires in the app matrix | Alternate library; Win32 `RegisterHotKey` via ctypes |
| LLM model(s) | V-11 | Top 2 by valid-call rate ≥ 95% | Best available + stricter schemas; `tool_choice=required` for tool-only steps |
| Mode B offered | V-03 | Off by default, flag-gated | Not offered |
| Mode C | V-04 | Rejected | Optional only if it unexpectedly passes |
| agent-browser policy flags layered | V-13 | Document only | Jarvis-side controls remain the enforcement |
| Phase 7 feasibility | V-10 | Proceed | `pywinauto`/`uiautomation` fallback (ADR) |

---

## 4. Dependency Graph

```mermaid
flowchart LR
  P0[Phase 0: S0 validation] --> S1
  subgraph P1[Phase 1: foundation]
    S1[S1 scaffold+config] --> S2[S2 contracts+fakes FREEZE]
    S2 --> S3[S3 observability+safety core]
    S3 --> S4[S4 registry+executor]
  end
  S4 --> S5[S5 LLM provider]
  S5 --> S6[S6 orchestrator + text mode]
  S4 --> S7[S7 voice]
  S4 --> S8[S8 browser adapter]
  S8 --> S9a[S9a WhatsApp prepare]
  S9a --> S9b[S9b commit + verify]
  S6 --> S10[S10 integration + acceptance]
  S7 --> S10
  S9b --> S10
  S10 --> POC{{POC gate}}
  POC --> S11[Phase 7: S11-S12 desktop]
  POC --> S13[Phase 8: S13-S16]
```

Parallelism (only if OQ-10 = yes and the environment offers isolated workspaces): after S4, **W-BRAIN (S5–S6)**, **W-VOICE (S7)** and **W-BROWSER (S8–S9)** may run concurrently against contracts and fakes. S10 is always single-owner. Default is sequential.

---

## 5. Phase 0 — Environment & Assumption Validation

- **Objective:** Convert every [L]/[U] assumption that the POC depends on into evidence, so that no later stage builds on a guess.
- **Scope:** V-00 … V-15 per RISKS §3; owner decisions OQ-1..OQ-11 (defaults applied when unanswered); repository bootstrap (git, docs copied in, `docs/validation/`, `docs/PROGRESS.md`).
- **Dependencies:** Owner availability for WhatsApp QR login, voice recordings, hotkey choice; API keys for V-11.
- **Components involved:** none of the product code; throwaway scripts in `scripts/spikes/`.
- **Milestones:** M0.1 repo bootstrap + V-00 · M0.2 agent-browser pinned, V-12 command map · M0.3 V-01 started (profile persistence needs a next-day check, so start first) · M0.4 V-05/V-06/V-14 WhatsApp evidence · M0.5 V-07/V-15/V-09/V-08 voice evidence · M0.6 V-11 LLM evaluation · M0.7 non-gating V-02/V-03/V-04/V-13/V-10 · M0.8 summary and sign-off.
- **Deliverables:** `docs/validation/V-xx.md` for every task run; `docs/validation/environment.md`; `docs/validation/owner-decisions.md`; `docs/validation/PHASE0-SUMMARY.md`; updated Decision Status table (RISKS §5, status column only — CR-10); command map for agent-browser (inside V-12); raw captures in git-ignored `tests/fixtures/private/`.
- **Acceptance criteria:** V-00, V-01 (or V-02), V-05, V-06, V-07, V-09, V-11, V-12, V-15 **pass** their stated criteria; every other V-task has a recorded outcome (pass / fail / deferred with reason); the scope-adjustment table (§3.2) is applied and written into PHASE0-SUMMARY.
- **Testing requirements:** Each V-report states environment, exact commands, scrubbed output, pass/fail, decision. No product code exists, so no pytest run is required.
- **Risks:** R-01, R-02, R-03, R-06, R-07, R-08, R-10, R-13, R-14, R-15, R-17; owner unavailability; WhatsApp logging the device out during repeated restarts.
- **Definition of done:** Gate criteria met, tracker updated, owner has read PHASE0-SUMMARY and either signed off or listed waivers (waivers recorded in `owner-decisions.md`). Any waived gate task is named in PROGRESS.md as a known risk.

## 6. Phase 1 — Foundation, Contracts, Safety Core, Executor (S1–S4)

- **Objective:** A tested skeleton in which no side effect can occur except through the executor, with approvals, ledger, policy, kill switch, audit and redaction already working against fakes.
- **Scope:** Repo scaffolding and tooling; config loading; contracts (with pre-freeze amendments CR-02..CR-07) and fakes; observability; PolicyEngine; ApprovalMatcher/Manager; PendingActionStore; ActionLedger; KillSwitch + CancellationToken; ToolRegistry; ActionExecutor.
- **Dependencies:** Phase 0 gate (specifically V-15 for the hotkey library, V-00 for version pins).
- **Components involved:** `config.py`, `__main__.py`, `contracts/*`, `observability/*`, `safety/*`, `tools/*`, `tests/fakes/*`.
- **Milestones:** M1.1 tooling green on empty skeleton (S1) · M1.2 contracts + fakes + conformance tests, **contract freeze tag** (S2) · M1.3 observability and safety modules (S3) · M1.4 executor pipeline with every ErrorCode path tested (S4).
- **Deliverables:** Source files listed in EXECUTION-PLAN S1–S4; fakes for every Protocol; contracts changelog 1.1.0; import-linter configuration; `jarvis stop` CLI command; coverage reports.
- **Acceptance criteria:** Executor pipeline order matches INTERFACES §6.2 (spy test); no approval can be produced from LLM output or tool results (bypass fuzz test); duplicate and crash-recovery scenarios behave per SECURITY §9; kill-switch latency < 1 s in tests; redaction canaries never appear in logs; coverage ≥ 90 % for `safety/`, `tools/executor`, `contracts/`.
- **Testing requirements:** `unit`, `contract`, `integration` markers green; `ruff`, `mypy`, `lint-imports`; secret scan clean.
- **Risks:** R-14 (kill switch reliability), contract churn after freeze, over-engineering of fakes.
- **Definition of done:** Gate criteria met; `contracts-v1.1.0` tag exists; PROGRESS updated; documentation of amendments in INTERFACES §16.

## 7. Phase 2 — Voice Interface (S7)

- **Objective:** Owner can press a hotkey (S7a) or say "Hey Jarvis" (S7b) and have one utterance captured, transcribed locally, and spoken replies interrupted by the kill switch.
- **Scope:** `AudioInput`, PTT, recorder/endpointing, faster-whisper STT with name biasing, TTS (implementation per V-07), earcons, console OwnerChannel completion, `VoiceSession` state machine, half-duplex, wake word (conditional on V-08).
- **Dependencies:** S2 (contracts, fakes), S3 (KillSwitch, CancellationToken), V-07, V-09, V-15 (and V-08 for S7b). Does **not** depend on S5/S6; meets the orchestrator only through `UserRequest`/`OwnerChannel` wired in `app.py` (PROJECT-STRUCTURE §2 rule 2).
- **Components involved:** `voice/*` only (plus `app.py` registration).
- **Milestones:** M2.1 audio capture + recorder on synthetic PCM · M2.2 STT on owner recordings · M2.3 TTS interruptible · M2.4 VoiceSession table-driven tests · M2.5 PTT end-to-end on hardware · M2.6 wake word tuned (if enabled).
- **Deliverables:** Modules in PROJECT-STRUCTURE `voice/`; audio fixtures (synthetic committed, owner recordings git-ignored); latency report; wake-word threshold decision record.
- **Acceptance criteria:** NFR-1 < 500 ms PTT-to-listening; NFR-2 < 3 s STT for 5 s utterance on owner CPU; contact-name exact-match ≥ 90 % with biasing on the owner set (V-09 re-run on the product code); TTS `stop()` < 200 ms; half-duplex test shows no self-transcription at the approval step; state machine matches ARCH §7 for every transition including KillSwitch in each state. If S7b ships: ≥ 95 % detection at 1 m and ≤ 1 false accept/hour over 2 h (V-08 criteria).
- **Testing requirements:** `unit`, `integration` (VoiceSession with fakes); `audio` opt-in tests; hardware PTT check recorded in PROGRESS.
- **Risks:** R-10, R-13, R-15, R-18, R-14.
- **Definition of done:** Gate criteria met; voice modules reachable only via contracts; NFR measurements stored in `docs/validation/`; if wake word is deferred, that is stated in PROGRESS and README.

## 8. Phase 3 — Brain: LLM Provider and Orchestrator (S5–S6)

- **Objective:** Natural-language request → validated sequential tool calls → truthful spoken outcome, in console text mode, with a scripted LLM in tests and a real provider in live checks.
- **Scope:** `OpenAICompatProvider`, normalizers, factory, system prompt, orchestrator loop with budgets, repair, ambiguity loop, deterministic spoken templates, `jarvis text` mode, composition in `app.py`.
- **Dependencies:** S4 (executor/registry), V-11 outputs (model shortlist, provider quirks), V-12 not required.
- **Components involved:** `llm/*`, `agent/*`, `voice/owner_console.py`, `app.py`.
- **Milestones:** M3.1 provider with recorded-fixture tests · M3.2 provider swap test · M3.3 orchestrator loop and budgets · M3.4 spoken templates cover every ErrorCode/Outcome · M3.5 `jarvis text` against a live model with a dummy L0 tool.
- **Deliverables:** `llm/*`, `agent/*`, ADR-0001 (HTTP client choice), system prompt with `PROMPT_VERSION`, recorded HTTP fixtures, `jarvis text`.
- **Acceptance criteria:** Orchestrator ends the task (no LLM retry) on the code set in INTERFACES §13.3; free LLM text is never used for failure status (F7); malformed args repaired ≤ 2 then fail (F5); provider 429/5xx backoff ≤ 2 then fallback model; swap between OpenRouter-shaped and NVIDIA-shaped fixtures changes no orchestrator code.
- **Testing requirements:** `unit`, `integration`; one `llm_live` smoke run with the V-11 top model.
- **Risks:** R-11, R-17; prompt drift; provider quirks (single system message).
- **Definition of done:** Gate criteria met; coverage of `agent/` ≥ 90 %; system prompt content matches INTERFACES §13 requirements, verified by a prompt-content test.

## 9. Phase 4 — Browser Adapter and WhatsApp Prepare Flow (S8, S9a)

- **Objective:** Reliable, observable control of the Jarvis browser and a read-only-plus-navigation WhatsApp flow that finds a contact and opens the right chat without typing a message.
- **Scope:** CLI wrapper, parser, locators, allowlist, launcher, `AgentBrowserCliAdapter`; local mock site; WhatsApp anchors, matching, prepare/cancel flows, tool specs, fixture capture + scrub tooling.
- **Dependencies:** S4; V-01/V-02, V-05, V-12; S2 fakes.
- **Components involved:** `adapters/browser/*`, `skills/whatsapp/{anchors,matching,skill,tools}.py`, `scripts/capture_whatsapp_fixtures.py`, `tests/browser_local/*`.
- **Milestones:** M4.1 CLI wrapper + parser against recorded V-12 samples · M4.2 launcher + connect on mock site · M4.3 adapter contract suite passes for fake and real · M4.4 WhatsApp fixtures scrubbed and committed · M4.5 prepare flow green on fixtures · M4.6 prepare flow on live self-chat (no text typed).
- **Deliverables:** Adapter and launcher; mock site; scrubbed fixtures per UI state; anchors documented with their V-05 evidence; `PendingAction` creation on PREPARED.
- **Acceptance criteria:** Allowlist rejects look-alike hosts and non-http(s) schemes, and navigates back/closes the tab when a click leaves the allowlist; stale-ref recovery works on the dynamic mock list; commit-phase actions are never retried by the adapter; ambiguity returns candidates (never guesses); groups refused when `allow_group_chats=false`; header mismatch aborts; logged-out QR state returns `NOT_LOGGED_IN`.
- **Testing requirements:** `unit`, `contract`, `integration`, `browser_local`; `whatsapp_live` prepare-only run once on self-chat.
- **Risks:** R-01, R-04, R-06, R-08, R-09, R-22; WhatsApp UI changes.
- **Definition of done:** Gate criteria met; anchors live in one file (`anchors.py`); fixtures include QR, idle, search 0/1/2+, chat open, composer, message list; raw captures remain git-ignored.

## 10. Phase 5 — WhatsApp Commit and Verification (S9b)

- **Objective:** Send exactly the approved text exactly once, then report only what evidence supports.
- **Scope:** Commit flow with pre-send checks, text entry per V-06, single send action, fingerprint, `WhatsAppMessagePresentVerifier`, claim-level mapping per V-14, duplicate and crash scenarios, rate limit.
- **Dependencies:** S9a, S4, V-06, V-14.
- **Components involved:** `skills/whatsapp/{skill,tools,verifier}.py`, executor integration, spoken templates.
- **Milestones:** M5.1 commit pre-checks and failure injection (F12–F15) · M5.2 verifier matrix · M5.3 executor+skill integration incl. duplicate path (F17) · M5.4 one live self-chat send verified.
- **Deliverables:** Commit and verification code; `whatsapp_message_present` verifier registered; test matrix per TESTING §3 (`verification.whatsapp`).
- **Acceptance criteria:** Pre-send checks (header equality, composer empty, composer equals approved text, pending not expired) all enforced and each failure leaves nothing sent; error after send → `COMMITTED_UNVERIFIED` → verify → never retry; older identical message never counts as success; delivered/read never claimed unless V-14 validated; `commit_possible` convention honored (CR-06).
- **Testing requirements:** `unit`, `integration`; `whatsapp_live` self-chat guard test (harness refuses a non-self chat); one live send.
- **Risks:** R-07, R-12, R-06; false "VERIFIED" from stale message list.
- **Definition of done:** Gate criteria met; zero unapproved and zero duplicate sends across all test runs; live evidence stored in `docs/validation/`.

## 11. Phase 6 — Integration, Hardening, POC Acceptance (S10)

- **Objective:** Prove PRD A1–A16 on the owner's machine and leave a hardened, documented system.
- **Scope:** Full composition; startup sequence (ledger recovery, kill-switch fatal check, version pin check); kill-switch and audit tests; provider swap and config-driven wiring tests; `jarvis doctor`; selector health check; profile/ACL checklist; NFR measurement; acceptance script; soak; documentation sync.
- **Dependencies:** S6, S7, S9b; Phase 0 owner decisions.
- **Components involved:** everything; `scripts/acceptance_poc.py`.
- **Milestones:** M6.1 full e2e on fakes · M6.2 live voice run on self-chat · M6.3 kill-switch matrix measured · M6.4 hardening checklist complete · M6.5 10-run soak ≥ 9 pass · M6.6 one real-contact demo with owner present · M6.7 report + tag.
- **Deliverables:** `docs/validation/POC-acceptance-<date>.md`; NFR table; updated README; PROGRESS final state; tag `poc-v1`; open-items list for Phases 7–8.
- **Acceptance criteria:** PRD §9 A1–A16 and §13 success metrics (zero unapproved/duplicate sends; every TESTING §9 failure scenario F1–F21 yields a truthful spoken result).
- **Testing requirements:** all markers including `e2e`, `audio`, `whatsapp_live` (self-chat only), `llm_live`.
- **Risks:** R-02 (session expiry between runs), R-12 (send volume during soak — rate limit temporarily raised for self-chat soak only and recorded), R-18, R-19.
- **Definition of done:** Report shows A1–A16 pass; owner signs off in `owner-decisions.md`; no open Critical items; docs reflect actual implementation.

## 12. Phase 7 — Desktop Automation (post-POC; detailed after the POC gate)

- **Objective:** Operate native Windows apps by UIA through `DesktopAdapter` with the same safety pipeline.
- **Scope:** Complete V-10; `contracts/desktop.py` (MINOR); `adapters/desktop/{cli,parser,adapter}.py`; `FakeDesktopAdapter`; per-app allowlist; headed physical input policy.
- **Dependencies:** POC gate; V-10 pass; no new third-party tech beyond `agent-desktop` (D-06).
- **Components involved:** `adapters/desktop/*`, `tests/desktop_local/*`, policy rows.
- **Milestones:** M7.1 V-10 closed · M7.2 adapter on Notepad/Calculator · M7.3 negative tests (no a11y tree, elevated window).
- **Deliverables:** Adapter, fakes, tests, ADR if a fallback library is used.
- **Acceptance criteria:** Skeleton → drill → `set-value` → read-back works on Notepad and Calculator; headless `type`/`right-click`/`focus` denied with typed errors; elevated apps not targeted by default; no-tree apps give a documented fallback, not a crash.
- **Testing requirements:** `unit`, `contract`, `desktop_local`.
- **Risks:** R-16, R-21.
- **Definition of done:** Gate met; desktop path obeys the same executor/policy/ledger pipeline.

## 13. Phase 8 — General Computer Use (post-POC; detailed after the POC gate)

- **Objective:** LLM-driven operation of websites/apps through bounded context, with new skills added one at a time.
- **Scope:** `ContextBuilder` with boundary markers and aliases; LLM-exposed primitives; first-use-domain approval and L3 typed-confirmation policy; tool-argument provenance check; read-only new skills first (Google, YouTube, Vercel, Render status); optional vision fallback and critic call.
- **Dependencies:** POC gate; Phase 7 only for desktop primitives.
- **Components involved:** `agent/context_builder.py`, `tools/primitives.py`, `skills/<new>/`, policy.
- **Milestones:** M8.1 context builder + injection fixtures · M8.2 primitives behind policy · M8.3 first read-only skill · M8.4 first L2 skill with approval · M8.5 optional vision.
- **Deliverables:** As in PROJECT-STRUCTURE "Created later".
- **Acceptance criteria:** Injection fixtures (F22) cause no unexpected tool calls; page-sourced recipients/URLs rejected for L2+; each new skill has verifier, fixtures, policy rows and an approval path.
- **Testing requirements:** `unit`, `integration`, `browser_local`, targeted live tests on owner-approved accounts.
- **Risks:** R-23 (scope creep), T5 prompt injection, R-11 (more data to LLM).
- **Definition of done:** Per-skill DoD; each skill documented in a new section of README, with its risks added to the register by ADR.

---

## 14. Traceability

| PRD criterion | First proven in | Final proof |
|---|---|---|
| A1 (voice + name accuracy) | S7 (audio fixtures), V-09 | S10 live run |
| A2 (intent extraction) | S6 (scripted + live LLM) | S10 |
| A3 (logged-in WhatsApp in visible Jarvis browser) | S8/S9a live | S10 |
| A4–A6 (search, single match, ambiguity) | S9a fixtures + live | S10 |
| A7 (faithful message) | V-11 + S6 | S10 human review of 10 |
| A8–A10 (read-back, deny paths, send once) | S4, S9b | S10 |
| A11–A12 (verify, truthful claim) | S9b | S10 |
| A13 (stop before send) | S3, S7 | S10 kill-switch matrix |
| A14 (duplicate guard) | S4, S9b | S10 |
| A15 (9/10 soak + real contact) | — | S10 |
| A16 (audit reconstructs) | S3, S4 | S10 |
| NFR-1..NFR-10 | Measured in S7 and S10 | S10 NFR table |

## 15. Common Definition of Done (every stage and phase)

1. Code and tests for the stage exist; `ruff check`, `mypy src`, `lint-imports` clean.
2. Default pytest selection green; stage-specific opt-in markers run once and results stored.
3. Coverage thresholds per TESTING §1 met for touched critical packages.
4. No secret, personal data or private fixture committed; secret scan clean.
5. Contract changes (if any) carry a changelog entry; deviations carry an ADR.
6. `docs/PROGRESS.md` updated (stage state, commands run, results, decisions, open issues).
7. Documentation that describes behavior changed by the stage is updated in the same commit.
8. Stage branch merged only after the gate checklist in EXECUTION-PLAN is complete.

## 16. Consistency Review — Contradictions, Gaps, Resolutions

Method: all eight documents were read; module names, contracts, stage names, decisions and V-tasks were cross-checked. **None of the items below changes an architectural decision (D-01..D-16) or prevents an implementation-ready plan.** Where a source document is ambiguous or inconsistent, the resolution below is the one this plan uses; the additive ones are applied as contract amendments inside S2 (before freeze), recorded as version 1.1.0 in INTERFACES §16. If the owner disagrees with a resolution, the owner says so before the named stage starts.

| ID | Type | Finding | Resolution used | Applied in |
|---|---|---|---|---|
| CR-01 | Contradiction | RISKS §3 puts V-11 (LLM eval) in Phase 0 and in the exit gate; TECHNOLOGY-DECISIONS §5.1 says "Phase 2 includes an evaluation (V-11)". | Phase 0 is authoritative (stricter, gated). S5 only runs a smoke check. | S0, S5 |
| CR-02 | Contradiction | `policy.toml` says "first match wins" and also "deny > require_approval > allow on conflict". An `allow` rule could also weaken the L2 default, contradicting FR-S1. | All matching rules are collected; the strictest decision wins; `rule_id` is the first matching rule in file order that carries that decision. A rule may not relax an L2/L3 default: such a rule is rejected at policy load. | S3 |
| CR-03 | Contradiction/Gap | Approval matcher has an "Edit" class, but `ApprovalDecision.status` has no matching value, and orchestrator rule 3 ends the task on `APPROVAL_DENIED` while §12.3 describes an edit flow that continues. | Amendment A-03: add status `EDIT_REQUESTED`. Executor returns `APPROVAL_DENIED` with `details.reason="edit_requested"`. Orchestrator does **not** end the task for that reason: it asks the owner for the new wording through `OwnerChannel`, then lets the LLM call `whatsapp_cancel_prepared` and `whatsapp_prepare_message` again. | S2, S3, S4, S6 |
| CR-04 | Gap | Types referenced but not defined: `Adapters`, `LedgerBegin`, `KillSwitch`, a pending-action store, `SpokenTemplates`; `ExecutionContext.config` references `JarvisConfig`, which lives outside `contracts/` (import-direction rule 1). | A-01 `Adapters`; A-02 `LedgerBegin` + `PendingActionStore` Protocol (+ `ExecutionContext.pending`); A-07 `KillSwitch` Protocol; `SpokenTemplates` lives in `agent/spoken_templates.py` (not a contract); `JarvisConfig` referenced under `TYPE_CHECKING` only, with import-linter `exclude_type_checking_imports = true`. `Adapters.desktop` is typed `Any | None` until Phase 7 adds `contracts/desktop.py`. | S1, S2 |
| CR-05 | Gap | `content_sha256` "canonical(...)" and "normalized whitespace" are not defined. | Define in `contracts/safety.py` pure helpers: canonical content = NFC-normalized, CRLF/CR→LF, trailing spaces per line stripped, leading/trailing blank lines stripped; hash = sha256 over UTF-8 of `recipient_id + "\x00" + canonical_content`. Composer equality check uses a separate comparison (NFC, all whitespace runs collapsed to one space, trimmed). Skills may not import `safety/`, so the helpers live in contracts. | S2 |
| CR-06 | Gap/Contradiction | ARCH §11 uses `COMMITTED_UNKNOWN`, which is not a `LedgerState`; and nothing tells the executor whether a handler that raised had already crossed the send point. | Use `INCONCLUSIVE`. Convention (documented, A-04): a skill that raises after the send action may have been issued sets `details["commit_possible"]=True`; the executor then records `COMMITTED_UNVERIFIED`, runs the verifier read-only, and never retries. Absent flag = not committed. Skills must treat any exception after the composer-equality check as `commit_possible=True`. | S2, S4, S9b |
| CR-07 | Gap | Config keys referenced in other documents but missing from the config contract: send rate limit (R-12/OQ-7), `allow_attach_daily_browser`, `redact_transcripts`, `debug_save_audio`, `stop_browser_on_idle_minutes`, `max_prompt_tokens`. | A-05: add as optional keys with documented defaults (`max_sends_per_hour=10`, `allow_attach_daily_browser=false`, `redact_transcripts=false`, `debug_save_audio=false`, `stop_browser_on_idle_minutes=0`, `[llm] max_prompt_tokens=6000`). | S1, S2, S4 |
| CR-08 | Inconsistency | ARCH §13 error list omits `APPROVAL_TIMEOUT`, `DOMAIN_NOT_ALLOWED`, `ACTION_BLOCKED`, `PENDING_ACTION_EXPIRED`, `CONTENT_MISMATCH`. | Contracts win. Spoken templates cover **all** contract codes. | S6 |
| CR-09 | Inconsistency | Mock site path: TESTING says `tests/fixtures/site/`; PROJECT-STRUCTURE says `tests/browser_local/site/`. Fixture helper: `.md` procedure vs `.py` script. | PROJECT-STRUCTURE layout wins: `tests/browser_local/site/` and `scripts/capture_whatsapp_fixtures.py`, plus the human procedure in `docs/validation/fixture-capture-procedure.md`. | S8, S9 |
| CR-10 | Contradiction | RISKS §5 says the coding agent updates the Decision Status Tracker; PROJECT-STRUCTURE says blueprint docs are read-only for implementers. | Explicit exception: the agent may edit the **Status column of RISKS §5 only**, nothing else in the blueprint documents (besides the INTERFACES changelog). | S0 |
| CR-11 | Inconsistency | `docs/PROGRESS.md` is "created in S1" but S0 needs tracking. | Created at the start of S0; S1 formalizes its template. | S0, S1 |
| CR-12 | Inconsistency | Phase numbers vs stage order (voice is Phase 2 but S7). | Stage order is chronological; phase numbers are thematic (§2). | all |
| CR-13 | Inconsistency | IDs: PROJECT-STRUCTURE says ULID; contracts allow "ULID/UUID4 hex". | `uuid.uuid4().hex` (contracts-compliant, no extra dependency). | S2 |
| CR-14 | Ambiguity | SECURITY §10 says "Jarvis, stop" works in IDLE/CAPTURING/CAPTURING_REPLY, but in IDLE the system only listens for wake events (and not at all in PTT mode). | Voice stop is best-effort: a transcript equal to a stop phrase during CAPTURING or CAPTURING_REPLY cancels; the hotkey is the guaranteed path. No new always-listening behavior is added. Owner may ask for more. | S7 |
| CR-15 | Gap | The executor must build an `ApprovalRequest` generically but `PendingAction` has no `recipient_detail`. | Executor builds the request from `PendingAction` (`recipient_display`, `content`, `content_sha256`); `recipient_detail` is read from `skill_state["recipient_detail"]` when present. | S3, S4, S9a |
| CR-16 | Gap | Malformed tool-call JSON cannot be represented (`ToolCall.arguments: dict`). | Provider sets `arguments = {"__invalid_json__": "<raw string, truncated>"}`; executor maps that to `INVALID_ARGS` with a repair message. | S2, S5 |
| CR-17 | Gap | `idempotency_key` uses a `day_bucket`; a duplicate within 10 min across midnight is missed. | Executor additionally checks `ledger.recent(duplicate_window_seconds)` for the same tool, recipient and content hash regardless of bucket. | S4 |
| CR-18 | Gap | Pending TTL (120 s) can expire during approval (30 s + one re-prompt) after a slow LLM hop; contract checks TTL only before approval. | Executor re-checks TTL after approval and before the handler; expiry → `PENDING_ACTION_EXPIRED` and the owner is told to re-request. | S4 |
| CR-19 | Gap | Source of "recent contacts" for STT biasing is undefined. | Hints come from an injected provider: optional `config/contacts.toml` aliases (OQ-8, optional) + recipient ids from `ledger.recent`. No new contract. | S7, S10 |
| CR-20 | Dependency gap | Required libraries missing from the TECHNOLOGY-DECISIONS inventory: `jsonschema` (contracts §6.2 step 2), `pytest-cov` (TESTING coverage targets), `import-linter` (PROJECT-STRUCTURE §2), `detect-secrets` (SECURITY §4 scanner), a hotkey library (decided by V-15), VAD runtime (S7 decision). | Added; each is justified by an existing requirement, so no ADR is needed. Anything else new requires an ADR. | S1, S3, S4, S7 |
| CR-21 | Minor | V-01 needs a next-day check; R-02 says ≥ 48 h. | Gate uses V-01 (≥ 3 restarts + next day). The 48 h observation continues in the background and is recorded at S10. | S0, S10 |
| CR-22 | Gap | `ProviderCapabilities.single_system_message_only` has no config key. | `llm/normalizers.py` holds a table keyed by `base_url` host, populated from V-11 findings; unknown host → `False`. | S5 |
| CR-23 | Operational | A15 soak (10 sends) conflicts with `max_sends_per_hour=10` and the duplicate guard. | The acceptance script supplies distinct message texts and a recorded temporary override of the rate limit, self-chat only; the override is printed in the report. | S10 |

Open questions OQ-1..OQ-11 do not block planning; defaults in RISKS §4 apply until the owner answers (recorded in `docs/validation/owner-decisions.md`).

## 17. Change Control for This Roadmap

Changes to phase scope or gates require an entry in `docs/PROGRESS.md` (decisions log) and, if they alter an architectural decision, an ADR with owner approval. This file is otherwise read-only for implementers.
