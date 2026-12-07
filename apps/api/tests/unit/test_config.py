from pathlib import Path

import pytest

from clawstack.config.secrets import SecretError, SecretStore, validate_secret_name
from clawstack.config.settings import ConfigError, SecretsSettings, load_settings


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_defaults_without_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    assert settings.server.port == 8000
    assert settings.providers.entries == {}


def test_toml_and_env_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = write(
        tmp_path / "c.toml",
        """
[server]
port = 9000

[providers]
default = "ollama"

[providers.ollama]
kind = "ollama"
base_url = "http://localhost:11434"
""",
    )
    monkeypatch.setenv("CLAWSTACK_SERVER__PORT", "9100")
    settings = load_settings(config)
    assert settings.server.port == 9100
    assert settings.providers.default == "ollama"
    assert settings.providers.entries["ollama"].kind == "ollama"


def test_unknown_key_is_rejected(tmp_path: Path) -> None:
    config = write(tmp_path / "c.toml", "[server]\nprot = 1\n")
    with pytest.raises(ConfigError, match=r"server\.prot"):
        load_settings(config)


def test_default_provider_must_exist(tmp_path: Path) -> None:
    config = write(tmp_path / "c.toml", '[providers]\ndefault = "missing"\n')
    with pytest.raises(ConfigError, match="unknown provider"):
        load_settings(config)


def test_invalid_toml_reports_file(tmp_path: Path) -> None:
    config = write(tmp_path / "c.toml", "[server\n")
    with pytest.raises(ConfigError, match="invalid TOML"):
        load_settings(config)


def test_missing_explicit_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_settings(tmp_path / "nope.toml")


def test_secret_lookup_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    local = tmp_path / "local"
    mounted = tmp_path / "mounted"
    mounted.mkdir()
    write(mounted / "api_key", "from-mounted\n")
    store = SecretStore(SecretsSettings(directories=[mounted]), local)
    assert store.get("api_key") == "from-mounted"

    store.write_local("api_key", "from-local")
    assert store.get("api_key") == "from-local"
    assert (local / "api_key").stat().st_mode & 0o777 == 0o600

    monkeypatch.setenv("CLAWSTACK_SECRET_API_KEY", "from-env")
    assert store.get("api_key") == "from-env"


def test_missing_secret_error_names_options(tmp_path: Path) -> None:
    store = SecretStore(SecretsSettings(directories=[]), tmp_path)
    assert store.get("absent") is None
    with pytest.raises(SecretError, match="CLAWSTACK_SECRET_ABSENT"):
        store.require("absent")


@pytest.mark.parametrize("name", ["../etc/passwd", "a/b", "UPPER", "", "x..y"])
def test_secret_names_cannot_escape_directory(name: str) -> None:
    with pytest.raises(SecretError):
        validate_secret_name(name)
