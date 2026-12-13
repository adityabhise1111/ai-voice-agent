from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path


def find_chrome() -> str:
    for p in [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ]:
        if p.exists():
            return str(p)
    raise FileNotFoundError("Chrome not found")


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    profile_dir = repo_root / "state" / "jarvis-profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    port = 9333
    chrome = find_chrome()

    args = [
        chrome,
        f"--user-data-dir={profile_dir}",
        f"--remote-debugging-port={port}",
        "--no-first-run",
        "--no-default-browser-check",
        "https://web.whatsapp.com/",
    ]
    print("Launching:", " ".join(args))
    DETACHED_PROCESS = 0x00000008
    CREATE_NEW_PROCESS_GROUP = 0x00000200
    subprocess.Popen(
        args,
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    time.sleep(3.0)

    for cmd in [
        ["cmd", "/c", "npx", "agent-browser", "--session", "jarvis", "connect", str(port), "--json"],
        ["cmd", "/c", "npx", "agent-browser", "--session", "jarvis", "tab", "list", "--json"],
        ["cmd", "/c", "npx", "agent-browser", "--session", "jarvis", "snapshot", "-i", "-c", "--json"],
    ]:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
        print(f"CMD {' '.join(cmd[3:])} -> rc={res.returncode}")
        print((res.stdout or res.stderr)[:500])

    ns = subprocess.run(["netstat", "-ano"], capture_output=True, text=True, timeout=10, check=False)
    for line in ns.stdout.splitlines():
        if f":{port}" in line:
            print("NETSTAT:", line.strip())


if __name__ == "__main__":
    main()
