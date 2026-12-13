from __future__ import annotations

import os
import threading
from typing import Literal

from jarvis.contracts import Earcon

_TONES: dict[str, tuple[int, int]] = {
    "wake": (880, 90),
    "listening": (660, 80),
    "done": (1046, 110),
    "error": (330, 180),
    "stopped": (440, 140),
}


class WinsoundEarcon(Earcon):
    """Non-blocking Windows Beep earcons."""

    def play(self, kind: Literal["wake", "listening", "done", "error", "stopped"]) -> None:
        if os.name != "nt":
            return
        freq, dur = _TONES[kind]

        def _beep() -> None:
            import winsound

            winsound.Beep(freq, dur)

        threading.Thread(target=_beep, daemon=True).start()
