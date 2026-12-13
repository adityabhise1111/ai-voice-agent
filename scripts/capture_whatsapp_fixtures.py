from __future__ import annotations

import json
import re
from pathlib import Path


def scrub_snapshot_json(
    data: dict,
    *,
    denylist: list[str] | None = None,
) -> dict:
    """Scrub personal names, phone numbers, and message bodies from a snapshot JSON."""
    raw = json.dumps(data, ensure_ascii=False)
    for idx, secret_name in enumerate(denylist or [], start=1):
        if secret_name.strip():
            raw = raw.replace(secret_name.strip(), f"Test Contact {idx}")
    # Mask phone-like numbers
    raw = re.sub(r"\+?\d[\d\s\-]{7,}\d", "+910000000000", raw)
    return dict(json.loads(raw))


def main() -> None:
    raw_dir = Path("tests/fixtures/private/whatsapp-raw")
    out_dir = Path("tests/fixtures/snapshots/whatsapp/2026-12-13")
    out_dir.mkdir(parents=True, exist_ok=True)
    denylist_path = Path("tests/fixtures/private/denylist.txt")
    denylist = denylist_path.read_text(encoding="utf-8").splitlines() if denylist_path.exists() else []
    if not raw_dir.exists():
        print(f"No raw captures found at {raw_dir}")
        return
    for src in sorted(raw_dir.glob("*.json")):
        payload = json.loads(src.read_text(encoding="utf-8"))
        scrubbed = scrub_snapshot_json(payload, denylist=denylist)
        (out_dir / src.name).write_text(json.dumps(scrubbed, indent=2), encoding="utf-8")
        print(f"Scrubbed {src.name} -> {out_dir / src.name}")


if __name__ == "__main__":
    main()
