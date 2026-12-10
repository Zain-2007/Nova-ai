# Security design

Griphens Nova runs as a single-worker local demo with FastAPI bound to the loopback interface. The bundled SQLite database contains fictional knowledge and its version history. The running database also stores account records, session token hashes, conversations, user feedback, and audit events. Access to its filesystem is effectively administrative access.

| Area | Control |
| --- | --- |
| Account credentials | Argon2id password hashing. Login attempts are limited by source and account. Authentication failures use a common response. |
| Sessions | Cryptographically random 256-bit tokens. SQLite stores token digests. The browser cookie is HttpOnly, SameSite Strict, and restricted to `/api`. Sessions expire after twelve hours and logout revokes the current session. |
| Access control | API handlers check each conversation and feedback request against the current user's ID. Knowledge review, rollout, rollback, and operational telemetry require the administrator role. |
| Browser requests | Explicit host and origin allowlists, credentialed CORS only for configured origins, browser-origin checks for mutations, response cache restrictions, and hardening headers. |
| Request safety | Pydantic contracts, a 32 KiB streamed request cap, sanitized validation errors, and bounded rate-limiter state. |
| Database | Bound SQL parameters, foreign-key enforcement, transactional turn updates, and an optimistic conversation revision check for simultaneous edits. |
| Chat and documents | Chat text and retrieved records are untrusted data. Rules reject direct protected requests, and generation is limited to registered tools and public university evidence. The renderer escapes HTML and applies the Markdown library's URL policy. |
| Knowledge changes | Administrator proposal and explicit approval, a synthetic-data requirement, auditable revision history, index refresh, and rollback. Conversations and feedback do not change the index. |
| Output and telemetry | Chat exposes public evidence, verified answer text, and deterministic tool details. API errors omit raw input. Security events record an event type and optional user ID. Administrator gap and feedback views redact common email and token patterns. |

## Local controls and deployment limits

`NOVA_ALLOWED_HOSTS` and `NOVA_ORIGINS` are comma-separated allowlists. The default values cover the localhost and 127.0.0.1 frontend and backend ports. For HTTPS deployment, set `NOVA_SECURE_COOKIES=true` so the service sends Secure cookies and Strict-Transport-Security.

The Windows launcher protects the loopback model API with a random key for each run. It passes that key to the two backend processes via their environments. The frontend receives no model credentials.

Traffic limits use process-local state. Thresholds include a 180-request per client address per minute gate, 30 chat requests per user per minute, and 12 authentication attempts per source and six per account in five minutes for each auth operation. Two model workers can run at a time. If a browser closes while a provider's synchronous request is running, the provider request may run to its timeout while the application drops the result.

Cloud routing sends the conversation context, question, and selected public evidence needed for the request to the configured provider. Keep credentials in environment variables for the backend. Offline routing avoids sending that content to the cloud. Users who add personal information to conversations may leave it in the local database and provider request. Administrators can read redacted knowledge gaps and feedback.

Prompt-injection detection is heuristic. Its rules and output verification reduce the attack surface, while the restricted tool interfaces and ownership checks remain the enforceable boundaries. The local verification covers role enforcement, ownership, authentication limits, cross-origin requests, body limits, and direct protected requests. Multi-worker rate limits, independent penetration testing, and general-purpose production hardening are outside the measured local scope.
