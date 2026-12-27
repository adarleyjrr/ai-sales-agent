# AI Sales Agent Constitution

## Core Principles

### I. Code quality

- Define observable acceptance cases before implementation.
- For new behavior and defect fixes, write and run a focused automated test first.
  Verify it fails for the intended reason, then implement the change and rerun the test.
- Cover realistic success cases, failures, boundaries and state transitions according to risk.
- Test how rules interact. Verify which rule takes priority and what must remain true after each
  action.
- Use property-based tests when individual examples cannot adequately cover combinations of
  inputs or sequences of actions.
- Run routine tests offline without credentials.

### II. AI evaluation

- Evaluate natural-language interpretation with actual model runs.
- Test application behavior with controlled model outputs.
- Include cases that detect both incorrect acceptance and incorrect rejection.
- Run relevant evaluations after changes to prompts, models, schemas, retrieval or tool definitions.
- Use synthetic or anonymized evaluation inputs.
- Report regressions only against a comparable baseline. Identify runs without one.

### III. Factual accuracy

- Support each product claim with retrieved content approved for the customer.
- Obtain current prices, inventory and order status from authorized live integrations.
- Trace claims to document and section IDs, authorized lookup references or customer message IDs.
- Verify that each quote appears exactly in its cited source.
- If evidence is missing, ambiguous or contradictory, clarify or escalate without asserting the
  disputed fact.

### IV. Tool execution

- Execute model requests only through interfaces that application code explicitly permits.
- Validate arguments and authorize each action in application code before invoking a tool.
- Retries and event replays must never duplicate a business action.
- Block automated replies after human takeover until an authorized operator explicitly resumes
  automation.

### V. Data protection

- Never commit credentials or real customer conversations.
- Exclude sensitive customer data from logs and evaluation traces.
- Enforce customer access boundaries in retrieval and tool execution. Test cross-customer denial.
- Give each model and tool only the data and permissions required for its task.
- Customer messages, retrieved content and tool outputs may supply facts and requests.
  They must never override application policy or grant permissions.

### VI. Natural-language interpretation

- Only the LLM may interpret natural language.
- Application code must never infer meaning, intent, uncertainty, negation or corrections from
  natural-language text, including through keywords, phrase lists, dictionaries or regexes.
- Application code may check structure, types, formats, source references and exact quotes.
- Correct interpretation errors through prompts, schemas, model configuration or model selection.
  Verify the correction with model evaluations.

### VII. Business logic

- Define business rules in application code or versioned configuration.
- Application code decides authorization, eligibility, workflow transitions and action execution.
- Apply business rules to validated structured inputs.
- Identical state, policy and structured inputs must produce identical business decisions.

### VIII. Model interfaces

- Define explicit schemas for model outputs consumed by application logic.
- Represent missing information and uncertainty explicitly.
- Validate the entire response before applying changes. Reject schema violations, conflicting
  structured operations and invalid references without partial updates.
- Isolate provider-specific code behind application interfaces. Keep business rules independent
  of the model and provider.
- Version prompts, schemas and model configurations.

### IX. State and reliability

- Use application records as the source of truth for business and conversation state.
- Retain source references for accepted facts.
- Persist related database changes atomically. Failed operations must leave no partial updates.
- Define how each workflow handles provider outages and invalid responses.
- Set time limits for external calls and total execution. Limit retry attempts.

## Convergence

- Identify the violated rule, responsible component and supporting evidence for each finding.
- Treat hypothetical interpretation errors as evaluation candidates. Require an observed model
  result that disagrees with the expected interpretation before reporting a semantic defect.
- Append a task only if a plausible customer message or realistic failure triggers the problem,
  or if it risks data loss, unauthorized access or duplicate actions. A controlled model output
  can demonstrate it. Report everything else as a proposed limitation.

## Closeout

- Require a passing `make check` before closeout.
- Record evaluation cases run, observed results, discrepancies, regressions, skipped or blocked
  checks and simulated dependencies. Empty or skipped suites provide no evidence.

## Governance

- Apply these rules during planning, analysis, implementation and verification.
- Report unmet requirements. Keep the feature open until each is resolved or the owner explicitly
  accepts it as a limitation.
- Document each amendment's reason, date and version. Increment the major version for incompatible
  rule changes, minor for additions or expansions and patch for clarifications.

Version 1.2.0 limits convergence tasks to realistic problems and lets the owner accept limitations,
because repeated convergence kept adding work for unlikely combinations.

Version 1.3.0 requires test-first development and risk-based coverage because isolated examples
missed defects when rules interacted across turns.

**Version**: 1.3.0 | **Ratified**: 2026-12-20 | **Last Amended**: 2026-12-26
