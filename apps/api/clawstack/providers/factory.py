import httpx

from clawstack.config.secrets import SecretStore
from clawstack.providers import anthropic, ollama, openai_compatible
from clawstack.providers.anthropic import AnthropicProvider
from clawstack.providers.base import ChatProvider
from clawstack.providers.credentials import CredentialCipher
from clawstack.providers.models import Provider, ProviderKind
from clawstack.providers.ollama import OllamaProvider
from clawstack.providers.openai_compatible import OpenAICompatibleProvider
from clawstack.providers.scripted import ScriptedProvider

ADAPTERS: dict[ProviderKind, type[ChatProvider]] = {
    ProviderKind.OLLAMA: OllamaProvider,
    ProviderKind.OPENAI_COMPATIBLE: OpenAICompatibleProvider,
    ProviderKind.ANTHROPIC: AnthropicProvider,
    ProviderKind.SCRIPTED: ScriptedProvider,
}

DEFAULT_BASE_URLS: dict[ProviderKind, str] = {
    ProviderKind.OLLAMA: ollama.DEFAULT_BASE_URL,
    ProviderKind.OPENAI_COMPATIBLE: openai_compatible.DEFAULT_BASE_URL,
    ProviderKind.ANTHROPIC: anthropic.DEFAULT_BASE_URL,
    ProviderKind.SCRIPTED: "scripted://local",
}


class ProviderFactory:
    """Builds adapters from provider records. All adapters share one HTTP client."""

    def __init__(self, cipher: CredentialCipher, secrets: SecretStore) -> None:
        self._cipher = cipher
        self._secrets = secrets
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10))

    def api_key(self, record: Provider) -> str | None:
        if record.encrypted_api_key:
            return self._cipher.decrypt(record.encrypted_api_key)
        if record.api_key_secret:
            return self._secrets.get(record.api_key_secret)
        return None

    def build(self, record: Provider) -> ChatProvider:
        adapter = ADAPTERS[record.kind]
        return adapter(base_url=record.base_url, api_key=self.api_key(record), client=self._client)

    async def aclose(self) -> None:
        await self._client.aclose()
