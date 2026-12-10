# Griphens Nova API

FastAPI serves the API at `http://localhost:8000`. Interactive Swagger documentation is available at [/docs](http://localhost:8000/docs) and the machine-readable contract at [/openapi.json](http://localhost:8000/openapi.json).

## Authentication

Register with a name, email address, and password of 10–128 characters. Passwords are case-sensitive. Email addresses are case-insensitive. Registration and login set an HttpOnly session cookie with a twelve-hour lifetime. The browser client sends credentialed requests from the configured frontend origin. Keep the same hostname in the frontend and backend URLs.

| Method and path | Body | Success |
| --- | --- | --- |
| `POST /api/auth/register` | `email`, `name`, `password` | 201 with `user` |
| `POST /api/auth/login` | `email`, `password` | 200 with `user` |
| `GET /api/auth/me` | — | 200 with `user` |
| `POST /api/auth/logout` | — | 204 and session invalidation |

The `user` object contains `id`, `email`, `name`, and `role`. Roles are `student` and `admin`. Administrator provisioning runs from the project directory.

```powershell
.\.venv\Scripts\python.exe -m scripts.init_db --admin-email admin@example.test
```

The CLI prompts for a password. To promote a registered account, use `--promote-email` with its address, then sign in again.

## Conversations, knowledge, and models

| Method and path | Input | Response |
| --- | --- | --- |
| `GET /api/health` | Public | Service status and retrieval freshness |
| `GET /api/models` | Authenticated | Provider and retrieval status |
| `GET /api/knowledge` | `q`, `offset`, `limit` as query parameters | `records` and `total` |
| `GET /api/conversations` | Optional title search `q` and pagination | `conversations` |
| `POST /api/conversations` | Optional JSON `title` | 201 with `conversation` |
| `GET /api/conversations/{id}` | Conversation ID | `conversation` and `messages` |
| `DELETE /api/conversations/{id}` | Conversation ID | 204 |
| `POST /api/conversations/{id}/chat` | `message`, optional `replace_message_id` | Streamed NDJSON |
| `POST /api/messages/{id}/feedback` | `rating` of 1 or -1, optional `comment` | Submitted `rating` |

Chat accepts a message of up to 4,000 characters. Use a user message ID in `replace_message_id` to edit or regenerate a turn. On success, the replacement and removal of later turns happen in one transaction. To regenerate, send the original user text.

The assistant verifies the response before delivering it. The stream sends zero or more `delta` lines, then either a `done` line or an `error` line. The final message includes citations, tool evidence, model, answer status and generation time in milliseconds. Aborting the stream during reasoning or delivery cancels the pending turn before its commit. If a stop crosses the commit boundary, the saved turn is available in conversation history.

```jsonl
{"type":"delta","text":"A verified answer fragment."}
{"type":"done","message":{"id":2,"role":"assistant","content":"A verified answer fragment.","status":"answered","model":"Grounded knowledge","citations":[],"tools":[],"elapsed_ms":125}}
```

An HTTP error uses a JSON `detail` field. Common responses include 401 for a missing or expired session, 403 for an unauthorized role or origin, 404 for an unavailable or other user's resource, 413 for a body over 32 KiB, 422 for an invalid input, and 429 for a rate limit. An error after streaming starts arrives as `{"type":"error","detail":"..."}`.

## Administrator workflow

| Method and path | Input | Effect |
| --- | --- | --- |
| `GET /api/admin/overview` | — | Usage, security events, feedback, gaps, evaluations, and proposals |
| `POST /api/admin/proposals` | `kind` of `knowledge` or `training` and a `payload` object | Creates a pending proposal |
| `POST /api/admin/proposals/{id}/approve` | — | Applies reviewed knowledge or stores an approved training example |
| `POST /api/admin/proposals/{id}/reject` | — | Closes the pending proposal without applying it |
| `GET /api/admin/knowledge/{id}/versions` | Optional `limit` and `offset` | Lists knowledge history |
| `POST /api/admin/knowledge/{id}/rollback` | `version` | Restores the selected content and records a new version |
| `POST /api/admin/reindex` | — | Refreshes the live retrieval index |

For a knowledge proposal, `payload` contains `id`, `category`, `subcategory`, `title`, `content`, `keywords`, `values` (a JSON object), `conditions`, `source`, `effective_date` (ISO date), and `synthetic: true`. For a training proposal, it contains `question` and `answer`. The training queue stores approved examples for future offline review.

Import the [Postman collection](Griphens_Nova.postman_collection.json), set its local variables, and run Register or Login to populate Postman's cookie jar. The conversation request stores the returned ID in the collection. Administrative requests require a separately provisioned administrator.
