from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import pytest

from jarvis.contracts import SttHints, Utterance
from jarvis.voice import FasterWhisperSTT


@pytest.mark.audio
@pytest.mark.timeout(180)
async def test_faster_whisper_synthetic_sapi_wav(tmp_path: Path) -> None:
    wav_path = tmp_path / "synth.wav"
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$t1 = [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen; "
        "$t2 = [System.Speech.AudioFormat.AudioChannel]::Mono; "
        "$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, $t1, $t2); "
        f"$s.SetOutputToWaveFile('{wav_path}', $fmt); "
        "$s.Speak('Message Aditya Bhise that I will meet him at 2 PM.'); "
        "$s.SetOutputToNull();"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, check=True)
    assert res.returncode == 0

    with wave.open(str(wav_path), "rb") as wf:
        pcm = wf.readframes(wf.getnframes())
        dur = wf.getnframes() / wf.getframerate()

    stt = FasterWhisperSTT(model_size="small.en", device="cpu", compute_type="int8")
    tr = await stt.transcribe(
        Utterance(pcm=pcm, duration_s=dur, ended_by="silence"),
        hints=SttHints(names=["Aditya Bhise"], language="en"),
    )
    assert "aditya" in tr.text.lower()
    assert tr.latency_s < 5.0
