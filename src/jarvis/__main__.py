from __future__ import annotations

import argparse
import platform
import sys
from pathlib import Path

from jarvis import __version__
from jarvis.config import load_config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jarvis",
        description="Jarvis — personal, local-first Windows AI voice agent",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/config.toml"),
        help="Path to config.toml (default: config/config.toml)",
    )
    parser.add_argument(
        "--console-only",
        action="store_true",
        help="Allow running without global hotkey registration (dev/console mode).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run", help="Start Jarvis in configured voice mode")
    sub.add_parser("text", help="Start Jarvis in interactive console text mode")
    sub.add_parser("stop", help="Signal a running Jarvis instance to stop")
    sub.add_parser("doctor", help="Check environment, versions, and configuration")
    return parser


def _cmd_doctor(config_path: Path) -> int:
    cfg_target = config_path if config_path.exists() else Path("config/config.example.toml")
    try:
        cfg = load_config(cfg_target)
        cfg_status = f"OK ({cfg_target})"
    except Exception as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 1

    print(f"jarvis version : {__version__}")
    print(f"python         : {sys.version.split()[0]}")
    print(f"platform       : {platform.platform()}")
    print(f"config         : {cfg_status}")
    print(f"llm model      : {cfg.llm.model} ({cfg.llm.base_url})")
    print(f"voice mode     : {cfg.voice.input_mode} (stt={cfg.voice.stt_model})")
    print(f"browser cdp    : {cfg.browser.cdp_host}:{cfg.browser.cdp_port}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "doctor":
        return _cmd_doctor(args.config)

    print(f"'{args.command}' is not implemented in this stage.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
