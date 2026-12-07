"""Secret resolution.

Lookup order for a secret named ``openai_api_key``:

1. Environment variable ``CLAWSTACK_SECRET_OPENAI_API_KEY`` (optional deployment override).
2. A file named ``openai_api_key`` in ``<storage.path>/secrets``, then in each of
   ``secrets.directories`` (``/run/secrets`` by default, where Docker mounts secrets).
3. The OS keyring, service ``clawstack``, when ``secrets.keyring`` is enabled.
"""

import logging
import os
import re
from pathlib import Path

from clawstack.config.settings import SecretsSettings

logger = logging.getLogger(__name__)

ENV_PREFIX = "CLAWSTACK_SECRET_"
KEYRING_SERVICE = "clawstack"
_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,127}$")


class SecretError(Exception):
    pass


def validate_secret_name(name: str) -> str:
    if not _NAME_PATTERN.fullmatch(name) or ".." in name:
        raise SecretError(
            f"Invalid secret name {name!r}: use lowercase letters, digits, '_', '-' and '.'"
        )
    return name


class SecretStore:
    def __init__(self, settings: SecretsSettings, local_dir: Path) -> None:
        self._directories = [local_dir, *settings.directories]
        self._use_keyring = settings.keyring
        self._local_dir = local_dir

    def get(self, name: str) -> str | None:
        validate_secret_name(name)
        env_value = os.environ.get(ENV_PREFIX + name.upper().replace("-", "_").replace(".", "_"))
        if env_value:
            return env_value
        for directory in self._directories:
            path = directory / name
            if path.is_file():
                return path.read_text(encoding="utf-8").strip()
        if self._use_keyring:
            return self._from_keyring(name)
        return None

    def require(self, name: str) -> str:
        value = self.get(name)
        if value is None:
            raise SecretError(
                f"Secret {name!r} not found. Set {ENV_PREFIX}{name.upper()} or create a "
                f"file named {name!r} in {self._local_dir} or a configured secrets directory."
            )
        return value

    def write_local(self, name: str, value: str) -> Path:
        """Store a secret in the local secrets directory with owner-only permissions."""
        validate_secret_name(name)
        self._local_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self._local_dir / name
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(value)
        return path

    @staticmethod
    def _from_keyring(name: str) -> str | None:
        try:
            import keyring
        except ImportError as exc:
            raise SecretError(
                "secrets.keyring is enabled but the 'keyring' package is not installed. "
                "Install clawstack[keyring]."
            ) from exc
        value: str | None = keyring.get_password(KEYRING_SERVICE, name)
        return value
