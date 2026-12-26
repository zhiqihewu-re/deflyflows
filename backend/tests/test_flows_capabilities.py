"""Offline model-center regression checks. No external provider calls."""
from deerflow.config.managed_models import ManagedModel


def test_unknown_profiles_and_precedence():
    for provider in ("qwen-cn", "deepseek", "openai-compatible"):
        options = {"base_url": "https://example.com/v1"} if provider == "openai-compatible" else {}
        profile = ManagedModel(provider=provider, model="unknown-test-model", api_key="test-only", **options)
        assert not profile.runtime_config().supports_thinking
        profile.verified = True
        assert profile.runtime_config().supports_tool_calling
        profile.detected = {"thinking": True, "vision": True}
        assert profile.runtime_config().supports_thinking
        assert profile.runtime_config().supports_vision
        profile.overrides = {"thinking": False, "tools": False}
        assert not profile.runtime_config().supports_thinking
        assert not profile.runtime_config().supports_tool_calling


def test_qwen_profile():
    profile = ManagedModel(provider="qwen-cn", model="qwen3.8-flash", api_key="test-only", verified=True)
    cfg = profile.runtime_config()
    assert cfg.supports_thinking and cfg.supports_tool_calling and cfg.supports_vision
    assert cfg.supports_reasoning_effort
    profile.overrides = {"effort": False}
    assert not profile.runtime_config().supports_reasoning_effort
