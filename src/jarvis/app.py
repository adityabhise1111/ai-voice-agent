from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from jarvis.adapters.browser import AgentBrowserCliAdapter, ChromeBrowserLauncher
from jarvis.agent import RuntimeOrchestrator
from jarvis.config import JarvisConfig, load_config
from jarvis.contracts import (
    Adapters,
    CancellationToken,
    ExecutionContext,
    SttHints,
    TaskContext,
    ToolCall,
    UserRequest,
    new_id,
)
from jarvis.llm import create_llm_provider
from jarvis.observability import AuditWriter, setup_logging
from jarvis.safety import (
    JsonlActionLedger,
    RuntimeApprovalManager,
    RuntimeCancellationToken,
    RuntimeKillSwitch,
    RuntimePendingActionStore,
    RuntimePolicyEngine,
)
from jarvis.skills.whatsapp import WhatsAppSkill, register_whatsapp_tools
from jarvis.tools import RuntimeActionExecutor, RuntimeToolRegistry
from jarvis.tools.primitives import register_browser_primitives
from jarvis.voice import (
    ConsoleOwnerChannel,
    EnergyRecorder,
    FasterWhisperSTT,
    PushToTalkHotkey,
    SapiTTS,
    SoundDeviceAudioInput,
    VoiceSession,
    WinsoundEarcon,
)

PINNED_AGENT_BROWSER_VERSION = "0.45.0"


def check_agent_browser_pin() -> tuple[bool, str]:
    pkg_json = Path("package.json")
    if not pkg_json.exists():
        return False, "package.json missing"
    data = json.loads(pkg_json.read_text(encoding="utf-8"))
    ver = str(data.get("dependencies", {}).get("agent-browser", ""))
    return ver == PINNED_AGENT_BROWSER_VERSION, ver or "(not pinned)"


class JarvisApp:
    """Composition root wiring config, observability, safety, tools, LLM, voice, and skills."""

    def __init__(
        self,
        config: JarvisConfig,
        *,
        console_only: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
        register_skills: bool = True,
    ) -> None:
        self.config = config
        self.run_id = new_id()
        self.logger = setup_logging(config.general.log_dir)
        self.audit = AuditWriter(
            config.general.audit_log,
            run_id=self.run_id,
            log_message_bodies=config.safety.log_message_bodies,
        )
        self.ledger = JsonlActionLedger(
            config.general.ledger_path,
            duplicate_window_seconds=config.safety.duplicate_window_seconds,
        )
        self.recovered_records = self.ledger.recover_on_startup()
        self.pending = RuntimePendingActionStore()

        policy_path = Path(config.safety.policy_file)
        if not policy_path.exists():
            policy_path = Path("config/policy.example.toml")
        self.policy = RuntimePolicyEngine.from_file(
            policy_path,
            allowed_domains=config.browser.allowed_domains,
        )
        self.approvals = RuntimeApprovalManager(
            max_reprompts=config.safety.approval_max_reprompts,
            listen_seconds=config.safety.approval_timeout_seconds if console_only else 6.0,
        )
        self.kill_switch = RuntimeKillSwitch(
            kill_hotkey=config.voice.kill_hotkey,
            console_only=console_only,
        )
        self.registry = RuntimeToolRegistry()
        self.verifiers: dict[str, Any] = {}

        self.launcher = ChromeBrowserLauncher(
            host=config.browser.cdp_host,
            session=config.browser.session_name,
        )
        self.browser_adapter = AgentBrowserCliAdapter(
            allowed_domains=config.browser.allowed_domains,
            command_timeout_s=config.browser.command_timeout_seconds,
            session=config.browser.session_name,
            audit=self.audit,
        )
        self.adapters = Adapters(browser=self.browser_adapter)
        self.whatsapp_skill = WhatsAppSkill(launcher=self.launcher)
        if register_skills:
            register_whatsapp_tools(self.registry, self.whatsapp_skill, self.verifiers)
            register_browser_primitives(self.registry, launcher=self.launcher)

        self.executor = RuntimeActionExecutor(
            registry=self.registry,
            policy=self.policy,
            approvals=self.approvals,
            verifiers=self.verifiers,
            audit=self.audit,
        )
        self.provider = create_llm_provider(config, transport=transport, audit=self.audit)
        self.fallback_providers = [
            create_llm_provider(config, model_override=m, transport=transport, audit=self.audit)
            for m in config.llm.fallback_models
        ] + [
            create_llm_provider(
                config,
                provider_override=fb.provider,
                base_url_override=fb.base_url,
                api_key_env_override=fb.api_key_env,
                model_override=fb.model,
                transport=transport,
                audit=self.audit,
            )
            for fb in config.llm.fallback_providers
        ]
        self.owner: Any = ConsoleOwnerChannel()
        self._active_token: CancellationToken | None = None

        def _ectx_factory(call: ToolCall) -> ExecutionContext:
            tok = self._active_token or RuntimeCancellationToken()
            return ExecutionContext(
                task_id=call.id,
                tool_call_id=call.id,
                cancel=tok,
                adapters=self.adapters,
                owner=self.owner,
                ledger=self.ledger,
                pending=self.pending,
                config=self.config,
            )

        self.orchestrator = RuntimeOrchestrator(
            config=self.config,
            provider=self.provider,
            registry=self.registry,
            executor=self.executor,
            ectx_factory=_ectx_factory,
            fallback_providers=self.fallback_providers,
        )

    def _stt_hints(self) -> SttHints:
        recent = self.ledger.recent(7 * 24 * 3600)
        names = sorted({r.recipient_id for r in recent if r.recipient_id})
        return SttHints(names=names, language=self.config.general.language)

    async def handle_request(self, req: UserRequest, token: CancellationToken) -> str:
        self._active_token = token
        self.browser_adapter.set_token(token)
        self.kill_switch.bind_task(token)
        try:
            now = datetime.now(UTC)
            ctx = TaskContext(
                task_id=req.task_id,
                request=req,
                started_at=now,
                deadline=now + timedelta(seconds=self.config.llm.max_wall_seconds),
                cancel=token,
                last_task_summary=self.orchestrator.last_task_summary,
            )
            res = await self.orchestrator.handle(req, ctx, self.owner)
            return res.spoken_summary
        finally:
            self.kill_switch.unbind_task()
            self.browser_adapter.set_token(None)
            self._active_token = None

    async def handle_text(self, text: str) -> str:
        tok = RuntimeCancellationToken()
        req = UserRequest(
            task_id=new_id(),
            text=text,
            source="console",
            received_at=datetime.now(UTC),
        )
        return await self.handle_request(req, tok)


