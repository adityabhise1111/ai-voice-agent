from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path


def run_cmd(cmd: list[str]) -> str:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False)
        out = (res.stdout or res.stderr).strip()
        return out if out else f"(exit {res.returncode})"
    except Exception as exc:
        return f"(error: {exc})"


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    info: dict[str, object] = {
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
        },
        "python": {
            "executable": sys.executable,
            "version": sys.version.split()[0],
        },
        "node": run_cmd(["node", "--version"]),
        "npm": run_cmd(["npm", "--version"]),
        "git": run_cmd(["git", "--version"]),
    }

    browsers = {}
    candidates = {
        "chrome": [
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
            / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        ],
        "brave": [
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "BraveSoftware/Brave-Browser/Application/brave.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
            / "BraveSoftware/Brave-Browser/Application/brave.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "BraveSoftware/Brave-Browser/Application/brave.exe",
        ],
    }
    for name, paths in candidates.items():
        found = None
        for p in paths:
            if p.exists():
                ver = run_cmd(
                    [
                        "powershell",
                        "-NoProfile",
                        "-Command",
                        f"(Get-Item '{p}').VersionInfo.ProductVersion",
                    ]
                )
                found = {"path": str(p), "version": ver}
                break
        browsers[name] = found
    info["browsers"] = browsers

    if shutil.which("nvidia-smi"):
        info["gpu"] = run_cmd(
            [
                "nvidia-smi",
                "--query-gpu=name,driver_version,memory.total",
                "--format=csv,noheader",
            ]
        )
    else:
        info["gpu"] = None

    try:
        import sounddevice as sd  # type: ignore

        devices = sd.query_devices()
        info["audio_devices"] = [
            {
                "index": i,
                "name": d["name"],
                "max_input_channels": d["max_input_channels"],
                "max_output_channels": d["max_output_channels"],
                "default_samplerate": d["default_samplerate"],
            }
            for i, d in enumerate(devices)
        ]
        info["default_audio_devices"] = list(sd.default.device)
    except Exception as exc:
        info["audio_devices_error"] = str(exc)

    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
