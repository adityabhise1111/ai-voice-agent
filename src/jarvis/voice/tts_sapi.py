from __future__ import annotations

import asyncio
import contextlib
import subprocess
import threading

from jarvis.contracts import CancellationToken, ErrorCode, JarvisError, TextToSpeech


class SapiTTS(TextToSpeech):
    """Out-of-process Windows SAPI TTS via PowerShell System.Speech (V-07)."""

    def __init__(self, *, voice: str = "", rate: int = 0) -> None:
        self._voice = voice
        self._rate = rate
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[bytes] | None = None

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            with contextlib.suppress(OSError):
                proc.terminate()

    async def speak(self, text: str, *, token: CancellationToken) -> None:
        token.raise_if_cancelled()
        safe_text = text.replace("'", "''")
        voice_cmd = f"$s.SelectVoice('{self._voice.replace(chr(39), chr(39) * 2)}'); " if self._voice else ""
        ps_cmd = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Rate = {self._rate}; "
            f"{voice_cmd}"
            f"$s.Speak('{safe_text}');"
        )
        token.on_cancel(self.stop)

        def _run() -> int:
            proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            with self._lock:
                self._proc = proc
            try:
                return proc.wait()
            finally:
                with self._lock:
                    if self._proc is proc:
                        self._proc = None

        rc = await asyncio.to_thread(_run)
        if token.cancelled or rc != 0:
            if token.cancelled:
                raise JarvisError(ErrorCode.CANCELLED, "TTS cancelled")
            raise JarvisError(ErrorCode.INTERNAL, f"SAPI TTS exited with code {rc}")
