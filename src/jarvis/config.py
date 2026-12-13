from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field


class GeneralConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    log_dir: str = "logs"
    audit_log: str = "logs/audit.jsonl"
    ledger_path: str = "state/ledger.jsonl"
    language: str = "en"


class VoiceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_mode: Literal["ptt", "wake", "console"] = "ptt"
    ptt_hotkey: str = "ctrl+alt+space"
    kill_hotkey: str = "ctrl+alt+q"
    wake_phrase: str = "hey_jarvis"
    wake_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    mic_device: str = ""
    max_utterance_seconds: float = Field(default=20.0, gt=0.0, le=120.0)
    silence_end_ms: int = Field(default=900, gt=0, le=10000)
    stt_provider: str = "faster_whisper"
    stt_model: str = "small.en"
    stt_device: str = "cpu"
    stt_compute_type: str = "int8"
    tts_provider: str = "sapi"
    tts_voice: str = ""
    tts_rate: int = Field(default=0, ge=-10, le=10)
    half_duplex_guard_ms: int = Field(default=400, ge=0, le=5000)
    redact_transcripts: bool = False
    debug_save_audio: bool = False


class LLMFallbackConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = "openai_compat"
    base_url: str
    api_key_env: str
    model: str


class LLMConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = "openai_compat"
    base_url: str = "https://openrouter.ai/api/v1"
    api_key_env: str = "OPEN_ROUTER_API_KEY"
    model: str = "openai/gpt-4o-mini"
    fallback_models: list[str] = Field(default_factory=list)
    fallback_providers: list[LLMFallbackConfig] = Field(default_factory=list)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_steps: int = Field(default=12, ge=1, le=50)
    max_wall_seconds: float = Field(default=120.0, gt=0.0)
    request_timeout_seconds: float = Field(default=45.0, gt=0.0)
    parallel_tool_calls: bool = False
    max_prompt_tokens: int = Field(default=6000, gt=0)


class BrowserConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adapter: str = "agent_browser_cli"
    mode: Literal["jarvis_profile", "attach_auto", "agent_browser_launch"] = "jarvis_profile"
    browser_binary: str = ""
    profile_dir: str = "state/jarvis-profile"
    cdp_port: int = Field(default=9333, ge=1024, le=65535)
    cdp_host: str = "127.0.0.1"
    agent_browser_bin: str = "agent-browser"
    session_name: str = "jarvis"
    command_timeout_seconds: float = Field(default=20.0, gt=0.0)
    allowed_domains: list[str] = Field(default_factory=lambda: ["web.whatsapp.com"])
    allow_attach_daily_browser: bool = False
    stop_browser_on_idle_minutes: int = Field(default=0, ge=0)


class SafetyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_timeout_seconds: float = Field(default=30.0, gt=0.0)
    approval_max_reprompts: int = Field(default=1, ge=0, le=5)
    pending_action_ttl_seconds: float = Field(default=120.0, gt=0.0)
    duplicate_window_seconds: int = Field(default=600, ge=0)
    log_message_bodies: bool = False
    policy_file: str = "config/policy.toml"
    max_sends_per_hour: int = Field(default=10, ge=1)


class WhatsAppConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = "https://web.whatsapp.com/"
    min_match_score: float = Field(default=0.86, ge=0.0, le=1.0)
    ambiguity_margin: float = Field(default=0.08, ge=0.0, le=1.0)
    allow_group_chats: bool = False


class JarvisConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    general: GeneralConfig = Field(default_factory=GeneralConfig)
    voice: VoiceConfig = Field(default_factory=VoiceConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    browser: BrowserConfig = Field(default_factory=BrowserConfig)
    safety: SafetyConfig = Field(default_factory=SafetyConfig)
    whatsapp: WhatsAppConfig = Field(default_factory=WhatsAppConfig)

    def get_secret(self, env_name: str) -> str:
        """Read a secret from the process environment without ever echoing its value."""
        value = os.environ.get(env_name, "").strip()
        if not value:
            raise KeyError(f"Required environment variable '{env_name}' is not set or empty.")
        return value


def load_config(
    config_path: Path | None = Path("config/config.toml"),
    env_path: Path | None = Path(".env"),
) -> JarvisConfig:
    """Load JarvisConfig from TOML (if present) and load .env into os.environ."""
    if env_path is not None and env_path.exists():
        load_dotenv(env_path, override=False)

    raw: dict[str, object] = {}
    if config_path is not None and config_path.exists():
        with config_path.open("rb") as f:
            raw = tomllib.load(f)

    return JarvisConfig.model_validate(raw)
