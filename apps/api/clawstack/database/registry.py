"""Import every model module so ``Base.metadata`` is complete (Alembic, tests)."""

from clawstack.agents import models as agents_models
from clawstack.audit import models as audit_models
from clawstack.auth import models as auth_models
from clawstack.chat import models as chat_models
from clawstack.database.base import Base
from clawstack.executions import models as executions_models
from clawstack.knowledge import models as knowledge_models
from clawstack.memory import models as memory_models
from clawstack.providers import models as providers_models
from clawstack.scheduling import models as scheduling_models

__all__ = [
    "Base",
    "agents_models",
    "audit_models",
    "auth_models",
    "chat_models",
    "executions_models",
    "knowledge_models",
    "memory_models",
    "providers_models",
    "scheduling_models",
]
