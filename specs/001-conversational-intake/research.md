# Phase 0 research — conversational intake

The [clarified specification](spec.md) governs behavior. The [handoff](handoff.md) supplies the stack, development workflow and seven evaluation cases. These decisions resolve the technical choices for the first slice.

## Dependency management

**Decision.** Keep exact direct pins in requirements/runtime.txt and requirements/dev.txt. Use [uv pip compile](https://docs.astral.sh/uv/pip/compile/) with both inputs, Python 3.12 and a universal resolution to produce a committed requirements/locked.txt. Make setup creates .venv with uv, checks the lock against the inputs and runs uv pip sync. Run tools with uv run --no-project using that environment. Preserve pytest-socket and the separate eval target.

**Rationale.** The existing pyproject.toml contains tool settings only. A compiled lock covers transitive dependencies while retaining the repository's two sources for direct pins. Pin FastAPI, Uvicorn, Pydantic v2, google-genai and psycopg[binary] at implementation. Include HTTPX for in-process HTTP tests.

**Alternatives.** Installing pins alone leaves transitive versions floating. Moving direct dependencies into project metadata for uv.lock would introduce another source of truth under current repository rules.

## Extraction and evidence

**Decision.** Use the [Google Gen AI SDK](https://googleapis.github.io/python-genai/) with an explicitly configured model supporting [structured JSON](https://ai.google.dev/gemini-api/docs/structured-output). Supply a shallow schema, then run strict [Pydantic validation](https://docs.pydantic.dev/latest/concepts/validators/) and contextual checks. Pass the current facts, pending prompt and recent exchanges from this conversation only. Treat all messages as data. Use synthetic inputs in development. Record model ID, latency, usage and discrepancy categories separately from conversation data.

**Rationale.** Schema conformance alone cannot distinguish an estimate from an exact count or authorize a handoff. Python owns evidence references, policy, decisions and Portuguese wording. Route every product knowledge question to the specified choice because this slice has no approved retrieval.

**Alternatives.** Free-form model replies could introduce claims. Provider-managed chat history would make restart, testing and switching providers harder.

## Authority and delivery

**Decision.** Authenticate a single trusted forwarding service with a provisioned bearer secret over a protected channel using a [FastAPI dependency](https://fastapi.tiangolo.com/tutorial/security/get-current-user/). The forwarder allocates conversation IDs, maintains authoritative ownership outside intake and verifies the authenticated customer on every attempt. Bind the verified opaque customer key on the first successful turn and check it again in storage. Exercise the forwarder contract with a test double. No public conversation creation or operator HTTP endpoint.

**Rationale.** Intake cannot verify an unseen customer's identity from text. The first binding depends on the caller's check. A retry returns a historical result, so the forwarder must deduplicate delivery and respect takeover before sending.

**Alternatives.** Trusting possession of a conversation ID would expose prior leads. A customer login service exceeds the internal interface.

## Atomic turns

**Decision.** Use psycopg 3 directly with a private PostgreSQL schema. Under READ COMMITTED, take a [transaction advisory lock](https://www.postgresql.org/docs/current/explicit-locking.html#ADVISORY-LOCKS) derived consistently from the conversation UUID before a separate ownership and replay query. All writers including operators use this lock. Hold it through bounded extraction and commit. Use [unique constraints](https://www.postgresql.org/docs/current/ddl-constraints.html) for turn and request identity.

**Rationale.** This serializes even concurrent first turns. Different conversations can progress independently. A hash collision only delays another turn. Bound lock wait, SDK timeout and retries to protect connections. Roll back on failure. After an uncertain commit, retry the same ID. A crashed uncommitted attempt may repeat extraction.

**Alternatives.** A row lock alone misses new conversations. Optimistic writes can duplicate model calls and require interpreting short answers again against changed history. Revisit connection occupancy before increasing concurrency.

## Home server

**Decision.** Follow the existing Supabase CLI 3.2.0 workflow with stable project ID ai-sales-agent, dedicated bridge ai-sales-agent-local and loopback-only published ports. Propose 54520–54524 for shadow database, API, database, Studio and mail respectively, subject to availability. Disable unused services and check all effective bindings. Sync only configuration and migrations. Tunnel PostgreSQL over SSH.

**Rationale.** A separate project and persistent volumes support real restart verification without touching another application. Server availability and free ports remain operational checks.

**Alternatives.** A shared database risks cross-project changes. Fake storage cannot demonstrate persistence or database locking. See the [CLI reference](https://supabase.com/docs/reference/cli/introduction) and [Docker bridge options](https://docs.docker.com/engine/network/drivers/bridge/).
