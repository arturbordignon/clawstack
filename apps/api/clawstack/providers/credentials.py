"""Encryption of provider API keys at rest."""

import logging

from cryptography.fernet import Fernet, InvalidToken

from clawstack.config.secrets import SecretStore
from clawstack.errors import ServiceUnavailableError

logger = logging.getLogger(__name__)

ENCRYPTION_KEY_SECRET = "encryption_key"  # noqa: S105 (secret name, not a value)


def load_or_create_encryption_key(secrets: SecretStore) -> bytes:
    """Return the instance encryption key, creating a local one on first start."""
    existing = secrets.get(ENCRYPTION_KEY_SECRET)
    if existing:
        return existing.encode()
    key = Fernet.generate_key()
    try:
        path = secrets.write_local(ENCRYPTION_KEY_SECRET, key.decode())
    except FileExistsError:
        # Another process (API or worker) created it first; use theirs.
        return secrets.require(ENCRYPTION_KEY_SECRET).encode()
    logger.warning(
        "Generated a new credential encryption key at %s. Back it up: stored provider "
        "API keys cannot be decrypted without it.",
        path,
    )
    return key


class CredentialCipher:
    def __init__(self, key: bytes) -> None:
        self._fernet = Fernet(key)

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode()).decode()

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._fernet.decrypt(ciphertext.encode()).decode()
        except InvalidToken as exc:
            raise ServiceUnavailableError(
                "A stored credential cannot be decrypted. The encryption key changed "
                "since it was saved; re-enter the provider API key."
            ) from exc