async def run_text_mode(config_path: Path, *, console_only: bool = True) -> int:
    cfg_target = config_path if config_path.exists() else Path("config/config.example.toml")
    cfg = load_config(cfg_target)
    app = JarvisApp(cfg, console_only=console_only)
    app.audit.write("startup", {"mode": "text", "model": cfg.llm.model})
    await app.kill_switch.start()
    if app.recovered_records:
        print(
            f"Notice: {len(app.recovered_records)} interrupted action(s) marked INCONCLUSIVE. "
            "Please check WhatsApp before retrying.",
            flush=True,
        )
    print("Jarvis text mode ready. Type a request or 'exit' to quit.", flush=True)
    try:
        while True:
            line = await asyncio.to_thread(input, "You> ")
            text = line.strip()
            if not text:
                continue
            if text.lower() in {"exit", "quit"}:
                break
            reply = await app.handle_text(text)
            print(f"Jarvis: {reply}", flush=True)
    except (EOFError, KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await app.kill_switch.stop()
        app.audit.write("shutdown", {"mode": "text"})
    return 0


async def run_voice_mode(config_path: Path, *, console_only: bool = False) -> int:
    cfg_target = config_path if config_path.exists() else Path("config/config.example.toml")
    cfg = load_config(cfg_target)
    app = JarvisApp(cfg, console_only=console_only)
    pin_ok, pin_ver = check_agent_browser_pin()
    app.audit.write(
        "startup",
        {"mode": "voice", "model": cfg.llm.model, "agent_browser": pin_ver, "pin_ok": pin_ok},
    )
    await app.kill_switch.start()

    audio = SoundDeviceAudioInput(device=cfg.voice.mic_device or None)
    recorder = EnergyRecorder(audio)
    stt = FasterWhisperSTT(
        model_size=cfg.voice.stt_model,
        device=cfg.voice.stt_device,
        compute_type=cfg.voice.stt_compute_type,
    )
    await asyncio.to_thread(stt.warm_up)
    tts = SapiTTS(voice=cfg.voice.tts_voice, rate=cfg.voice.tts_rate)
    app.kill_switch.register_stop_callback(tts.stop)
    earcon = WinsoundEarcon()
    session = VoiceSession(
        audio=audio,
        recorder=recorder,
        stt=stt,
        tts=tts,
        earcon=earcon,
        kill_switch=app.kill_switch,
        hints_provider=app._stt_hints,
        token_factory=RuntimeCancellationToken,
        audit=app.audit,
        half_duplex_guard_ms=cfg.voice.half_duplex_guard_ms,
        max_utterance_seconds=cfg.voice.max_utterance_seconds,
        silence_end_ms=cfg.voice.silence_end_ms,
    )
    app.owner = session

    ptt = PushToTalkHotkey(hotkey=cfg.voice.ptt_hotkey)
    ptt.start(asyncio.get_running_loop(), session.submit_wake)
    print(
        f"Jarvis voice mode ready. Press {cfg.voice.ptt_hotkey} to speak, {cfg.voice.kill_hotkey} to stop.",
        flush=True,
    )
    try:
        await session.run(app.handle_request)
    except (asyncio.CancelledError, KeyboardInterrupt):
        pass
    finally:
        ptt.stop()
        await app.kill_switch.stop()
        app.audit.write("shutdown", {"mode": "voice"})
    return 0
