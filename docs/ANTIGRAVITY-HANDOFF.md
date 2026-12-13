# Project Jarvis — Antigravity Handoff

| Field | Value |
|---|---|
| Version | 1.0 |
| Date | 2026-12-13 |
| Audience | Antigravity, acting as the implementing engineer |
| Mission | Implement Jarvis (Windows-first personal desktop AI agent) from the eleven blueprint documents, one stage at a time, testing each stage before moving on, until the WhatsApp POC passes PRD A1–A16. |

You are being handed a **specification, not a sketch**. Every architectural decision has been made and documented. Your job is to build it faithfully, validate what the documents flag as unverified, test continuously, and keep the documentation true.

---

## 1. First Actions (do these before writing any product code)

1. **Read all eleven documents completely**, in the order in §2. Do not skim the contracts or the execution plan.
2. **Inspect the real environment**: operating system and build, Python and Node versions, whether the repository exists and what it contains (`git status`, directory listing), installed browsers, audio devices, which tools you can run. Record findings in `docs/validation/environment.md` (stage S0 task V-00). Do not assume the machine matches the documents.
3. **Check the repository against PROJECT-STRUCTURE.md.** If files already exist, reconcile them with the documented layout; do not duplicate or silently overwrite existing work. Report discrepancies in `docs/PROGRESS.md`.
4. **Read the consistency register** (IMPLEMENTATION-ROADMAP.md §16, entries CR-01..CR-23). It lists where source documents disagree or are silent and which resolution this plan applies. Apply those resolutions. If you believe one is wrong, write an ADR and ask the owner before the affected stage starts; do not silently pick differently.
5. **Create `docs/PROGRESS.md`** (template in §9) and start the S0 checklist.
6. **Batch your questions to the owner once** (OQ-1..OQ-11 in RISKS §4). The defaults in that table apply to anything unanswered. Do not stall waiting; continue with defaults and record them.

## 2. How to Use Each Document

Read in this order the first time. After that, use them as a lookup system.

| # | Document | What it is for | When you consult it | Authority |
|---|---|---|---|---|
| 1 | **PRD.md** | What the product must do and the acceptance criteria A1–A16, NFR targets, non-goals | Start of the project; whenever scope is questioned; at S10 | Defines "done" for the POC |
| 2 | **ARCHITECTURE.md** | Components, responsibilities, threading, flows, state machines, error architecture | Before every stage (find the component and its flow) | Second to contracts on data shapes |
| 3 | **INTERFACES-AND-CONTRACTS.md** | Exact types, Protocols, tool schemas, executor pipeline order, config schema, versioning rules | While writing any code that crosses a module boundary | **Highest** for data shapes, names, boundaries |
| 4 | **PROJECT-STRUCTURE.md** | Directory layout, dependency rules, module ownership, naming | When creating any file; when an import feels awkward | Layout and import rules |
| 5 | **TECHNOLOGY-DECISIONS.md** | Which technology and why, evidence labels, alternatives rejected, licensing | Before adding or swapping any dependency; when a tool misbehaves | Final for D-01..D-16 |
| 6 | **SECURITY-AND-SAFETY.md** | Threat model, approval rules, duplicate prevention, kill switch, logging, WhatsApp safety | Before touching safety, adapters, skills, logging | Safety invariants are non-negotiable |
| 7 | **RISKS-AND-OPEN-QUESTIONS.md** | Risks, validation tasks V-00..V-15, owner questions, decision tracker | Stage S0; whenever you depend on an [L] or [U] assumption | Defines what must be validated |
| 8 | **TESTING-STRATEGY.md** | Test layers, markers, fakes, fixtures, failure scenarios F1–F22, acceptance mapping | When writing tests; before declaring a stage done | Defines how stages are verified |
| 9 | **IMPLEMENTATION-ROADMAP.md** | Phases, gates, confirmed vs validation-dependent decisions, consistency register | At phase boundaries; when two documents seem to conflict | Order and gates |
| 10 | **EXECUTION-PLAN.md** | The stage-by-stage task list. **Your daily driver.** | Constantly: it tells you what to build next, in which files, how to verify | Binding for sequence and task breakdown |
| 11 | **ANTIGRAVITY-HANDOFF.md** (this file) | How to behave | At the start, and whenever you are unsure what to do | Operating rules |

**Precedence when documents disagree** (consult CR-xx first; if the case is not listed):
contracts (data shapes) > TECHNOLOGY-DECISIONS (decisions) > SECURITY (safety rules; always take the stricter reading) > PROJECT-STRUCTURE (layout) > ARCHITECTURE (flows) > EXECUTION-PLAN (order/tasks) > TESTING-STRATEGY > PRD (scope). Add the new inconsistency to the register through `docs/PROGRESS.md` and an ADR; do not leave it undocumented.

