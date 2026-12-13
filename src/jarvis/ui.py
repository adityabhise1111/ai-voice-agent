from __future__ import annotations

import asyncio
import queue
import threading
import tkinter as tk
from datetime import UTC, datetime
from pathlib import Path
from tkinter import scrolledtext, ttk
from typing import Any, Literal

from jarvis.app import JarvisApp, load_config
from jarvis.contracts import (
    CancellationToken,
    ErrorCode,
    JarvisError,
    OwnerChannel,
    OwnerReply,
    UserRequest,
    new_id,
)
from jarvis.safety import RuntimeCancellationToken
from jarvis.voice import (
    EnergyRecorder,
    FasterWhisperSTT,
    SapiTTS,
    SoundDeviceAudioInput,
    WinsoundEarcon,
)


class _UiOwnerChannel(OwnerChannel):
    """OwnerChannel bridging JarvisApp approvals/replies to the Tkinter UI and SapiTTS."""

    def __init__(self, ui: JarvisDesktopUI) -> None:
        self._ui = ui

    async def say(self, text: str, *, token: CancellationToken) -> None:
        token.raise_if_cancelled()
        self._ui.post_message("Jarvis", text)
        await self._ui.speak(text, token=token)

    async def listen_short(self, *, max_seconds: float, token: CancellationToken) -> OwnerReply:
        token.raise_if_cancelled()
        return await self._ui.await_owner_reply(max_seconds=max_seconds, token=token)

    async def read_line(self, prompt: str, timeout_s: float) -> str | None:
        self._ui.post_message("Jarvis", prompt)
        try:
            reply = await self._ui.await_owner_reply(
                max_seconds=timeout_s,
                token=RuntimeCancellationToken(),
            )
            return reply.text
        except JarvisError:
            return None


