"""Administrator-managed model profiles, separate from YAML.

The encrypted catalog and its local key live in the persistent runtime home.
Writers are serialized across threads/processes; readers see atomic snapshots.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationInfo, field_validator, model_validator

from deerflow.config._boolean_guards import reject_boolean
from deerflow.config.extensions_config import extensions_config_file_lock
from deerflow.config.file_signature import get_config_signature
from deerflow.config.managed_model_providers import OPENAI_GPT6_MODELS, get_managed_model_provider, resolve_managed_model_provider, resolve_preset_model
from deerflow.config.model_config import ModelConfig, ReasoningCapabilities
from deerflow.config.runtime_paths import runtime_home
from deerflow.config.secret_file import read_or_create_secret_file
from deerflow.utils.atomic_write import cleanup_failed_atomic_write

if TYPE_CHECKING:
    from deerflow.config.app_config import AppConfig

_lock = threading.RLock()
_cache: tuple | None = None


class Connection(BaseModel):
    id: str
    label: str
    provider: str
    base_url: str | None = None
    api_key: SecretStr | None = None
    enabled: bool = True
    revision: str
    catalog: list[str] = Field(default_factory=list)
    partial: bool = False
    synced: str | None = None
    error: str | None = None

    def public(self):
        return self.model_dump(exclude={"api_key"}) | {"has_key": bool(self.api_key)}


class ManagedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(default="", pattern=r"^(?:[A-Za-z0-9][A-Za-z0-9_.-]{0,99})?$")
    provider: str = "openai-compatible"
    display_name: str = Field(default="", max_length=100)
    model: str = Field(min_length=1, max_length=200)
    base_url: str | None = Field(default=None, max_length=2048)
    api_key: SecretStr | None = None
    enabled: bool = True
    supports_vision: bool | None = None
    reasoning: ReasoningCapabilities | None = None
    context_window: int | None = Field(default=None, gt=0)
    max_tokens: int | None = Field(default=None, gt=0)
    revision: str | None = None
    connection_id: str | None = None
    favorite: bool = False
    preferred: bool = False
    verified: bool = False
    overrides: dict[str, bool] = Field(default_factory=dict)
    detected: dict[str, bool] = Field(default_factory=dict)

    @field_validator("base_url")
    @classmethod
    def valid_endpoint(cls, value: str | None) -> str | None:
        if value is None:
            return value
        try:
            url = urlsplit(value)
            port = url.port
        except ValueError:
            raise ValueError("Invalid endpoint URL") from None
        if url.scheme not in {"https", "http"} or not url.hostname or url.username is not None or url.password is not None or url.query or url.fragment or (port is not None and port == 0):
            raise ValueError("Use an HTTP(S) base URL without credentials, query or fragment")
        return value.rstrip("/")

    def public(self) -> dict:
        return {**self.model_dump(exclude={"api_key"}), "has_api_key": bool(self.api_key and self.api_key.get_secret_value()), "source": "managed"}

    @field_validator("context_window", "max_tokens", mode="before")
    @classmethod
    def numeric_capabilities(cls, value: object, info: ValidationInfo) -> object:
        return reject_boolean(value, info, kind="an integer")

    @field_validator("provider")
    @classmethod
    def valid_provider(cls, value: str) -> str:
        get_managed_model_provider(value)
        return value

    @field_validator("model")
    @classmethod
    def valid_model_id(cls, value: str) -> str:
        if any(ord(char) < 32 or 127 <= ord(char) <= 159 for char in value):
            raise ValueError("Model IDs cannot contain control characters")
        return value

    @field_validator("api_key")
    @classmethod
    def reject_mask(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and re.fullmatch(r"[＊*•●]+", value.get_secret_value()):
            raise ValueError("Enter a real API key, not a password mask")
        if value is not None and value.get_secret_value() and not value.get_secret_value().strip():
            raise ValueError("API keys cannot consist only of whitespace")
        return value

    @model_validator(mode="after")
    def validate_routing(self) -> ManagedModel:
        if self.provider == "openai-compatible":
            if not self.base_url:
                raise ValueError("Custom providers require a base URL")
        elif self.base_url is not None:
            raise ValueError("Preset endpoints cannot be overridden")
        if self.reasoning and self.reasoning.effort and self.reasoning.effort.path not in {"reasoning_effort", "extra_body.reasoning_effort", "output_config.effort", "effort"}:
            raise ValueError("Managed reasoning effort must target a request effort parameter")
        return self

    def runtime_config(self) -> ModelConfig:
        api_key = self.api_key.get_secret_value() if self.api_key else None
        if self.provider == "openai-compatible":
            settings = {**resolve_managed_model_provider(self.base_url), "api_key": api_key or "not-required"}
        else:
            if not api_key:
                raise ValueError("This provider requires an API key")
            settings = resolve_preset_model(self.provider, self.model, api_key)
        if self.reasoning is not None:
            # Remove derived legacy fields/templates when an admin supplies a
            # contract. Protocol dialect is still interpreted by the factory.
            for field in ("reasoning", "supports_thinking", "supports_reasoning_effort"):
                settings.pop(field, None)
            if self.reasoning.thinking == "unsupported":
                settings.pop("when_thinking_enabled", None)
            if self.reasoning.thinking == "required":
                settings.pop("when_thinking_disabled", None)
            # Preset effort defaults must also obey the explicit contract.
            # Keep compatible defaults and non-effort protocol parameters.
            effort = self.reasoning.effort
            for field in ("when_thinking_enabled", "when_thinking_disabled"):
                template = settings.get(field)
                if template and "reasoning_effort" in template:
                    if effort is None or effort.path != "reasoning_effort" or template["reasoning_effort"] not in effort.values:
                        template.pop("reasoning_effort")
                        if not template:
                            settings.pop(field)
            reasoning = self.reasoning
            if self.provider == "openai" and self.model in OPENAI_GPT6_MODELS and effort is not None:
                # The preset owns Responses routing. Translate stored wire paths
                # on a runtime copy; ChatOpenAI serializes this as reasoning.effort.
                reasoning = reasoning.model_copy(update={"effort": effort.model_copy(update={"path": "reasoning_effort"})})
            settings["reasoning"] = reasoning
        if self.supports_vision is not None:
            settings["supports_vision"] = self.supports_vision
        caps = self.detected | self.overrides
        if self.verified or "tools" in caps:
            settings["supports_tool_calling"] = caps.get("tools", True)
        if "vision" in caps:
            settings["supports_vision"] = caps["vision"]
        if "thinking" in caps or caps.get("effort") is False:
            contract = settings.get("reasoning") or {}
            contract = contract.model_dump() if hasattr(contract, "model_dump") else dict(contract)
            if caps.get("thinking") is False:
                contract = {"thinking": "unsupported", "dialect": "none"}
                settings.pop("when_thinking_enabled", None)
            elif caps.get("thinking") and contract.get("thinking","unsupported") == "unsupported":
                contract = {"thinking": "optional", "dialect": "none", "history": "preserve"}
                settings["when_thinking_enabled"] = {"extra_body": {"enable_thinking": True}}
                settings["when_thinking_disabled"] = {"extra_body": {"enable_thinking": False}}
            if caps.get("effort") is False:
                contract.pop("effort", None)
            settings["reasoning"] = contract
        if self.max_tokens is not None:
            settings["max_tokens"] = self.max_tokens
        result = ModelConfig(
            name=self.name or "connection-check",
            display_name=self.display_name or f"{get_managed_model_provider(self.provider).display_name} · {self.model}"[:100],
            model=self.model,
            context_window=self.context_window,
            **settings,
        )
        result._managed_provider = get_managed_model_provider(self.provider).display_name
        return result


class ManagedModelInputError(ValueError):
    """Safe user input errors, separate from encryption/storage failures."""


def retained_api_key(config: ManagedModel, previous: ManagedModel | None) -> SecretStr | None:
    """Never reuse credentials after changing the provider or custom endpoint."""
    if config.api_key is not None:
        return config.api_key
    if previous and (previous.provider, previous.base_url) == (config.provider, config.base_url):
        return previous.api_key
    return None


class ManagedModelStore:
    def __init__(self):
        self.path = runtime_home() / "managed-models" / "catalog.enc"
        self.key_path = self.path.with_name("key")

    def _cipher(self, *, create: bool = False):
        from cryptography.fernet import Fernet

        # An empty key file is an older release's interrupted first save: it
        # encrypted nothing, so it is recoverable exactly when no catalog exists.
        if not self.key_path.exists() or not self.key_path.read_bytes().strip():
            if not create or self.path.exists():
                raise ValueError("Managed model encryption key is missing; restore it from backup")
            # Exclusive create (replacing an abandoned empty file): a peer sharing
            # the runtime home that published first keeps its key.
            read_or_create_secret_file(self.key_path, lambda: Fernet.generate_key().decode("ascii"))
        return Fernet(self.key_path.read_bytes())

    def snapshot(self) -> tuple[list[Connection], list[ManagedModel]]:
        if not self.path.exists():
            return [], []
        try:
            raw = json.loads(self._cipher().decrypt(self.path.read_bytes()))
            if isinstance(raw, list):
                # Read legacy data without mutating it during startup. Stable IDs
                # come from the first binding, never from a hash of the key.
                links: list[Connection] = []
                models = [ManagedModel.model_validate(row) for row in raw]
                for item in models:
                    link = next((x for x in links if (x.provider, x.base_url, x.api_key) ==
                                 (item.provider, item.base_url, item.api_key)), None)
                    if link is None:
                        link = Connection(id="legacy-" + item.name, label=get_managed_model_provider(item.provider).display_name
                                          + f" · {len(links)+1}", provider=item.provider, base_url=item.base_url,
                                          api_key=item.api_key, revision=item.revision or item.name)
                        links.append(link)
                    item.connection_id = link.id
                return links, models
            if raw["version"] != 2:
                raise ValueError
            links = [Connection.model_validate(x) for x in raw["connections"]]
            by_id = {x.id: x for x in links}
            models = [ManagedModel.model_validate(x) for x in raw["models"]]
            for item in models:
                link = by_id[item.connection_id]
                if (link.provider, link.base_url) != (item.provider, item.base_url):
                    raise ValueError
                item.api_key = link.api_key
            return links, models
        except Exception:
            raise ValueError("Cannot read managed models; check the catalog and encryption key") from None

    def list(self) -> list[ManagedModel]:
        return self.snapshot()[1]

    def _commit(self, links, models):
        payload = {"version": 2, "connections": [
            x.model_dump(exclude={"api_key"}) | {"api_key": x.api_key.get_secret_value() if x.api_key else None}
            for x in links], "models": [x.model_dump(exclude={"api_key"}) for x in models]}
        self._write(self.path, self._cipher(create=True).encrypt(json.dumps(payload, ensure_ascii=False).encode()))

    def change(self, callback):
        with _lock, extensions_config_file_lock(self.path):
            links, models = self.snapshot()
            callback(links, models)
            self._commit(links, models)

    def save(self, config: ManagedModel, *, expected_revision: str | None, reserved_names: set[str] | None = None, deduplicate: bool = False, expected_source: tuple[str, str] | None = None) -> ManagedModel:
        with _lock, extensions_config_file_lock(self.path):
            links, records = self.snapshot()
            if expected_source is not None and not any((item.name, item.revision) == expected_source for item in records):
                raise FileExistsError("Connection changed; reload before importing")
            if deduplicate:
                for item in records:
                    if (item.provider, item.base_url, item.api_key, item.model) == (config.provider, config.base_url, config.api_key, config.model):
                        return item
            if not config.name:
                if expected_revision is not None:
                    raise ManagedModelInputError("An existing model name is required when editing")
                slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", config.model).strip("-._") or "model"
                names = {item.name for item in records} | (reserved_names or set())
                while True:
                    name = f"{config.provider}-{slug}"[:85].rstrip("-._") + "-" + uuid4().hex[:12]
                    if name not in names:
                        break
                config = config.model_copy(update={"name": name})
            previous = next((item for item in records if item.name == config.name), None)
            if previous is None and expected_revision is not None:
                raise FileNotFoundError("Model no longer exists")
            if previous is not None and (expected_revision is None or previous.revision != expected_revision):
                raise FileExistsError("Model changed or already exists; reload before saving")
            secret = retained_api_key(config, previous)
            if config.provider != "openai-compatible" and config.enabled and not (secret and secret.get_secret_value()):
                raise ManagedModelInputError("This provider requires an API key; enter a key or disable the model")
            display_name = config.display_name or f"{get_managed_model_provider(config.provider).display_name} · {config.model}"[:100]
            # Validate capability overrides before any encrypted write.
            candidate = config.model_copy(update={"api_key": secret})
            if config.enabled:
                try:
                    candidate.runtime_config()
                except ValueError:
                    raise ManagedModelInputError("Invalid model capability overrides") from None
            saved = config.model_copy(update={"api_key": secret, "display_name": display_name, "revision": uuid4().hex})
            saved.connection_id = None
            records = [saved if item.name == saved.name else item for item in records] if previous else [*records, saved]
            # Compatibility for native save/import callers. Never let an
            # untrusted connection_id redirect a credential to another host.
            link = next((x for x in links if x.id == (previous.connection_id if previous else None)), None)
            if link and (link.provider, link.base_url, link.api_key) != (saved.provider, saved.base_url, secret):
                if sum(x.connection_id == link.id for x in records if x.name != saved.name):
                    # Legacy edit addresses one model. Detach it instead of
                    # changing credentials on its siblings.
                    link = None
                else:
                    link.provider, link.base_url, link.api_key = saved.provider, saved.base_url, secret
                    link.catalog, link.synced, link.error, link.revision = [], None, None, uuid4().hex
            if link is None:
                link = next((x for x in links if (x.provider, x.base_url, x.api_key) ==
                             (saved.provider, saved.base_url, secret)), None)
            if link is None:
                link = Connection(id=uuid4().hex, label=display_name, provider=saved.provider,
                                  base_url=saved.base_url, api_key=secret, revision=uuid4().hex)
                links.append(link)
            saved.connection_id = link.id
            saved.favorite = bool(previous and previous.favorite)
            saved.preferred = bool(previous and previous.preferred and saved.enabled)
            same_target = previous and (previous.model, previous.provider, previous.base_url, previous.api_key) == (
                saved.model, saved.provider, saved.base_url, secret
            )
            saved.verified = bool(same_target and previous.verified)
            saved.detected = dict(previous.detected) if same_target else {}
            if previous and not same_target:
                saved.overrides = {}
            self._commit(links, records)
            return saved

    @staticmethod
    def _write(path: Path, content: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                # Discarding the temporary must not replace the outcome of the
                # write (or of a failed ``os.replace``) with a cleanup error.
                cleanup_failed_atomic_write(temporary)


def merge_managed_models(config: AppConfig) -> AppConfig:
    """Return a fresh effective snapshot on changes; never mutate an active run."""
    global _cache
    store = ManagedModelStore()
    signature = (str(store.path), get_config_signature(store.path), get_config_signature(store.key_path))
    if signature[1] is None:
        return config
    with _lock:
        if _cache is not None and _cache[0] is config and _cache[1] == signature:
            return _cache[2]
        yaml_names = {item.name for item in config.models}
        links, records = store.snapshot()
        active = {x.id for x in links if x.enabled}
        managed = [item.runtime_config() for item in records if item.connection_id in active and item.enabled and item.name not in yaml_names]
        preferred = {x.name for x in records if x.preferred}
        ordered = sorted([*config.models, *managed], key=lambda x: x.name not in preferred)
        result = config.model_copy(update={"models": ordered})
        result._models_by_name = {**config._models_by_name, **{item.name: item for item in managed}}
        result._managed_model_names = {item.name for item in managed}
        _cache = (config, signature, result)
        return result