## 3. Architectural Invariants You Must Preserve

These come from the blueprint. Changing any of them needs an ADR and the owner's approval.

1. **One Python process, asyncio.** No multiprocessing framework, no broker. External tools run as subprocesses.
2. **The LLM only proposes tool calls.** The `ActionExecutor` is the **only** path to side effects. It runs the pipeline in INTERFACES §6.2 in that order.
3. **Approval comes only from the owner channel** (microphone via `VoiceSession`, or console), matched by the **deterministic** `ApprovalMatcher`. Never from LLM output, page content or tool results. Approval is bound to `content_sha256` and is single-use.
4. **Two-phase consequential skills**: `prepare` (no external effect) then approved `commit`. Never collapse them.
5. **A successful call is not a successful task.** Verification is independent and claims are limited to what evidence supports (`spoken_claim_level`). Never claim delivered/read without V-14 evidence.
6. **No retry after the commit point.** Ever. Ambiguous state → `INCONCLUSIVE` → tell the owner to check.
7. **In the POC the LLM never receives page content.**
8. **No ref leaks from the browser adapter.** Skills use `Locator`s; refs live and die inside one adapter action.
9. **Domain allowlist enforced by Jarvis**, because agent-browser's own allowlist is unavailable in attach modes.
10. **Dependency rules** (PROJECT-STRUCTURE §2) are enforced by import-linter. `voice` and `agent` never import each other; `skills` use adapters only through the `BrowserAdapter` Protocol; `app.py` is the only composition root.
11. **Failure speech comes from templates keyed by error code**, not from free LLM text.
12. **Fail closed.** When uncertain: do nothing, say so, return control to the owner.
13. **Simplicity.** Technologies explicitly rejected or deferred stay out: LangChain, LangGraph, MCP, databases, GUI/dashboard, vector stores, multi-agent frameworks, cloud backend, telemetry. The Playwright adapter exists only as a reserve if validation fails.

## 4. Operating Loop (one stage at a time)

For **each** stage in EXECUTION-PLAN.md, in order S0 → S1 → … → S10:

1. **Entry check.** Re-read the stage section and every document section it cites. Confirm the preceding stage's gate is complete and recorded. Confirm every `VALIDATE-FIRST` item has a passing V-report. If a validation is missing, run it first (it is a task, not a favor to ask for).
2. **Branch** `stage/Sn-<slug>`; add a PROGRESS entry "Sn started".
3. **Implement the tasks in the listed order**, creating or modifying only the files the stage lists (plus tests and docs they imply). Do not pull work forward from later stages. Do not invent flags, selectors, thresholds or schemas: use the contracts, or the numbers recorded in the V-reports (`NO-INVENT`).
4. **Test as you go.** Write the tests with the code, against fakes first. Run `CHECK` frequently (command defined in EXECUTION-PLAN §0).
5. **Run the stage verification** exactly as written, including opt-in markers listed for the stage (`browser_local`, `audio`, `llm_live`, `whatsapp_live`). Live tests run **once per stage** after the fake-based tests are green, and only as permitted in §6.
6. **Fix what you find.** If a failure reveals a defect in an earlier stage, fix it there, add a `test_regression_<id>` test, and note it in PROGRESS. If it reveals a wrong assumption in the documents, follow §7.
7. **Sync documentation** (§8) in the same change as the code it describes.
8. **Gate.** Walk the stage's "Completion / Gate" list and the common Definition of Done (ROADMAP §15). Record evidence (commands, results) in PROGRESS. Only then merge and start the next stage.

Never skip a stage gate to "save time". Never start a stage whose gate is open, except where the owner explicitly enables parallel workstreams (§10).

## 5. Validating Unresolved Assumptions

The blueprint distinguishes **confirmed requirements** (implement as written) from **validation-dependent decisions** (ROADMAP §3). Evidence labels in the documents: **[V]** verified in documentation; **[L]** likely, needs a prototype; **[U]** unknown, needs an experiment.

