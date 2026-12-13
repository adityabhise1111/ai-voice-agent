# Progress

## Current state
Stage: S0 (Validation) — in progress
Last updated: 2026-12-13   Contract version: 1.0.0 (pre-freeze)   Tag(s): none

## Stage checklist
| Stage | Status | Gate evidence (commands + result) | Date | Notes |
|---|---|---|---|---|
| S0 | in progress | Bootstrap complete (`.gitignore`, trackers) | 2026-12-13 | Started |

## Validation status (mirror of RISKS §5)
| Decision | V-task | Result | Report |
|---|---|---|---|
| D-05 Mode A as default | V-01/V-02 | Pending | — |
| Browser binary (Chrome/Brave) | V-01, V-02 | Pending | — |
| Mode B offered | V-03 | Pending | — |
| Wake mode in POC | V-08 | Pending | — |
| TTS implementation | V-07 | Pending | — |
| STT model | V-09 | Pending | — |
| LLM model(s) | V-11 | Pending | — |
| Text entry method | V-06 | Pending | — |
| Spoken claim level | V-14 | Pending (default: `present`) | — |
| Hotkey library | V-15 | Pending | — |
| agent-browser version pin | V-12 | Pending | — |

## Decisions log
- 2026-12-13 `.env` uses `OPEN_ROUTER_API_KEY` and `NVIDIA_LLM` instead of `OPENROUTER_API_KEY` and `NVIDIA_API_KEY`. Resolution: keep `.env` untouched and point `config.toml` `api_key_env` to the existing variable names.

## Open issues / outstanding work
| ID | Description | Severity | Stage that owns it | Status |
|---|---|---|---|---|
| — | — | — | — | — |

## Owner touchpoints
| Item | Requested | Answered | Default applied |
|---|---|---|---|
| OQ-1..OQ-11 | Pending | — | Defaults per RISKS §4 until answered |

## Live test log (self-chat only)
| Date | Stage | Test | Result | Evidence file |
|---|---|---|---|---|
| — | — | — | — | — |
