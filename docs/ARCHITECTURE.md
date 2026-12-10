# Griphens Nova architecture

The Windows startup script runs Vite and FastAPI on loopback. Vite forwards the browser’s same-origin API requests to FastAPI. FastAPI authenticates a SQLite-backed session, applies access rules and rate limits, and records ownership and audit metadata. Revisions protect a conversation turn from concurrent edits and knowledge-index changes.

```mermaid
flowchart LR
    UI[React and Vite] --> API[FastAPI]
    API --> DB[(SQLite)]
    API --> Agent[Nova agent]
    Agent --> Index[BM25 and multilingual E5]
    Agent --> Tools[Typed Python calculation tools]
    Agent --> Model[Gemini Flash or loopback llama.cpp]
    DB --> Index
    Agent --> API
```

## Request path

1. The browser opens one authenticated NDJSON stream per turn. Request policy, size, ownership and rate controls execute before retrieval.
2. The agent recognizes common calculation requests, cleans spelling for search, expands multilingual terms, separates multiple requests, and resolves follow-ups against prior user messages.
3. BM25 and E5 rank knowledge passages independently. Reciprocal rank fusion combines them. A field-and-entity reranker uses handbook metadata. An E5-only match can contribute without a keyword overlap requirement.
4. Validation data sets separate abstention thresholds for lexical and hybrid modes. The agent asks for context or reports when the corpus cannot support a reply. Model query rewriting can supply alternate searches but cannot add evidence.
5. Institution claims come from source excerpts or structured policy fields. Python Decimal evaluates allowed arithmetic. The cloud and local language models can rewrite queries, translate evidence, or respond to creative tasks. Translation is checked for amount preservation and, with E5, semantic similarity.
6. FastAPI emits verified answer chunks and typed evidence. It persists the conversation, calculations, model metadata and usage only when the stream completes. A disconnected client discards the pending turn. An in-progress provider call can continue briefly and remains within the concurrency limit.

## Data ownership and updates

The seed CSV is the reproducible source for the initial database. Knowledge changes and proposed training rows go through administrator approval. An approved knowledge update or rollback rebuilds the retrieval snapshot. Feedback and unsupported questions can inform proposals. Production retrieval indexes knowledge records only.

E5 uses prefixed queries and passages, attention-mask mean pooling, L2 normalization and cosine similarity. The CPU profile uses a metadata reranker. A neural cross-encoder and embedding fine-tuning were outside the measured laptop configuration.

Outside the fictional handbook, Nova handles calculations, creative tasks and general conversation. Unsupported factual requests require evidence in the configured corpus. Deployment beyond loopback needs HTTPS, a persistent rate-limit store for multiple workers, and platform-specific monitoring.