- **Never build on [L]/[U] before its V-task has passed.** Examples: Mode A launch flags and login persistence (V-01), WhatsApp anchors (V-05), text entry method (V-06), status indicators (V-14), TTS stop behavior (V-07), hotkey reliability (V-15), model tool-call reliability (V-11).
- **Document-verified is not machine-verified.** Even [V] facts (e.g. agent-desktop on Windows, "not run" by its docs' authors) are re-checked on this machine when a stage depends on them.
- **Write each result down** in `docs/validation/V-xx.md` with environment, exact commands, scrubbed output, pass/fail and decision; update the Status column of RISKS §5 (the only permitted edit to a blueprint document apart from the INTERFACES changelog, per CR-10).
- **When validation fails**, use the fallback in ROADMAP §3.2 and RISKS (e.g. Mode A → Brave → agent-browser-launch → Playwright reserve; in-process TTS → out-of-process SAPI; wake word → PTT only). A fallback that changes a decision D-xx needs an ADR plus owner approval. **A fallback that would weaken a safety rule is not allowed**; stop and escalate instead.
- **If no reliable composer text-entry method exists (V-06), stop and escalate.** Do not ship an unreliable send path.
- **Waivers** come only from the owner, in writing, recorded in `docs/validation/owner-decisions.md` and PROGRESS.

## 6. Autonomy and Approvals

### 6.1 Decide yourself (do not ask)

Naming inside the documented layout; internal helper functions; test structure; library minor versions within the pinned policy; error message wording where no template is specified; log formatting; choice between equivalent implementations that the documents leave open (record the choice in PROGRESS or an ADR when it is architectural); fixing bugs; refactoring within a stage; resolving ordinary ambiguities by the CR register or by the most conservative reading; picking thresholds from V-report data. Do **not** pause to request approval for routine implementation decisions, and do not ask the owner questions you can answer from the documents or by an experiment.

### 6.2 Ask the owner first (sensitive or irreversible)

| Action | Rule |
|---|---|
| Any real WhatsApp send | Only through the `whatsapp_live` harness that **refuses any chat other than the owner's self-chat** (D-15). The very first real send (V-06 in S0) needs the owner's explicit go-ahead. Any send to a real contact: the owner is present and approves it personally (A15 demo). Never test against other chats. |
| Logging into accounts, entering credentials, scanning QR | `OWNER-ACTION`. Never type credentials. |
| Recording the owner's voice | `OWNER-ACTION`; recordings stay in git-ignored `tests/fixtures/private/`. |
| Deleting the Jarvis browser profile, `state/`, or ledger; killing the owner's browser; uninstalling anything | Ask. Prefer `jarvis doctor` guidance over deletion. |
| System-level changes (global installs, firewall, registry, elevation, BitLocker, scheduled tasks) | Ask. Local, per-project installs (venv, local `node_modules`) need no approval. |
| Exposing anything to the network, `--remote-debugging-address`, tunnels, remote desktop forwarding | Forbidden. |
| `git push`, force operations, rewriting history, publishing packages | Ask. |
| MAJOR contract change, deviation from a D-xx decision, adding a technology not justified in the documents (beyond CR-20) | ADR + owner approval. |
| Spending money on APIs beyond the V-11 budget you stated and the owner accepted | Ask. |
| Weakening, disabling or skipping a safety test, policy default, or the kill switch | **Not permitted.** Escalate. |
| Anything touching banking, email recovery, password managers | Forbidden in the Jarvis profile. |

### 6.3 Escalation format

When blocked after a good-faith investigation (two distinct approaches tried, logs read), stop that task and write a short note in PROGRESS and to the owner: *what you tried, what you observed (scrubbed), what you recommend, what decision you need.* Continue with independent work meanwhile.

## 7. Handling Contradictions and Documentation Gaps

1. Look in the register (ROADMAP §16). If listed, apply the resolution.
2. If not listed: choose the **safer and more conservative** reading, note it in PROGRESS "Decisions log" with the sources, and continue.
3. If the choice affects a contract: MINOR (additive, optional) → add a changelog row in INTERFACES §16 before use; MAJOR → ADR + owner.
4. If it affects a safety rule: take the stricter behavior and ask the owner whether to relax it.
5. Never edit an existing blueprint document to hide a conflict.

## 8. Keeping Documentation Synchronized

| Artifact | Update when |
|---|---|
| `docs/PROGRESS.md` | At the start and end of every stage, after each gate item, whenever a decision is made or a defect found |
| `docs/validation/*` | Every V-task, every live run, every NFR measurement, hardening evidence |
| `docs/adr/NNNN-title.md` | Any deviation, any non-trivial choice the documents delegated (e.g. ADR-0001 HTTP client), any fallback taken |
| INTERFACES §16 changelog | Any contract change after S2 freeze |
| RISKS §5 status column | When a V-task decides something |
| README.md | When install, run, hotkeys, or limitations change |
| Fixtures docs / `tests/fakes/README.md` | When fixture or scenario formats change |

Blueprint documents are otherwise **read-only**. If a blueprint statement is no longer true because reality differs, record it in an ADR or PROGRESS; the owner decides whether to revise the blueprint. A stage is not done while its code and its documentation disagree.

## 9. Tracking Progress

`docs/PROGRESS.md` is the **source of truth** for what is done, even if your environment also provides its own task list or planning view. Keep both consistent. Use this structure:

```
# Progress
## Current state
Stage: Sn (<name>) — <not started | in progress | gate pending | done>
Last updated: <date>   Contract version: x.y.z   Tag(s): ...

## Stage checklist
| Stage | Status | Gate evidence (commands + result) | Date | Notes |
| S0 | ... |

## Validation status (mirror of RISKS §5)
| Decision | V-task | Result | Report |

## Decisions log
- <date> <decision> — sources — rationale — ADR link if any

## Open issues / outstanding work
| ID | Description | Severity | Stage that owns it | Status |

## Owner touchpoints
| Item | Requested | Answered | Default applied |

## Live test log (self-chat only)
| Date | Stage | Test | Result | Evidence file |
```

Every gate item you check must cite evidence (a command and its summarized result, or a report path). "Should work" is not evidence.

## 10. Parallel Workstreams (optional)

OQ-10 asks whether the owner wants parallel work. Default is **sequential**. Only if the owner says yes **and** your environment provides isolated workspaces or branches per workstream, then after the S2 contract freeze and a green S4 you may run W-BRAIN (S5–S6), W-VOICE (S7) and W-BROWSER (S8–S9) concurrently, each against contracts and fakes, with module ownership per PROJECT-STRUCTURE §3. Rules: no workstream edits another's modules; contract changes go through W-CORE with a changelog row; each workstream keeps its own PROGRESS section; S10 is always done by one agent after all three gates are green.

## 11. Avoiding Unnecessary Complexity and Unrelated Changes

- Implement exactly what the stage lists. No speculative abstractions, no extension points beyond the documented Protocols, no premature generalization to macOS/Linux, no GUI.
- Do not refactor or reformat unrelated code. Do not rename things documented in the contracts.
- Prefer stdlib and the documented dependencies. A new dependency needs a one-line justification tied to a requirement in the documents (as done for CR-20); otherwise an ADR.
- Create only the folders the current stage needs (PROJECT-STRUCTURE principle).
- Do not build Phase 7/8 features during the POC. Capture ideas in PROGRESS "Open issues".
- Keep each pull of scope visible: if a task feels larger than listed, split it inside the stage and note it; do not silently expand.

## 12. Safety and Quality Rules While Coding

- Secrets only via environment variables named in config. Never print, log, commit, or paste `.env`, API keys, cookies, or profile contents. Run the secret scan before each merge.
- Message bodies are not logged (hash + length) except under the dev-only switch.
- Fixtures committed to git are **scrubbed**; raw captures live in `tests/fixtures/private/` (git-ignored).
- Tests must not require network, microphone, speakers or a real browser unless marked `llm_live`, `audio`, `browser_local`, `whatsapp_live`, `desktop_local` or `e2e`.
- Live tests may retry **observations**, never **actions**. Quarantine flaky tests with an issue entry; never hide a duplicate-send risk behind a retry.
- Every defect gets a regression test.
- Type hints everywhere, `from __future__ import annotations`, async-first I/O, blocking calls via `asyncio.to_thread`/executors.

## 13. Owner Touchpoints (batch these; do not interrupt per item)

| When | What you need from the owner |
|---|---|
| S0 start | Answers to OQ-1..OQ-11 (or confirmation that defaults apply); API keys placed in environment variables; permission to install pinned tools locally |
| S0 | Log into WhatsApp Web once in the Jarvis profile; create two test contacts with a shared prefix; record 30 voice utterances and the wake-word samples; press hotkeys in elevated/full-screen cases; review 10 LLM-composed messages for faithfulness; first self-chat send go-ahead |
| S3 | Press the kill hotkey once to confirm registration |
| S7 | One live PTT session; confirm headphones vs speakers |
| S9 | Review scrubbed fixtures before commit; self-chat live runs go-ahead |
| S10 | Voice runs for A1/A15; real-contact demo; read the acceptance report and sign off |

## 14. Final Handback

When S10's gate is complete, deliver: the POC acceptance report path, the final PROGRESS, list of ADRs, known limitations (WhatsApp policy risk R-12, UI drift, CDP residual risk), open items for Phases 7–8, and the exact commands to install, run, stop and diagnose Jarvis.

## 15. Kickoff Instruction (paste this as the first task)

> Read ANTIGRAVITY-HANDOFF.md, then read the other ten Jarvis documents in the order given in its §2. Inspect this machine and repository, create `docs/PROGRESS.md`, and begin stage S0 of EXECUTION-PLAN.md. Apply the resolutions in IMPLEMENTATION-ROADMAP.md §16. Work one stage at a time: implement, test, fix, update documentation, record gate evidence, then proceed. Do not ask for approval on routine implementation decisions; do ask before any real WhatsApp send, any destructive or system-level action, any deviation from a documented decision, or any weakening of a safety control. Batch owner questions. Never send a message to anyone other than the owner's self-chat during development and testing.
