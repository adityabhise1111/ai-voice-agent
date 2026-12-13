# Project Jarvis — Risks, Validation Tasks, and Open Questions

| Field | Value |
|---|---|
| Version | 1.0 |
| Date | 2026-12-13 |
| How to use | Phase 0 executes the **Validation Tasks (V-xx)** in §3. Outcomes are written to `docs/validation/V-xx.md` and update the **Decision Status** of the linked risks. No later phase may start on an assumption whose V-task has not passed or been explicitly waived by the owner. |

Evidence legend: **Verified** (read in docs/source), **Likely** (needs a prototype), **Unknown** (needs experiment).

---

## 1. Capability Evidence Summary

| Capability | Status | Source |
|---|---|---|
| agent-browser attaches to a running Chrome via CDP (`connect`, `--cdp`, `--auto-connect`) | Verified | https://agent-browser.dev/cdp-mode |
| Chrome 144+ shows a permission prompt on first auto-connect; auto-connect waits ≤20 s | Verified | same |
| Chrome ≥136 ignores `--remote-debugging-port` on default user-data-dir; non-default dir required | Verified | https://developer.chrome.com/blog/remote-debugging-port |
| Real-profile CDP is available via `chrome://inspect/#remote-debugging` toggle (HTTP `/json/*` discovery may be unavailable on that route) | Verified (Chrome DevTools docs) / Likely (HTTP discovery detail, third-party issue) | https://chromium.googlesource.com/devtools/devtools-frontend/+show/main/for_agents/docs/advanced-usage.md ; https://github.com/trycua/cua/issues/2916 |
| agent-browser persistent profile directory preserves cookies, localStorage, IndexedDB, service workers | Verified | https://agent-browser.dev/sessions |
| agent-browser `--profile <name>` copies a profile; supported: Chrome, Canary, Chromium, Brave; Windows needs Chrome closed | Verified | same |
| Copied Chrome profiles on Windows lose cookies (App-Bound Encryption) | Likely (secondary source) | https://github.com/browser-use/desktop/pull/419 |
| agent-browser attach/profile modes reject `--allowed-domains` | Verified | https://agent-browser.dev/security |
| Brave attach over CDP with agent-browser | Unknown | n/a |
| agent-desktop reads Windows apps via UIA; headless semantic actions; `type`/`right-click`/`focus` need `--headed` | Verified (docs), unverified in practice (docs say Windows behavior "was not run for these docs") | https://agent-browser.dev/desktop/platforms/windows |
| agent-desktop cannot see UIs without an accessibility tree (no pixel matching) | Verified | https://agent-browser.dev/desktop |
| openWakeWord "hey jarvis" exists; Windows uses ONNX; pre-trained models are CC BY-NC-SA 4.0 | Verified | https://github.com/dscripka/openWakeWord ; https://huggingface.co/davidscripka/openwakeword |
| faster-whisper CPU int8, no FFmpeg needed, CUDA 12/cuDNN 9 for GPU | Verified | https://pypi.org/project/faster-whisper |
| OpenRouter/NVIDIA OpenAI-compatible tool calling | Verified | https://openrouter.ai/docs/guides/features/tool-calling ; https://build.nvidia.com/nim/nemotron-3.5-bolt-e4b/apireference |
| WhatsApp Web exposes useful aria-label/data-testid attributes | Likely (third-party library claims) | https://pypi.org/project/whatsplay/ |
| WhatsApp Web exposes delivery/read state in the accessibility tree | Unknown | n/a |
| WhatsApp automation policy risk | Unknown (terms not reviewed) | n/a |

---

## 2. Risk Register

Likelihood/Impact: L/M/H. Each risk lists the investigation and fallback; validation tasks are in §3.

