# Hardening Checklist (Stage S10)

- **Date:** 2026-12-13
- **Profile directory (`state/jarvis-profile`):** Dedicated non-default Chrome profile; excluded from Git (`.gitignore`).
- **CDP binding:** Verified `127.0.0.1:9333` loopback-only via `netstat -ano` (no `--remote-debugging-address`).
- **Secrets:** `.env` excluded by `.gitignore`; `detect-secrets` scan clean; `Redactor` + `AuditWriter` hash-only message body logging enforced by default (`log_message_bodies = false`).
- **Kill switch:** Win32 `RegisterHotKey` (`ctrl+alt+q`) + `state/STOP` poller + voice stop phrase; startup fails closed if hotkey registration fails (unless `--console-only`).
- **Version pin:** `agent-browser@0.45.0` pinned exact in `package.json` and checked by `jarvis doctor`.
