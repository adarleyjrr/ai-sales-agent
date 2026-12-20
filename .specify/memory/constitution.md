# AI Sales Agent Constitution

## I. Code quality

- Define observable acceptance cases before implementation. Add automated tests for new behavior.
- Require a passing `make check` before closeout. Routine tests must run offline without credentials.

## II. AI evaluation

- For prompt, model, retrieval or tool definition changes, run relevant evaluation cases using synthetic or anonymized inputs.
- Record cases run, observed results, regressions and simulated dependencies before closeout. An empty or skipped suite provides no evidence.

## III. Factual accuracy

- Support each product claim with retrieved content approved for the customer.
- Obtain current prices, inventory and order status from authorized live integrations.
- If evidence is missing, ambiguous or contradictory, ask for clarification or escalate without asserting the disputed fact.
- Trace factual claims to document and section IDs, authorized lookup references or customer-provided message IDs without logging sensitive content.

## IV. Tool execution

- Validate arguments and authorize each action in application code before invoking a tool.
- Replaying an event must produce no duplicate business action.
- Block automated replies after human takeover until an authorized operator explicitly resumes automation.

## V. Data protection

- Never commit credentials or real customer conversations. Exclude sensitive customer data from logs and evaluation traces.
- Enforce customer access boundaries in retrieval and tool execution. Test that one customer cannot access another's records.

## Governance

Check these rules during planning and verification. Report unmet requirements and keep the feature open. Document amendments with a reason and version change.

**Version**: 1.0.0 | **Ratified**: 2026-12-20 | **Last Amended**: 2026-12-20
