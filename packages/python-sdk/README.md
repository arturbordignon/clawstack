# clawstack-sdk

Python client for the CLAWSTACK REST API (`/api/v1`).

```python
from clawstack_sdk import Client

with Client("http://localhost:8000", token="cs_...") as client:
    provider = client.providers.list()[0]
    agent = client.agents.create(
        name="Calculator helper",
        provider_id=provider.id,
        model="llama3.2",
        instructions="Use the calculator for arithmetic.",
        tools=[{"name": "calculator"}],
    )
    execution = client.agents.run(agent.id, "What is 17 * 23?")
    for event in client.executions.stream(execution.id):
        if event.type == "delta":
            print(event.data["text"], end="", flush=True)
    print()
    print(client.executions.get(execution.id).status)
```

Create a token in the web UI (Settings, API tokens) or with `POST /api/v1/auth/tokens`.
