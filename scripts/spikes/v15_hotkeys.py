from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import threading
import time


def test_keyboard_lib() -> dict[str, object]:
    try:
        import keyboard

        h1 = keyboard.add_hotkey("ctrl+alt+space", lambda: None)
        h2 = keyboard.add_hotkey("ctrl+alt+q", lambda: None)
        keyboard.remove_hotkey(h1)
        keyboard.remove_hotkey(h2)
        return {"ok": True}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def test_pynput_lib() -> dict[str, object]:
    try:
        from pynput import keyboard

        gh = keyboard.GlobalHotKeys(
            {
                "<ctrl>+<alt>+<space>": lambda: None,
                "<ctrl>+<alt>+q": lambda: None,
            }
        )
        gh.start()
        time.sleep(0.1)
        gh.stop()
        return {"ok": True}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def test_win32_register_hotkey() -> dict[str, object]:
    user32 = ctypes.windll.user32
    MOD_ALT = 0x0001
    MOD_CONTROL = 0x0002
    MOD_NOREPEAT = 0x4000
    VK_SPACE = 0x20
    VK_Q = 0x51

    results: dict[str, object] = {}

    def worker() -> None:
        ok1 = bool(user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_SPACE))
        err1 = ctypes.get_last_error() if not ok1 else 0
        ok2 = bool(user32.RegisterHotKey(None, 2, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_Q))
        err2 = ctypes.get_last_error() if not ok2 else 0
        if ok1:
            user32.UnregisterHotKey(None, 1)
        if ok2:
            user32.UnregisterHotKey(None, 2)
        results["ptt_ctrl_alt_space"] = {"registered": ok1, "last_error": err1}
        results["kill_ctrl_alt_q"] = {"registered": ok2, "last_error": err2}

    th = threading.Thread(target=worker, daemon=True)
    th.start()
    th.join(timeout=2.0)
    return results


def main() -> None:
    print("keyboard:", test_keyboard_lib())
    print("pynput:", test_pynput_lib())
    print("win32_register_hotkey:", test_win32_register_hotkey())


if __name__ == "__main__":
    main()
