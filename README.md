# ai-sales-agent

A planned Python assistant for inbound sales. The first demo will qualify leads in Brazilian Portuguese, answer product questions from approved documents and pass a concise summary to a salesperson. Start with a simulated inbox and CRM.

## Development

Use Python 3.12 and Make. Run `make setup` to create the local virtual environment and install pinned runtime and development dependencies. Repeat after dependency changes.

- `make format` fixes lint issues, sorts imports and formats Python files.
- `make check` runs Ruff lint and format checks, BasedPyright in standard mode and offline pytest tests. Python sockets are blocked by default.
- `make eval` explicitly runs pytest in `evals/` with sockets enabled. Review provider settings and costs before running live cases. Until the first evaluation is added, pytest reports no tests and exits unsuccessfully.

## Repository layout

- `requirements/` separates runtime dependencies from development tools.
- `docs/` holds application-specific documentation.

- `src/ai_sales_agent/` holds application code and integrations.
- `tests/` holds deterministic software checks with fake services.
- `evals/` holds synthetic conversations, retrieval examples and model evaluation procedures.
- `specs/` holds numbered Spec Kit features. Each vault-backed feature keeps its original brief and evidence alongside the spec.
- The [shared lifecycle guide](../agent-workflows/workflows/feature/README.md) and [template](../agent-workflows/workflows/feature/handoff-template.md) live in the sibling checkout.
- [Constitution](.specify/memory/constitution.md) sets engineering rules. Spec Kit manages the rest of `.specify/` and its Codex skills.

## Starting a feature

Keep a trusted checkout of agent-workflows beside this repository. The three feature links under `.agents/skills/` resolve there. The shared skills must also be available in the vault for vault-side invocation.

Use `$feature-draft` in the vault. After review and commit, `$feature-start` creates the spec and synchronizes the brief. Review before implementation. Use `$feature-closeout` to pause or verify, and `$feature-start` to resume. See [agent instructions](AGENTS.md).

Each numbered spec keeps a synchronized handoff.md and immutable source.json. Verification belongs in the closure section. Link separate reports only when useful. Never include client identifiers, private conversations or credentials.
