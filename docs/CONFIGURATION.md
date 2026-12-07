# Configuration

CLAWSTACK reads settings from three places, highest priority first:

1. Environment variables named `CLAWSTACK_<SECTION>__<KEY>`, for example
   `CLAWSTACK_SERVER__PORT=9000`. Optional; useful in containers.
2. A TOML file: the path given with `clawstack --config`, else `$CLAWSTACK_CONFIG`,
   else `./clawstack.toml` if it exists.
3. Built-in defaults. CLAWSTACK starts without any file.

No `.env` file is read. Secrets never go in the TOML file; see [Secrets](#secrets).

Unknown keys are rejected at startup with the offending path, so typos fail
loudly. Run `clawstack check-config` to print the effective configuration.

## Reference

```toml
[server]
host = "127.0.0.1"          # use 0.0.0.0 in containers
port = 8000
cors_origins = []           # only needed if the UI is served from another origin
# web_dist_path = "/app/web" # directory of the built web UI; served at / when set

[database]
url = "postgresql+psycopg://clawstack@localhost:5432/clawstack"
# password_secret = "postgres_password"  # secret holding the password, merged into url
pool_size = 10
echo = false                # log SQL statements

[auth]
session_ttl_hours = 168
allow_registration = false  # let anyone with access to the UI create a member account
secure_cookies = false      # set true when served over HTTPS
login_attempts_per_minute = 10   # per client IP, per process

[agents]
max_concurrent_runs = 5     # per worker process
max_queued_runs_per_user = 20
default_timeout_seconds = 300
max_timeout_seconds = 3600  # ceiling for an agent's timeout_seconds
default_max_iterations = 10
max_iterations_limit = 50   # ceiling for an agent's max_iterations

[worker]
embedded = true             # run the worker inside the API process
poll_interval_seconds = 2.0 # fallback when a queue notification is missed
lease_seconds = 60          # a run whose worker stops renewing this is marked worker_lost

[storage]
path = "./data"             # agent workspaces and locally generated secrets

[secrets]
directories = ["/run/secrets"]
keyring = false             # needs the keyring extra: pip install "clawstack[keyring]"

[logging]
level = "INFO"              # DEBUG, INFO, WARNING, ERROR
format = "text"             # text for terminals, json for log collectors

[tools]
workspace_max_file_bytes = 5000000

[tools.http]
timeout_seconds = 15
max_response_bytes = 1000000
allow_private_networks = false   # never enable on a shared or internet-facing host

[knowledge]
max_upload_bytes = 20000000      # per document
max_document_chars = 5000000     # extracted text above this fails the document
max_chunks_per_document = 5000
embed_batch_size = 32            # texts per embeddings request
ingestion_concurrency = 2        # documents one worker ingests at a time

[scheduling]
min_interval_seconds = 60
max_schedules_per_user = 50
disable_after_failures = 5       # consecutive runs that fail to start
webhook_max_payload_bytes = 65536

[providers]
default = "ollama"          # optional; must name an entry below

[providers.ollama]
kind = "ollama"             # ollama | openai_compatible | anthropic | scripted
base_url = "http://localhost:11434"
enabled = true

[providers.openai]
kind = "openai_compatible"
base_url = "https://api.openai.com/v1"
api_key_secret = "openai_api_key"
```

### Providers in the file versus the UI

Providers can be added by administrators in the UI or declared in the file.
File entries are synced at every start and are read-only in the UI, except for
pricing. Removing an entry from the file disables the provider instead of
deleting it, so agents that used it keep their history.

## Secrets

Secrets are looked up by name. For a secret called `openai_api_key`:

1. Environment variable `CLAWSTACK_SECRET_OPENAI_API_KEY`.
2. File `<storage.path>/secrets/openai_api_key`.
3. File `openai_api_key` in each of `secrets.directories` (Docker and Kubernetes
   mount secrets at `/run/secrets`).
4. The OS keyring, service `clawstack`, if `secrets.keyring = true`.

Names may contain lowercase letters, digits, `_`, `-` and `.`.

| Secret | Used for |
| --- | --- |
| `encryption_key` | Encrypts provider API keys stored in the database. Generated in `<storage.path>/secrets` on first start if missing. **Back it up**: without it, stored keys cannot be decrypted and must be re-entered. |
| any name in `database.password_secret` | Database password |
| any name in `providers.<name>.api_key_secret` | That provider's API key |

API keys entered in the UI are encrypted with `encryption_key` and never
returned by the API. Secrets and credential-looking strings are redacted from
logs, audit records and provider error messages.

### Production secret managers

Use your platform's mechanism to place secrets as files (Kubernetes secrets,
Docker secrets, Vault Agent templates, AWS/GCP secret CSI drivers) in one of
`secrets.directories`, or inject them as `CLAWSTACK_SECRET_*` variables. There is
no direct integration with a specific vendor's API.

## Docker Compose

`deployments/docker/clawstack.toml` is mounted into the containers.
`scripts/init-docker-secrets.sh` writes `postgres_password` and `encryption_key`
to `deployments/docker/secrets/`, which Compose passes as Docker secrets. That
directory is ignored by git.
