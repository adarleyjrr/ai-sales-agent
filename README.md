# ai-sales-agent

A planned Python assistant for inbound sales. The first demo will qualify leads in Brazilian Portuguese, answer product questions from approved documents and pass a concise summary to a salesperson. Start with a simulated inbox and CRM.

## Repository layout

- `src/ai_sales_agent/` holds application code and integrations.
- `tests/` holds deterministic software checks with fake services.
- `evals/` holds synthetic conversations, retrieval examples and model evaluation procedures.
- `specs/` holds numbered Spec Kit features. Each vault-backed feature keeps its original brief and evidence alongside the spec.
- [Handoff format](docs/handoff-template.md) explains the files created at intake and verification.
- [Constitution](.specify/memory/constitution.md) sets engineering rules. Spec Kit manages the rest of `.specify/` and its Codex skills.

## Starting a feature

Keep a trusted checkout of agent-workflows beside this repository. The two feature links under `.agents/skills/` resolve there. The shared skills must also be available in the vault for vault-side invocation.

From the vault, invoke `$feature-start` with a committed feature note. The project's main note supplies the local repository path. Review the spec before planning. See [agent instructions](AGENTS.md) for verification and closeout.
