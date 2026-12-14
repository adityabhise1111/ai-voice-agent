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
    sub.add_parser("ui", help="Start Jarvis in desktop UI mode (voice + text)")
    web_p = sub.add_parser("web", help="Start Jarvis web UI on localhost port (voice + text)")
    web_p.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    web_p.add_argument("--port", type=int, default=8000, help="Port number (default: 8000)")
    sub.add_parser("stop", help="Signal a running Jarvis instance to stop")
    sub.add_parser("doctor", help="Check environment, versions, and configuration")
    return parser


def _cmd_doctor(config_path: Path) -> int:
    import asyncio

    from jarvis.adapters.browser import ChromeBrowserLauncher, find_browser_binary
    from jarvis.app import check_agent_browser_pin

    cfg_target = config_path if config_path.exists() else Path("config/config.example.toml")
    try:
        cfg = load_config(cfg_target)
        cfg_status = f"OK ({cfg_target})"
    except Exception as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 1

    pin_ok, pin_ver = check_agent_browser_pin()
    try:
        browser_bin = find_browser_binary(cfg.browser.browser_binary)
    except Exception as exc:
        browser_bin = f"NOT FOUND ({exc})"

    launcher = ChromeBrowserLauncher(host=cfg.browser.cdp_host, session=cfg.browser.session_name)
    cdp_alive = asyncio.run(launcher.is_alive(cfg.browser.cdp_port))

    print(f"jarvis version : {__version__}")
    print(f"python         : {sys.version.split()[0]}")
    print(f"platform       : {platform.platform()}")
    print(f"config         : {cfg_status}")
    print(f"llm model      : {cfg.llm.model} ({cfg.llm.base_url})")
    print(f"voice mode     : {cfg.voice.input_mode} (stt={cfg.voice.stt_model})")
    print(f"browser bin    : {browser_bin}")
    print(f"browser cdp    : {cfg.browser.cdp_host}:{cfg.browser.cdp_port} (alive={cdp_alive})")
    print(f"agent-browser  : {pin_ver} (pin_ok={pin_ok})")
    return 0


def _cmd_stop() -> int:
    import time

    stop_file = Path("state/STOP")
    stop_file.parent.mkdir(parents=True, exist_ok=True)
    stop_file.write_text("stop\n", encoding="utf-8")
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if not stop_file.exists():
            print("Jarvis acknowledged stop.")
            return 0
        time.sleep(0.05)
    print("Stop signal written (state/STOP); no active Jarvis poller acknowledged within 2s.")
    return 0


def main(argv: list[str] | None = None) -> int:
    import asyncio

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "doctor":
        return _cmd_doctor(args.config)
    if args.command == "stop":
        return _cmd_stop()
    if args.command == "ui":
        from jarvis.ui import run_ui_mode

        return run_ui_mode(args.config, console_only=True)
    if args.command == "web":
        from jarvis.web import run_web_mode

        return run_web_mode(args.config, host=args.host, port=args.port)
    if args.command == "text":
        from jarvis.app import run_text_mode

        try:
            return asyncio.run(run_text_mode(args.config, console_only=True))
        except KeyboardInterrupt:
            print("\nStopped.")
            return 0
    if args.command == "run":
        from jarvis.app import run_voice_mode

        try:
            return asyncio.run(run_voice_mode(args.config, console_only=args.console_only))
        except KeyboardInterrupt:
            print("\nStopped.")
            return 0

    print(f"'{args.command}' is not implemented in this stage.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
