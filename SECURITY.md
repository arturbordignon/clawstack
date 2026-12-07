# Security

## Reporting a vulnerability

Report vulnerabilities privately through
[GitHub security advisories](https://github.com/arturbordignon/clawstack/security/advisories/new).
Do not open a public issue. Include the version, how to reproduce, and the
impact you expect. You will get an acknowledgement within a few days. Fixes are
released as soon as they are ready and credited unless you prefer otherwise.

Only the latest release receives security fixes while the project is below 1.0.

## Threat model

CLAWSTACK runs language models that read untrusted content and can call tools.
The design assumes the model can be manipulated by anything it reads (prompt
injection) and limits what a manipulated model can do.

### What the server enforces

- **Tool permissions.** Only tools enabled on the agent are offered to the model,
  and the server rejects calls to any other tool. Permission checks never depend
  on model output or instructions.
- **Approvals.** Calls to tools marked as needing approval do not run until the
  owner approves them.
- **Limits.** Model calls, tool calls, tokens and active time are capped per run,
  with server-wide ceilings.
- **File access.** File tools resolve paths inside the agent's workspace
  directory and reject absolute paths, `..` and symlinks that lead outside.
- **Network access.** `http_fetch` only performs GET requests to domains on the
  agent's allowlist, refuses loopback, private, link-local and other non-public
  addresses, connects to the address it checked (no DNS rebinding), re-checks
  every redirect, and returns only text with a size cap. There is no shell or
  code execution tool.
- **Document ingestion.** Uploads are size-capped and parsed as hostile input:
  DOCX archives are checked for decompression bombs and XML with document type
  declarations is refused; PDFs are parsed by pypdf without executing scripts.
  URL ingestion uses the same SSRF protections as `http_fetch` (public addresses
  only, checked redirects). Retrieved passages are untrusted text and are
  labeled as such to the model.
- **Webhook triggers.** A webhook schedule's URL contains a random 256-bit token
  stored only as a hash. Calls are rate limited per token, bodies are capped, and
  the body reaches the agent as untrusted data. Anyone holding the URL can start
  runs, so treat it as a credential and rotate it if it leaks.
- **MCP endpoint.** `/mcp` requires an API token, refuses cross-site `Origin`
  headers and exposes only owner-scoped tools. Connected apps cannot decide
  approvals. Text returned by `search_knowledge` and `search_memory` is labeled as
  data for the calling model. A token given to an MCP client has the same access
  as the user's other API tokens; revoke it in Settings if the client is lost.
- **Tenant isolation.** Every query on user-owned data filters by owner. Other
  users' resources return 404.
- **Untrusted content.** The system prompt states that tool output is data, not
  instructions. This reduces, but does not prevent, prompt injection; the
  controls above are what limit its impact.

### Credentials and data

- Passwords are hashed with Argon2. Session and API tokens are random 256-bit
  values stored as SHA-256 hashes.
- Session cookies are HttpOnly and SameSite=Strict. State-changing requests
  authenticated by cookie also require a custom header, which blocks CSRF.
- Provider API keys are encrypted with Fernet using `encryption_key`, never
  returned by the API, and redacted from logs and error messages.
- Audit events record logins, account and token changes, provider changes,
  agent changes, cancellations and approval decisions.
- Login and setup attempts are rate limited per client IP, per process.

### Deployment responsibilities

- Serve CLAWSTACK over HTTPS and set `auth.secure_cookies = true`.
- Keep the default bind address (`127.0.0.1`) or put a reverse proxy in front.
  The setup page creates the administrator for whoever reaches it first, so
  complete setup before exposing an instance.
- Do not enable `tools.http.allow_private_networks` on shared hosts.
- Back up `encryption_key` and restrict access to the storage directory.
- Run the worker with the least privileges available; the Docker image runs as
  an unprivileged user.

### Known limitations

- Built-in tools run inside the worker process. Third-party tool code is not
  supported until out-of-process isolation exists.
- The rate limiter is per process; add proxy-level rate limiting for
  internet-facing deployments.
- An allowed domain can still receive data in a URL that a manipulated model
  builds. Keep allowlists narrow and require approval for `http_fetch` when an
  agent handles sensitive data.