### R-01 Attaching to the owner's *daily* browser is impractical
- **Description:** Chrome 136+ blocks the debug flag on the default profile; the toggle route needs a UI step and (Chrome 144+) a permission prompt; behavior across restarts and with Brave is not documented for agent-browser.
- **Impact:** H (the owner's literal wish "use my already-logged-in browser"). **Likelihood:** H that the simple flag route fails; M that the toggle route is workable.
- **Investigation:** V-03 (Chrome and Brave toggle + `--auto-connect`; behavior after browser restart).
- **Validation:** Connect, list tabs, snapshot WhatsApp tab, close and restart browser, repeat 3×; record prompts.
- **Fallback:** Mode A dedicated Jarvis profile (default design). Owner logs in once.

### R-02 Logins in the Jarvis profile do not persist or get challenged
- **Description:** WhatsApp linked-device sessions can expire or be revoked; Google/Vercel/Render may demand re-auth on a "new device".
- **Impact:** M-H. **Likelihood:** M.
- **Investigation:** V-01 over ≥3 browser restarts and ≥48 hours.
- **Validation:** After restart, open each site; record whether logged in.
- **Fallback:** Jarvis detects `NOT_LOGGED_IN` and speaks instructions; optional `state save` backups (encrypted); owner re-links.

### R-03 Brave behaves differently from Chrome
- **Description:** Brave Shields, different flags/settings (older Brave had a `brave://settings/privacy` remote-debugging toggle per PR #4044, possibly outdated), different default paths, update cadence.
- **Impact:** M. **Likelihood:** M. **Investigation:** V-02 (launch Brave with `--user-data-dir` + `--remote-debugging-port`; `agent-browser connect`; WhatsApp works with Shields up/down). **Validation:** same checks as V-01. **Fallback:** Use Chrome for the Jarvis profile (separate from owner's Brave daily browser).

### R-04 CDP exposure
- **Description:** Any local process can drive the Jarvis browser while the port is open. **Impact:** M-H (WhatsApp session in that profile). **Likelihood:** L-M (needs local malware). **Investigation:** V-01 confirms loopback-only binding; document threat. **Validation:** `netstat -ano` shows `127.0.0.1` only; external host cannot connect. **Fallback:** Random port via `DevToolsActivePort`; idle browser shutdown; minimal accounts in the profile.

### R-05 Profile directory secrecy
- **Description:** The persistent profile contains live cookies. **Impact:** H if stolen. **Likelihood:** L. **Mitigation:** OS ACLs, BitLocker, excluded from backups/sync, minimal accounts. **Validation:** Checklist in Phase 6 hardening. **Fallback:** Delete profile and re-login.

### R-06 WhatsApp Web accessibility tree is poor, unstable, or localized
- **Description:** Chat list virtualization, unlabeled controls, language differences, A/B UI changes. **Impact:** H. **Likelihood:** M. **Investigation:** V-05 (capture snapshots for 10 UI states; list role/name anchors). **Validation:** Anchors present in ≥95% of captures across 3 days. **Fallback:** Targeted `eval`-free DOM queries via agent-browser `find`/CSS selectors with `data-testid`/aria-label **(must be allowed by policy)**; screenshot+vision for the chat header only; `web.whatsapp.com/send?phone=...` deep link when phone numbers are known *(Likely; verify)*.

### R-07 Text entry into WhatsApp's composer fails or does not register
- **Description:** The composer is a rich contenteditable; programmatic `fill` may not trigger the app's input handlers, leaving the Send button disabled or text not committed. **Impact:** H. **Likelihood:** M. **Investigation:** V-06 compares `fill`, `type`, `keyboard` insertion; Send via Enter vs click; multi-line and emoji; Unicode (Devanagari) text. **Validation:** After entry the composer text read-back equals input and Send works 20/20. **Fallback:** Clipboard paste via agent-browser clipboard + `Control+v` **(policy-gated)**; keyboard typing with small delay.

### R-08 agent-browser drift/performance on Windows
- **Description:** Fast-moving project; `--json` shapes may change; per-command latency; daemon/socket behavior on Windows. **Impact:** M. **Likelihood:** M. **Investigation:** V-12 measure latency of 100 commands, test `batch`, record `agent-browser --version`, run `agent-browser doctor`. **Validation:** p95 per-command < 500 ms (NFR-4) or justify batching. **Fallback:** Pin version; adapter contract tests; Playwright-over-CDP reserve adapter.

### R-09 Security controls unavailable in attach mode
- **Description:** `--allowed-domains` rejected with `--cdp`/`--profile`; action-policy behavior with attach unknown. **Impact:** M. **Likelihood:** Verified for allowlist. **Investigation:** V-13. **Fallback:** Jarvis-side allowlist (already designed, D-14).

### R-10 Wake-word quality and licensing
- **Description:** `hey_jarvis` may false-trigger or miss at distance; models are non-commercial. **Impact:** M (usability). **Likelihood:** M-H. **Investigation:** V-08. **Validation:** ≥95% detection at 1 m and ≤1 false accept/hour over 2 h of typical ambient audio at a tuned threshold, with VAD gating. **Fallback:** Push-to-talk default; train custom model; evaluate Porcupine (check license).

### R-11 LLM provider data retention
- **Description:** Contact names/messages go to a cloud provider; OpenRouter routes to varying upstreams. **Impact:** M. **Likelihood:** Certain (by design). **Investigation:** Owner reviews provider policy; choose providers with acceptable policy. **Fallback:** Self-hosted OpenAI-compatible endpoint via `base_url`.

### R-12 WhatsApp terms / account restriction risk
- **Description:** UI automation of WhatsApp Web is not an official API; enforcement behavior unknown; not reviewed in this research. **Impact:** H (loss of account access possible). **Likelihood:** Unknown, expected L at personal low volume with human approval. **Investigation:** Owner reads WhatsApp Terms; skill has rate limit (max N sends/hour configurable, default 10) and no bulk features. **Fallback:** Official WhatsApp Business Platform requires a business number and is outside this project's scope.

### R-13 STT mishears contact names / Indian-English / Hinglish
- **Description:** Rare names ("Bhise") are error-prone. **Impact:** M. **Likelihood:** H without mitigation. **Investigation:** V-09. **Validation:** Name exact-match ≥ 90% with `initial_prompt`; remaining cases caught by fuzzy match + disambiguation + read-back. **Fallback:** Larger model or GPU; contact alias file; spell-out fallback ("A-D-I-T-Y-A"); cloud STT optional.

### R-14 Global hotkey / kill switch reliability
- **Description:** Keyboard hooks can fail in elevated windows, some full-screen apps, or require admin; antivirus may flag hook libraries. **Impact:** H (safety). **Likelihood:** M. **Investigation:** V-15. **Validation:** Hotkey fires in 10 foreground app types (browser, terminal, elevated terminal, full-screen video). **Fallback:** Multiple stop paths (CLI stop-file, voice, tray-less console key); tests for `RegisterHotKey` via ctypes.

### R-15 TTS reliability and interruptibility
- **Description:** `pyttsx3` SAPI5 reports (second-hand) of only the first utterance playing; in-process stop may hang. **Impact:** M. **Likelihood:** M. **Investigation:** V-07. **Fallback:** out-of-process SAPI (PowerShell `System.Speech` or COM), Piper (GPL-3.0; fine for personal use).

### R-16 Agent Desktop maturity on Windows
- **Description:** Windows behavior in docs "was not run" by doc authors; some commands need `--headed`; elevated apps; UWP/Electron coverage. **Impact:** M for Phase 7 only. **Likelihood:** M. **Investigation:** V-10. **Fallback:** `pywinauto`/`uiautomation`; screenshot + vision.

### R-17 LLM tool-call variance
- **Description:** Different models/providers differ in calling reliability; open models may need parsers/one-system-message normalizers. **Impact:** M. **Likelihood:** M. **Investigation:** V-11 golden set. **Fallback:** `fallback_models`; `tool_choice="required"` for tool-only steps; stricter schemas; smaller toolset per step.

### R-18 Self-hearing / echo breaks half-duplex
- **Description:** Speakers feed back into the mic; Jarvis hears "shall I send it" or its read-back. **Impact:** H (could cause bad approvals). **Likelihood:** M with speakers. **Mitigation:** mute mic during speech, guard interval, matcher requires short utterance, approval prompt placed before listening, headphones advised. **Validation:** voice test in §7 of TESTING-STRATEGY. **Fallback:** Console approval (Enter/Esc) mode.

### R-19 Dependency supply chain and version drift
- **Description:** npm and PyPI packages evolve quickly (agent-browser releases frequently). **Impact:** M. **Likelihood:** M. **Mitigation:** Pin exact versions in `package-lock`/`requirements.lock`; wait ≥2 weeks before adopting new releases; record versions in `docs/validation/environment.md`; license check.

### R-20 Process lifecycle leaks
- **Description:** Orphaned daemons/browsers; idle timeout closes headless sessions (1 h default; headed/attached exempt **[V]**). **Impact:** L-M. **Mitigation:** `jarvis doctor` command; startup cleanup of stale ledger/stop-file; explicit shutdown that never kills the Jarvis browser unless asked.

### R-21 Windows elevation/UIPI
- **Description:** Elevated windows cannot be driven from non-elevated terminal; separate state roots needed **[V per docs]**. **Impact:** L-M (Phase 7). **Mitigation:** Do not automate elevated apps by default.

### R-22 Insufficient disambiguation detail
- **Description:** Two contacts with identical display names; search results show only name/last message. **Impact:** M. **Likelihood:** M. **Mitigation:** present last-message snippet/time/phone suffix if exposed; allow ordinal choice; owner-maintained `contacts.toml` aliases (optional); refuse if indistinguishable.

### R-23 Scope creep
- **Description:** Temptation to add LangGraph/MCP/GUI before the POC. **Impact:** M. **Mitigation:** Handoff document forbids; ADR required; "Definition of Done" gates.

---

## 3. Validation Tasks (Phase 0)

Every task produces a report `docs/validation/V-xx.md` containing: environment (OS build, Chrome/Brave version, agent-browser version), exact commands, observed output (scrubbed), pass/fail, decision, and follow-ups. Throwaway scripts live in `scripts/spikes/` and are not product code.

| ID | Task | Pass criteria | Decides |
|---|---|---|---|
| V-00 | Environment inventory: Windows build, Python, Node, Chrome/Brave versions, agent-browser/desktop versions, GPU, audio devices; dependency license check | Report complete; any GPL/NC items flagged | Pins; licenses |
| V-01 | **Mode A with Chrome:** launch Chrome with `--user-data-dir=<jarvis profile> --remote-debugging-port=9333`; `agent-browser connect 9333`; open WhatsApp Web, log in once; close all; relaunch; confirm still logged in; repeat ≥3 restarts and next day; `netstat` shows loopback only; `snapshot -i -c` works; `tab list` works | Logged in after each restart; loopback only | D-05 Mode A (Chrome) |
| V-02 | **Mode A with Brave:** same with `brave.exe`; test Shields on/off | Same as V-01 | D-05 browser choice |
| V-03 | **Mode B:** enable `chrome://inspect/#remote-debugging` (and Brave equivalent); `agent-browser --auto-connect snapshot`; record prompt behavior; restart browser and retry; tab access | Connect works ≥3 of 3; prompts understood; list default-profile tabs | Whether Mode B is offered |
| V-04 | **Mode C:** `agent-browser profiles`; `--profile Default open https://web.whatsapp.com` with Chrome closed; check if logged in; also Google | Expected **fail** (logged out). If it passes, record and consider as optional | Confirms Mode C rejection |
| V-05 | **WhatsApp a11y capture:** with the real logged-in session capture `snapshot -i -c --json` for: login QR, idle chat list, search typed (0/1/2+ results), chat open, composer text present, message list; list stable role/name anchors; try scoped snapshots (`-s`) | Anchors for search box, result rows (with name and snippet), chat header, composer, send control, message rows identified; documented selectors/scopes | Locator definitions; fixtures |
| V-06 | **Composer entry:** compare `fill`, `type`, keyboard insertion, paste; Enter vs Send click; multiline, emoji, Devanagari; verify composer text read-back and send button enable | One method reliable 20/20 incl. read-back | Skill text-entry strategy |
| V-07 | **TTS:** `pyttsx3` 10 sequential utterances, stop(), threading; compare out-of-process SAPI | All 10 audible; stop < 200 ms | D-08 TTS implementation |
| V-08 | **Wake word:** record owner's mic; openWakeWord `hey_jarvis` ONNX on Windows; tune threshold, VAD gating; CPU %; test with background audio | Targets in R-10 | Whether wake mode ships in POC or stays optional |
| V-09 | **STT:** 30 owner utterances; `base.en`/`small.en`/`medium.en` (and distil variants if GPU); with/without `initial_prompt`/hotwords; Hinglish samples; latency | Name exact-match ≥ 90% with prompting; 5 s utterance < 3 s CPU | Model choice; need for GPU |
| V-10 | **Agent Desktop:** install; `agent-desktop status`; skeleton snapshot + drill on Notepad, Calculator, Settings; `set-value`; headed `type`; behavior with an elevated app; Electron app with `launch --cdp` (optional) | Core loop works on Windows 10/11; limitations recorded | Phase 7 feasibility |
| V-11 | **LLM eval:** 20 golden prompts × candidate models on OpenRouter and NVIDIA (filter `supported_parameters=tools` on OpenRouter) | Valid-call rate ≥ 95%; faithfulness reviewed | `model`, `fallback_models` |
| V-12 | **agent-browser performance/contract:** latency of 100 commands, `batch`, `--json` schema capture, error samples (stale ref, covered element, timeout) | p95 < 500 ms or batching plan; error→ErrorCode table complete | Adapter design; version pin |
| V-13 | **Policy/security flags with CDP:** test `--action-policy`, `--confirm-actions`, `--content-boundaries` with `connect`/`--cdp`; confirm `--allowed-domains` rejection | Behavior documented | Whether to layer agent-browser policy |
| V-14 | **WhatsApp status exposure:** after sending to self-chat, inspect a11y tree for pending/sent/delivered/read indicators | If reliably exposed: enable `OBSERVED_*`; else claim level = `present` | Spoken claims |
| V-15 | **Hotkeys:** test `keyboard`/`pynput`/`RegisterHotKey` for PTT and kill; elevated windows; full-screen | Fires reliably in the app matrix | Hotkey library; kill-switch design |

Phase 0 exit gate: V-00, V-01 (or V-02), V-05, V-06, V-07, V-09, V-11, V-12, V-15 **must pass**. V-03, V-04, V-08, V-10, V-13, V-14 may be recorded with outcomes that adjust scope (e.g. wake word deferred, Mode B dropped, claim level limited).

---

## 4. Open Questions for the Owner

| ID | Question | Why it matters | Default if unanswered |
|---|---|---|---|
| OQ-1 | Is your daily browser Chrome or Brave, and which should host the Jarvis profile? | Mode A binary choice; V-01 vs V-02 | Chrome for Jarvis profile |
| OQ-2 | Do you accept logging into WhatsApp (and optionally Google/Vercel/Render) once inside a dedicated Jarvis browser profile? | Core design assumption AS-2 | Yes |
| OQ-3 | Which hotkeys for push-to-talk and stop? | Avoid conflicts | `Ctrl+Alt+Space`, `Ctrl+Alt+Q` |
| OQ-4 | Is a GPU available (NVIDIA)? Microphone type (laptop/headset)? Speakers or headphones? | STT model, echo risk | CPU `small.en`, headphones recommended |
| OQ-5 | Are you comfortable with contact names and message text being sent to a cloud LLM provider? Which provider first? | R-11 | OpenRouter |
| OQ-6 | Should group chats ever be allowed? | Safety default | No |
| OQ-7 | Maximum messages per hour you want enforced? | R-12 | 10/hour |
| OQ-8 | Do you want an optional contact alias file (spoken name → exact WhatsApp title)? | Improves A1/A4 reliability | Optional, off |
| OQ-9 | Language(s) for messages: English only, or Hindi/Marathi/Hinglish? | STT model, composition rules | English; Hinglish tested in V-09 |
| OQ-10 | Do you want Antigravity to run parallel workstreams (voice vs browser) after the contract freeze? | Execution plan option | Yes if tool supports isolated workspaces; otherwise sequential |
| OQ-11 | Have you reviewed WhatsApp's terms regarding automation? | R-12 | Owner action |

---

## 5. Decision Status Tracker (updated during Phase 0 by the coding agent)

| Decision | Depends on | Status |
|---|---|---|
| D-05 Mode A as default | V-01/V-02 | Mode A CDP/loopback verified (QR login pending owner) |
| Browser binary (Chrome/Brave) | V-01, V-02 | Chrome 159 selected |
| Mode B offered | V-03 | Deferred (Mode A default) |
| Wake mode in POC | V-08 | Pending owner audio (PTT first) |
| TTS implementation (in-process vs subprocess) | V-07 | Out-of-process PowerShell SAPI (10.1 ms stop) |
| STT model | V-09 | `small.en` default (pending owner audio) |
| LLM model(s) | V-11 | `openai/gpt-4o-mini` (OpenRouter, 95% valid) |
| Text entry method | V-06 | Pending owner WhatsApp login |
| Spoken claim level | V-14 | Pending owner WhatsApp login (default: `present`) |
| Hotkey library | V-15 | Win32 `RegisterHotKey` (ctypes) |
| agent-browser version pin | V-12 | `0.45.0` (native exe, p95 < 75 ms) |
