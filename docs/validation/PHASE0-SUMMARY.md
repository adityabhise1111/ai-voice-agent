# Phase 0 Summary

- **Date:** 2026-12-13
- **Status:** Autonomous validations complete; `OWNER-ACTION` items (WhatsApp QR scan for V-05/V-06/V-14, owner voice recordings for V-08/V-09) batched for owner.

## Gate Table
| Task | Status | Outcome / Decision | Report |
|---|---|---|---|
| V-00 | PASS | Windows 11, Python 3.12.1 (`.venv`), Node v22.18.0, Chrome 159, RTX 2050 | `docs/validation/V-00.md` |
| V-01 | PARTIAL PASS | Chrome Mode A + CDP 9333 loopback-only verified; QR login pending owner | `docs/validation/V-01.md` |
| V-12 | PASS | `agent-browser@0.45.0` pinned; native exe p95 < 75 ms | `docs/validation/V-12.md` |
| V-07 | PASS (fallback) | Out-of-process PowerShell SAPI (`10.1 ms` stop) beats `pyttsx3` (`2086 ms`) | `docs/validation/V-07.md` |
| V-15 | PASS | Win32 `RegisterHotKey` (`ctypes`) registers `ctrl+alt+space` and `ctrl+alt+q` | `docs/validation/V-15.md` |
| V-11 | PASS | OpenRouter `openai/gpt-4o-mini` 19/20 (95%), p50=0.91s, p95=1.55s | `docs/validation/V-11.md` |
| V-05/V-06/V-14 | PENDING OWNER | Needs WhatsApp QR login in Jarvis Chrome profile | — |
| V-08/V-09 | PENDING OWNER | Needs owner mic recordings; `faster-whisper` + `openwakeword` installed | — |

## Config Values Carried Into S1
- `llm.base_url = "https://openrouter.ai/api/v1"`
- `llm.api_key_env = "OPEN_ROUTER_API_KEY"`
- `llm.model = "openai/gpt-4o-mini"`
- `voice.ptt_hotkey = "ctrl+alt+space"`
- `voice.kill_hotkey = "ctrl+alt+q"`
- `voice.stt_model = "small.en"`
- `voice.tts_provider = "sapi"` (out-of-process PowerShell SAPI)
- `browser.cdp_port = 9333`
- `agent-browser` pinned `0.45.0`
