# Application workflow

Read the constitution before planning. Resolve linked skills under .agents/skills through their physical paths. Use the sibling agent-workflows checkout for the shared template and lifecycle script.

- Use `$feature-draft` for new briefs and draft edits. Use `$feature-start` for committed drafts or explicit resumes. It coordinates `$speckit-specify` once. Keep routine fixes outside the lifecycle.
- Work in the existing numbered spec. Clarify, plan, generate tasks and analyze consistency before implementation.
- To change a spec, follow the [Spec Kit guide](https://github.com/github/spec-kit/blob/v1.5.1/docs/how-to/evolving-specs.md). Get my approval for behavior changes first.
- If converge finds a second problem with the same rule, propose a simpler rule in the spec instead of another task.
- Use `$feature-closeout` for pauses or delivery. Pause records reason, progress and next action. Delivery requires passing gates, evidence for each acceptance criterion and clean `$speckit-converge`. Record the summary in closure. Deployment is separate.
- This app opts into the lifecycle script updating only the corresponding vault feature and its project link. Resolve the vault from local Git setting `feature.vault` or ~/dev/vault. Keep original requirements frozen after intake. Keep client and private data out of all tracked artifacts.
- At every transition including pause, show affected files and suggest lowercase Conventional Commits for each changed repository. Leave changes unstaged and stop for review. Never start the next stage on commit approval alone.

## Python checks

Use Python 3.12. Run `make setup` initially and after dependency changes. Pin direct dependencies in requirements/runtime.txt or requirements/dev.txt. Run `make format` and `make check` after Python changes. Keep routine tests independent of network access and credentials.

Run `make integration` after storage or migration changes. Use only `intake_test`, never another temporary database. Iterate on a new migration there, then apply it to the development database before closeout. Never edit a migration already applied to development or merged. Report any migration still pending on either database. See [database setup](docs/homeserver.md).

For AI changes, run relevant cases with `make eval` separately. Report checks skipped or blocked, regressions and whether integrations were simulated. Never count an empty suite as passing evidence.
