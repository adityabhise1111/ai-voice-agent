from __future__ import annotations

import subprocess
import threading
import time


def test_pyttsx3() -> dict[str, object]:
    import pyttsx3

    spoken = 0
    errors: list[str] = []
    t_start = time.perf_counter()

    def worker() -> None:
        nonlocal spoken
        try:
            engine = pyttsx3.init()
            for i in range(10):
                engine.say(f"Utterance {i + 1}")
                engine.runAndWait()
                spoken += 1
        except Exception as exc:
            errors.append(str(exc))

    th = threading.Thread(target=worker, daemon=True)
    th.start()
    th.join(timeout=30.0)
    dt = time.perf_counter() - t_start

    # Test stop() timing
    stop_ms = None
    try:
        engine2 = pyttsx3.init()
        done_evt = threading.Event()

        def long_speak() -> None:
            engine2.say("This is a very long sentence that should be interrupted immediately by stop.")
            engine2.runAndWait()
            done_evt.set()

        th2 = threading.Thread(target=long_speak, daemon=True)
        th2.start()
        time.sleep(0.35)
        t0 = time.perf_counter()
        engine2.stop()
        done_evt.wait(timeout=2.0)
        stop_ms = (time.perf_counter() - t0) * 1000.0
    except Exception as exc:
        errors.append(f"stop_test: {exc}")

    return {
        "spoken_count": spoken,
        "total_s": round(dt, 2),
        "stop_ms": round(stop_ms, 1) if stop_ms is not None else None,
        "errors": errors,
    }


def test_powershell_sapi() -> dict[str, object]:
    # Out-of-process SAPI via PowerShell System.Speech
    t0 = time.perf_counter()
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.Speak('Test out of process SAPI speech');"
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    speak_s = time.perf_counter() - t0

    # Interrupt timing via process kill
    proc = subprocess.Popen(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Speak('This is a long sentence that will be terminated by killing the subprocess immediately.');",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(0.4)
    tk0 = time.perf_counter()
    proc.terminate()
    proc.wait(timeout=2.0)
    kill_ms = (time.perf_counter() - tk0) * 1000.0

    return {
        "rc": res.returncode,
        "speak_s": round(speak_s, 2),
        "kill_ms": round(kill_ms, 1),
        "stderr": res.stderr.strip(),
    }


def main() -> None:
    print("Testing pyttsx3...")
    r1 = test_pyttsx3()
    print("pyttsx3:", r1)
    print("Testing PowerShell SAPI...")
    r2 = test_powershell_sapi()
    print("ps_sapi:", r2)


if __name__ == "__main__":
    main()