class JarvisDesktopUI:
    """Fast native Windows desktop UI for Jarvis with voice input, text input, and TTS output."""

    def __init__(self, config_path: Path, *, console_only: bool = True) -> None:
        self._config_path = config_path
        self._console_only = console_only
        self._ui_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._reply_future: asyncio.Future[OwnerReply] | None = None
        self._active_token: CancellationToken | None = None
        self._tts_enabled = True
        self._last_was_voice = False
        self._busy = False

        # Background asyncio loop + voice components
        self._loop = asyncio.new_event_loop()
        self._app: JarvisApp | None = None
        self._audio: SoundDeviceAudioInput | None = None
        self._recorder: EnergyRecorder | None = None
        self._stt: FasterWhisperSTT | None = None
        self._tts: SapiTTS | None = None
        self._earcon: WinsoundEarcon | None = None
        self._voice_ready = threading.Event()
        self._voice_error: str | None = None

        self._build_window()

    def _build_window(self) -> None:
        self.root = tk.Tk()
        self.root.title("Jarvis — AI Voice Assistant")
        self.root.geometry("760x580")
        self.root.minsize(600, 440)
        self.root.configure(bg="#111827")

        style = ttk.Style(self.root)
        style.theme_use("clam")

        # Header
        header = tk.Frame(self.root, bg="#1F2937", padx=14, pady=10)
        header.pack(fill=tk.X)

        title = tk.Label(
            header,
            text="JARVIS",
            font=("Segoe UI", 14, "bold"),
            fg="#F9FAFB",
            bg="#1F2937",
        )
        title.pack(side=tk.LEFT)

        self._status_var = tk.StringVar(value="Starting...")
        self._status_lbl = tk.Label(
            header,
            textvariable=self._status_var,
            font=("Segoe UI", 9, "bold"),
            fg="#93C5FD",
            bg="#1E3A8A",
            padx=10,
            pady=3,
        )
        self._status_lbl.pack(side=tk.LEFT, padx=(12, 0))

        self._stop_btn = tk.Button(
            header,
            text="Stop",
            command=self._on_stop,
            bg="#991B1B",
            fg="#FEF2F2",
            activebackground="#B91C1C",
            relief=tk.FLAT,
            padx=12,
            pady=4,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        )
        self._stop_btn.pack(side=tk.RIGHT)

        self._tts_var = tk.BooleanVar(value=True)
        self._tts_chk = tk.Checkbutton(
            header,
            text="Voice Output",
            variable=self._tts_var,
            command=self._on_toggle_tts,
            fg="#E5E7EB",
            bg="#1F2937",
            selectcolor="#111827",
            activebackground="#1F2937",
            activeforeground="#FFFFFF",
            font=("Segoe UI", 9),
        )
        self._tts_chk.pack(side=tk.RIGHT, padx=(0, 12))

        # Transcript area
        chat_frame = tk.Frame(self.root, bg="#111827", padx=12, pady=10)
        chat_frame.pack(fill=tk.BOTH, expand=True)

        self._chat = scrolledtext.ScrolledText(
            chat_frame,
            wrap=tk.WORD,
            state=tk.DISABLED,
            bg="#0F172A",
            fg="#E2E8F0",
            insertbackground="#E2E8F0",
            font=("Segoe UI", 10),
            relief=tk.FLAT,
            padx=12,
            pady=10,
        )
        self._chat.pack(fill=tk.BOTH, expand=True)
        self._chat.tag_configure("you_lbl", foreground="#38BDF8", font=("Segoe UI", 10, "bold"))
        self._chat.tag_configure("jarvis_lbl", foreground="#34D399", font=("Segoe UI", 10, "bold"))
        self._chat.tag_configure("sys_lbl", foreground="#FBBF24", font=("Segoe UI", 9, "italic"))
        self._chat.tag_configure("body", foreground="#F1F5F9", font=("Segoe UI", 10))

        # Approval quick-action bar (hidden until needed)
        self._approval_bar = tk.Frame(self.root, bg="#1E293B", padx=12, pady=8)
        tk.Label(
            self._approval_bar,
            text="Approval required:",
            fg="#FDE68A",
            bg="#1E293B",
            font=("Segoe UI", 9, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 10))
        tk.Button(
            self._approval_bar,
            text="Approve (Yes)",
            command=lambda: self._submit_approval("yes"),
            bg="#059669",
            fg="#FFFFFF",
            relief=tk.FLAT,
            padx=12,
            pady=4,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=4)
        tk.Button(
            self._approval_bar,
            text="Deny (No)",
            command=lambda: self._submit_approval("no"),
            bg="#DC2626",
            fg="#FFFFFF",
            relief=tk.FLAT,
            padx=12,
            pady=4,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=4)
        tk.Button(
            self._approval_bar,
            text="Edit",
            command=lambda: self._submit_approval("change"),
            bg="#475569",
            fg="#FFFFFF",
            relief=tk.FLAT,
            padx=10,
            pady=4,
            font=("Segoe UI", 9),
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=4)

        # Input bar
        bottom = tk.Frame(self.root, bg="#1F2937", padx=12, pady=10)
        bottom.pack(fill=tk.X)

        self._mic_btn = tk.Button(
            bottom,
            text="Speak",
            command=self._on_speak,
            bg="#2563EB",
            fg="#FFFFFF",
            activebackground="#1D4ED8",
            relief=tk.FLAT,
            padx=14,
            pady=7,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        )
        self._mic_btn.pack(side=tk.LEFT, padx=(0, 8))

        self._entry = tk.Entry(
            bottom,
            bg="#0F172A",
            fg="#F8FAFC",
            insertbackground="#F8FAFC",
            relief=tk.FLAT,
            font=("Segoe UI", 11),
        )
        self._entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=6, padx=(0, 8))
        self._entry.bind("<Return>", self._on_send_event)

        self._send_btn = tk.Button(
            bottom,
            text="Send",
            command=self._on_send,
            bg="#10B981",
            fg="#06281E",
            activebackground="#059669",
            relief=tk.FLAT,
            padx=14,
            pady=7,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        )
        self._send_btn.pack(side=tk.RIGHT)

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---- Thread-safe UI helpers ----

    def post_message(self, speaker: str, text: str) -> None:
        self._ui_queue.put(("msg", (speaker, text)))

    def post_status(self, status: str) -> None:
        self._ui_queue.put(("status", status))

    def _show_approval_bar(self, show: bool) -> None:
        self._ui_queue.put(("approval_bar", show))

    def _pump_ui_queue(self) -> None:
        try:
            while True:
                kind, payload = self._ui_queue.get_nowait()
                if kind == "msg":
                    speaker, text = payload
                    self._append_chat(speaker, text)
                elif kind == "status":
                    self._status_var.set(str(payload))
                elif kind == "approval_bar":
                    if payload:
                        self._approval_bar.pack(fill=tk.X, before=self._entry.master)
                        self._entry.focus_set()
                    else:
                        self._approval_bar.pack_forget()
                elif kind == "busy":
                    self._busy = bool(payload)
                    btn_state: Literal["normal", "disabled"] = (
                        "disabled" if self._busy else "normal"
                    )
                    self._mic_btn.configure(state=btn_state)
        except queue.Empty:
            pass
        if self.root.winfo_exists():
            self.root.after(40, self._pump_ui_queue)

    def _append_chat(self, speaker: str, text: str) -> None:
        self._chat.configure(state=tk.NORMAL)
        if speaker == "You":
            self._chat.insert(tk.END, "You: ", "you_lbl")
        elif speaker == "Jarvis":
            self._chat.insert(tk.END, "Jarvis: ", "jarvis_lbl")
        else:
            self._chat.insert(tk.END, f"[{speaker}] ", "sys_lbl")
        self._chat.insert(tk.END, f"{text}\n\n", "body")
        self._chat.see(tk.END)
        self._chat.configure(state=tk.DISABLED)

    # ---- Background asyncio + voice initialization ----

    def _start_backend(self) -> None:
        def _runner() -> None:
            asyncio.set_event_loop(self._loop)
            self._loop.create_task(self._init_backend())
            self._loop.run_forever()

        t = threading.Thread(target=_runner, name="jarvis-ui-loop", daemon=True)
        t.start()

    async def _init_backend(self) -> None:
        cfg_target = (
            self._config_path
            if self._config_path.exists()
            else Path("config/config.example.toml")
        )
        cfg = load_config(cfg_target)
        app = JarvisApp(cfg, console_only=self._console_only)
        app.owner = _UiOwnerChannel(self)
        app.audit.write("startup", {"mode": "ui", "model": cfg.llm.model})
        await app.kill_switch.start()
        self._app = app

        self._tts = SapiTTS(voice=cfg.voice.tts_voice, rate=cfg.voice.tts_rate)
        app.kill_switch.register_stop_callback(self._tts.stop)
        self._earcon = WinsoundEarcon()

        self.post_status(f"Ready ({cfg.llm.model.split('/')[-1]})")
        self.post_message("System", "UI ready. Type a message or click Speak.")

        # Warm up STT + audio in background so UI opens immediately
        try:
            self.post_status("Loading voice...")
            audio = SoundDeviceAudioInput(device=cfg.voice.mic_device or None)
            await audio.start()
            recorder = EnergyRecorder(audio, speech_threshold=250.0)
            stt = FasterWhisperSTT(
                model_size=cfg.voice.stt_model,
                device=cfg.voice.stt_device,
                compute_type=cfg.voice.stt_compute_type,
            )
            await asyncio.to_thread(stt.warm_up)
            self._audio = audio
            self._recorder = recorder
            self._stt = stt
            self.post_status("Ready (Voice + Text)")
        except Exception as exc:
            self._voice_error = str(exc)
            self.post_message("System", f"Voice input unavailable ({exc}); text + TTS remain active.")
            self.post_status("Ready (Text + TTS)")
        finally:
            self._voice_ready.set()

    async def speak(self, text: str, *, token: CancellationToken) -> None:
        if not self._tts_enabled or self._tts is None:
            return
        self.post_status("Speaking...")
        try:
            await self._tts.speak(text, token=token)
        except JarvisError:
            pass
        finally:
            if not self._busy:
                self.post_status("Ready")

    async def await_owner_reply(
        self, *, max_seconds: float, token: CancellationToken
    ) -> OwnerReply:
        self._show_approval_bar(True)
        self.post_status("Awaiting approval...")
        fut: asyncio.Future[OwnerReply] = self._loop.create_future()
        self._reply_future = fut

        voice_task: asyncio.Task[OwnerReply] | None = None
        if self._last_was_voice and self._recorder is not None and self._stt is not None:
            voice_task = self._loop.create_task(
                self._listen_voice_reply(max_seconds=min(max_seconds, 8.0), token=token)
            )

        try:
            if voice_task is not None:
                done, pending = await asyncio.wait(
                    {fut, voice_task},
                    timeout=max_seconds,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for p in pending:
                    p.cancel()
                if fut in done and not fut.cancelled():
                    return fut.result()
                if voice_task in done and not voice_task.cancelled():
                    exc = voice_task.exception()
                    if exc is None:
                        return voice_task.result()
                raise JarvisError(ErrorCode.TIMEOUT, "Approval timed out")
            return await asyncio.wait_for(fut, timeout=max_seconds)
        except TimeoutError as exc:
            raise JarvisError(ErrorCode.TIMEOUT, "Approval timed out") from exc
        finally:
            self._reply_future = None
            self._show_approval_bar(False)

    async def _listen_voice_reply(
        self, *, max_seconds: float, token: CancellationToken
    ) -> OwnerReply:
        assert self._app is not None and self._recorder is not None and self._stt is not None
        if self._earcon is not None:
            self._earcon.play("listening")
        rec = await self._recorder.record_utterance(
            max_seconds=max_seconds,
            silence_end_ms=750,
            token=token,
        )
        stt_res = await self._stt.transcribe(rec, hints=self._app._stt_hints())
        text = stt_res.text.strip()
        if not text:
            raise JarvisError(ErrorCode.TIMEOUT, "Empty voice reply")
        self.post_message("You", text)
        return OwnerReply(text=text, via="voice", transcript=stt_res)

    # ---- UI event handlers ----

    def _on_toggle_tts(self) -> None:
        self._tts_enabled = bool(self._tts_var.get())
        if not self._tts_enabled and self._tts is not None:
            self._tts.stop()

    def _on_stop(self) -> None:
        if self._active_token is not None:
            self._active_token.cancel("user_stop")
        if self._tts is not None:
            self._tts.stop()
        if self._reply_future is not None and not self._reply_future.done():
            self._loop.call_soon_threadsafe(
                self._reply_future.set_exception,
                JarvisError(ErrorCode.CANCELLED, "Cancelled by user"),
            )
        self.post_status("Stopped")

    def _submit_approval(self, text: str) -> None:
        if self._reply_future is not None and not self._reply_future.done():
            self.post_message("You", text)
            reply = OwnerReply(text=text, via="console", transcript=None)
            self._loop.call_soon_threadsafe(self._reply_future.set_result, reply)

    def _on_send_event(self, _event: tk.Event[tk.Entry]) -> None:
        self._on_send()

    def _on_send(self) -> None:
        text = self._entry.get().strip()
        if not text:
            return
        self._entry.delete(0, tk.END)
        self._last_was_voice = False

        if self._reply_future is not None and not self._reply_future.done():
            self.post_message("You", text)
            reply = OwnerReply(text=text, via="console", transcript=None)
            self._loop.call_soon_threadsafe(self._reply_future.set_result, reply)
            return

        if self._busy or self._app is None:
            self.post_message("System", "Still working on the previous request...")
            return

        self.post_message("You", text)
        asyncio.run_coroutine_threadsafe(self._handle_user_turn(text, source="console"), self._loop)

    def _on_speak(self) -> None:
        if self._busy or self._app is None:
            return
        if not self._voice_ready.is_set():
            self.post_message("System", "Voice model is still loading, please wait a moment...")
            return
        if self._recorder is None or self._stt is None:
            self.post_message("System", f"Microphone/STT unavailable: {self._voice_error}")
            return
        self._last_was_voice = True
        asyncio.run_coroutine_threadsafe(self._handle_voice_turn(), self._loop)

    async def _handle_voice_turn(self) -> None:
        assert self._app is not None and self._recorder is not None and self._stt is not None
        self._ui_queue.put(("busy", True))
        tok = RuntimeCancellationToken()
        self._active_token = tok
        try:
            if self._audio is not None:
                self._audio.mute()
                self._audio.unmute()
            if self._earcon is not None:
                self._earcon.play("listening")
            self.post_status("Listening...")
            rec = await self._recorder.record_utterance(
                max_seconds=self._app.config.voice.max_utterance_seconds,
                silence_end_ms=self._app.config.voice.silence_end_ms,
                token=tok,
            )
            self.post_status("Transcribing...")
            stt_res = await self._stt.transcribe(rec, hints=self._app._stt_hints())
            text = stt_res.text.strip()
            if not text:
                self.post_message("System", "Didn't catch that. Try speaking again.")
                return
            self.post_message("You", f"(voice) {text}")
            await self._run_request(text, source="voice", token=tok)
        except JarvisError as exc:
            if exc.code != ErrorCode.CANCELLED:
                self.post_message("System", str(exc))
        finally:
            self._active_token = None
            self._ui_queue.put(("busy", False))
            self.post_status("Ready")

    async def _handle_user_turn(self, text: str, *, source: str) -> None:
        self._ui_queue.put(("busy", True))
        tok = RuntimeCancellationToken()
        self._active_token = tok
        try:
            await self._run_request(text, source=source, token=tok)
        finally:
            self._active_token = None
            self._ui_queue.put(("busy", False))
            self.post_status("Ready")

    async def _run_request(
        self, text: str, *, source: str, token: CancellationToken
    ) -> None:
        assert self._app is not None
        self.post_status("Thinking...")
        req = UserRequest(
            task_id=new_id(),
            text=text,
            source="voice" if source == "voice" else "console",
            received_at=datetime.now(UTC),
        )
        reply = await self._app.handle_request(req, token)
        self.post_message("Jarvis", reply)
        await self.speak(reply, token=token)

    def _on_close(self) -> None:
        if self._tts is not None:
            self._tts.stop()
        if self._app is not None:
            asyncio.run_coroutine_threadsafe(self._app.kill_switch.stop(), self._loop)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self.root.destroy()

    def run(self) -> int:
        self._start_backend()
        self.root.after(40, self._pump_ui_queue)
        self.root.mainloop()
        return 0


def run_ui_mode(config_path: Path, *, console_only: bool = True) -> int:
    """Launch the native Tkinter Jarvis desktop UI with voice & text support."""
    ui = JarvisDesktopUI(config_path, console_only=console_only)
    return ui.run()
