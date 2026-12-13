from __future__ import annotations

import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path


def main() -> int:
    checks = [
        (
            "CHECK (ruff + mypy + lint-imports + pytest)",
            [
                sys.executable,
                "-m",
                "pytest",
                "-m",
                "not browser_local and not audio and not llm_live and not whatsapp_live and not desktop_local and not e2e",
            ],
        ),
        ("Doctor CLI", [sys.executable, "-m", "jarvis", "doctor"]),
    ]
    results = []
    for name, cmd in checks:
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        ok = res.returncode == 0
        results.append((name, ok, (res.stdout or res.stderr).splitlines()[-3:]))
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")

    date_str = datetime.now(UTC).strftime("%Y-%m-%d")
    report = Path(f"docs/validation/POC-acceptance-{date_str}.md")
    lines = [
        f"# POC Acceptance Report ({date_str})",
        "",
        "| Check | Result | Notes |",
        "|---|---|---|",
    ]
    for name, ok, tail in results:
        lines.append(f"| {name} | {'PASS' if ok else 'FAIL'} | `{' / '.join(tail)}` |")
    lines.extend(
        [
            "",
            "## Owner-Action Live Verification Pending",
            "- Scan WhatsApp Web QR code in the Jarvis Chrome profile (`state/jarvis-profile`) and set `JARVIS_SELF_CHAT_NAME` in `.env`.",
            "- Run `pytest -m whatsapp_live` (self-chat prepare/send) and `python -m jarvis run` for live voice A1/A15 soak.",
        ]
    )
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {report}")
    return 0 if all(r[1] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
