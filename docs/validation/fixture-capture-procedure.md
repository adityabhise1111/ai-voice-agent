# WhatsApp Fixture Capture Procedure

1. Ensure the Jarvis Chrome profile is logged into WhatsApp Web (`python scripts/spikes/v01_mode_a.py`).
2. Save raw snapshots (`snapshot -i -c --json`) for each UI state into `tests/fixtures/private/whatsapp-raw/` (git-ignored).
3. List real contact names to scrub in `tests/fixtures/private/denylist.txt` (git-ignored).
4. Run `python scripts/capture_whatsapp_fixtures.py` to generate scrubbed fixtures under `tests/fixtures/snapshots/whatsapp/<date>/`.
5. Review scrubbed fixtures before committing to ensure zero PII remains.
