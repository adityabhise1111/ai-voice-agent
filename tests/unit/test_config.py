from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from jarvis.config import JarvisConfig, load_config


@pytest.mark.unit
def test_defaults_load() -> None:
    cfg = JarvisConfig()
    assert cfg.general.language == "en"
    assert cfg.voice.input_mode == "ptt"
    assert cfg.browser.cdp_port == 9333
    assert cfg.safety.max_sends_per_hour == 10
    assert cfg.llm.max_prompt_tokens == 6000


@pytest.mark.unit
def test_example_config_loads() -> None:
    example = Path("config/config.example.toml")
    assert example.exists()
    cfg = load_config(config_path=example, env_path=None)
    assert cfg.llm.base_url == "https://integrate.api.nvidia.com/v1"
    assert cfg.llm.api_key_env == "NVIDIA_LLM"
    assert cfg.llm.model == "nvidia/nemotron-3.5-lightning-30b-a3b"
    assert len(cfg.llm.fallback_providers) == 1
    assert cfg.llm.fallback_providers[0].model == "openrouter/free"
    assert cfg.browser.allowed_domains == ["*"]


@pytest.mark.unit
def test_unknown_key_rejected(tmp_path: Path) -> None:
    bad_toml = tmp_path / "config.toml"
    bad_toml.write_text('[general]\nunknown_key = "x"\n', encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(config_path=bad_toml, env_path=None)


@pytest.mark.unit
@pytest.mark.parametrize(
    "toml_body",
    [
        "[voice]\nwake_threshold = 1.5\n",
        "[browser]\ncdp_port = 80\n",
        "[llm]\ntemperature = -0.1\n",
        "[safety]\napproval_timeout_seconds = 0\n",
    ],
)
def test_invalid_ranges_rejected(tmp_path: Path, toml_body: str) -> None:
    bad_toml = tmp_path / "config.toml"
    bad_toml.write_text(toml_body, encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(config_path=bad_toml, env_path=None)


@pytest.mark.unit
def test_get_secret_missing_and_present(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = JarvisConfig()
    monkeypatch.delenv("MISSING_JARVIS_KEY", raising=False)
    with pytest.raises(KeyError) as exc_info:
        cfg.get_secret("MISSING_JARVIS_KEY")
    assert "MISSING_JARVIS_KEY" in str(exc_info.value)

    secret_val = "sk-test-secret-do-not-echo"
    monkeypatch.setenv("TEST_JARVIS_KEY", secret_val)
    assert cfg.get_secret("TEST_JARVIS_KEY") == secret_val
