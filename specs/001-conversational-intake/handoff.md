---
id: f01
status: verified
---

# Conversational intake

## Description

A customer can describe an order in Brazilian Portuguese, answer follow-up questions and correct details across messages. The assistant collects contact and purchasing information, asks the customer to confirm a summary and prepares the conversation for sales.

> [!warning] Provisional business rules — confirm before a live pilot
> Use these configurable defaults for development, tests and demos. Confirm each rule with the customer before a live pilot.
>
> - [ ] Require name, phone, city and product, plus evidence that the order meets the minimum. Email, business type, intended use and deadline are optional.
> - [ ] Set the minimum order to 20 pieces.
> - [ ] Accept confirmation of at least 20 pieces without an exact count.
> - [ ] Below the minimum, explain the rule and offer to connect the customer with sales.
> - [ ] Allow two clarification attempts per ambiguous required field before escalation.

## Expected results

### Example conversation

> **Customer** — Oi, sou o André, tenho um restaurante em Campinas e preciso de 50 uniformes.
>
> **Assistant** — Oi, André! Os uniformes são para a equipe da cozinha, do salão ou para ambas?
>
> **Customer** — Pra cozinha. Na verdade, vou precisar de 60.

The first turn captures André, restaurant, Campinas, uniforms and 50 units. The assistant leaves intended use open until André answers. The next turn records kitchen use and replaces 50 with 60. The final summary shows 60, while the history retains both messages.

### Intake and qualification

- Collect name, email, phone, city, business type, product, quantity, intended use and deadline in any order. Ask one relevant question at a time about missing or ambiguous information. Interpret short answers in light of the previous question.
- Preserve unmentioned fields, set or replace supplied values, and clear explicitly withdrawn values from the current lead. Recalculate missing fields after every update.
- Check the order minimum in Python. If the exact quantity is unknown, ask “Nosso pedido mínimo é de {mínimo} peças. Você sabe se vai precisar de pelo menos essa quantidade?” Record whether the customer confirms the minimum separately from the exact count. Under the defaults, a yes satisfies the quantity requirement without inventing a count. Recheck eligibility after a correction or withdrawal.
- If the customer says the order is below the minimum, explain the minimum and offer sales assistance. Keep the lead unqualified. Record a handoff request only if the customer accepts.
- If a required value remains ambiguous after the configured number of clarification attempts for that field, flag it for sales and stop asking. Preserve the information already collected.
- For an unsupported product question, say “Ainda não tenho essa informação. Quer terminar o cadastro e levar essa dúvida para a equipe de vendas ou prefere falar com alguém agora?” Keep the question for sales and respect the choice.
- Missing optional details never delay confirmation or trigger escalation. When the required details are present and the minimum is met, show a summary for confirmation. Apply corrections and ask for confirmation again. Only a confirmed lead is complete and ready for the normal sales handoff.
- An immediate request for a person or unresolved ambiguity in a required value ends automated intake with a reason and partial summary. Keep this distinct from successful qualification. This slice records the handoff request. Later features handle product retrieval, CRM writes, live transfers and WhatsApp.

### First vertical slice

- Expose `POST /conversations/{id}/messages` in FastAPI. Accept a message and return the conversation ID, Brazilian Portuguese reply, current lead, missing fields and status. Keep message processing callable from a test, CLI or future webhook without FastAPI.
- Use Google Gemini through Google’s official Python SDK behind a small provider-independent extraction interface. Supply the current state and relevant history. Use Pydantic to define and validate structured extraction results before applying changes.
- Limit the model to extracting facts, corrections and customer intent. Python applies updates, checks qualification, selects the next action and renders context-aware Portuguese templates.
- Persist structured state and ordered customer and assistant messages in PostgreSQL through a dedicated local Supabase project on the home server. Conversations remain isolated by ID and survive application restarts.

```mermaid
flowchart TD
    A["FastAPI · POST /conversations/{id}/messages"] --> B["Python intake service"]
    B --> C["Load state and history by conversation ID"]
    DB[("Supabase · PostgreSQL")] --> C
    C --> D["Extraction interface"]
    D --> E["Gemini · official Python SDK"]
    E --> F["Pydantic validation"]
    F -->|Valid| G["Python applies updates and checks qualification"]
    G --> H["Select a Portuguese reply template"]
    H --> I["Save state and both messages"]
    I --> DB
    I --> J["Return reply, lead, missing fields and status"]
    E -->|Provider error| K["Report failure and preserve prior state"]
    F -->|Invalid| K
```

### Qualification settings

Define one Pydantic `QualificationPolicy` in Python. Use its settings for qualification, missing fields, clarification limits and reply templates. Changing a setting must take effect without editing prompts or business logic. Derive optional fields from the collected fields outside `required_fields`, with quantity governed separately.

| Setting | Default | Behavior |
| --- | --- | --- |
| `required_fields` | `["name", "phone", "city", "product"]` | Require these values before requesting final confirmation. |
| `minimum_quantity` | `20` | Accept an order at or above this number of pieces. |
| `require_exact_quantity` | `False` | If enabled, require an exact count even after minimum acknowledgment. |
| `below_minimum_action` | `"offer_sales"` | Explain the minimum and offer a conversation with sales. |
| `max_clarification_attempts` | `2` | Limit clarification questions for each ambiguous required field. |

### Development setup

- Replace the Makefile’s manual `venv` and `pip` setup with `uv` for environment management, dependency locking and command execution. Keep `make setup`, `make format`, `make check` and `make eval`.
- Create a separate Supabase development instance following the existing home server workflow. Document it in `docs/homeserver.md` in the application repo. Cover project-specific ports and a loopback-bound Docker network, configuration sync, startup and status, SSH tunneling, migrations and a persistence check after restart. Keep credentials out of the guide.

### Offline acceptance tests

Run pytest through `make check` with a fake extractor and fake storage, without network access or API keys.

- [ ] One message populates several fields.
- [ ] A follow-up asks only for missing information.
- [ ] A correction from 50 to 60 changes the lead and summary.
- [ ] A partial update preserves unrelated fields. Explicit withdrawal clears only the named field.
- [ ] Two conversation IDs never share state or history.
- [ ] A complete lead prompts for confirmation. Confirmation ends qualification questions.
- [ ] Provider failure or invalid extraction leaves prior state intact.
- [ ] An unknown quantity triggers the minimum question. A yes answer satisfies eligibility while leaving the exact count unknown.
- [ ] With the four required fields and minimum confirmed, proceed to the summary even if all optional fields are absent.
- [ ] An order of 20 meets the minimum. A correction to 19 revokes eligibility and prompts a sales offer without automatic transfer.
- [ ] Override the minimum to 30 and require an exact count. The question uses 30 and a yes alone no longer satisfies eligibility.
- [ ] Two unsuccessful clarification attempts trigger escalation without a third attempt.
- [ ] An unsupported product question offers both paths. Test continuing intake and requesting sales immediately.

### Live extraction evaluations

Run `make eval` separately against Gemini. Keep synthetic inputs, prior context and expected facts independent of the provider so future models can run the same cases. Report mismatches, unsupported assumptions, latency and usage for cost comparisons.

| Customer message | Expected result |
| --- | --- |
| Preciso de cinquenta uniformes | Extract 50 uniforms. |
| Uns 30 aventais pra cozinha | Capture approximately 30 kitchen aprons and preserve the uncertainty. |
| Sou de Campinas mas a entrega é em Santos | Keep Campinas as the customer city. Recognize Santos as the delivery destination. |
| Não são 50, são 15 | Replace the previous quantity of 50 with 15. |
| Ainda não sei quantas peças | Leave the exact quantity unknown. |
| Tenho um restaurante | Capture the business type and leave intended use unknown. |
| Meu nome é André, não Andréa | Correct the name to André. |

## Updates

<!-- updates:start -->
<!-- updates:end -->

## Closure

<!-- closure:start -->

- Date: 2026-12-26
- Outcome: Verified a Brazilian Portuguese intake prototype that collects and corrects order details, checks eligibility, requests confirmation and records sales requests in PostgreSQL. Business rules are provisional. No deployment or live sales transfer.
- Convergence: passed
- Verification: Clean convergence at 14d7e4b. All 271 offline tests passed with simulated extraction and storage. All five PostgreSQL tests passed over SSH with scripted extraction. Phase 14 development validation passed 25/25 live Gemini cases on gemini-3.5-flash-lite with intake-10.
- Limitations: The optional exact-count question can repeat indefinitely and is off by default. An unclear sales-offer reply can receive no response. The one-second integration lock wait can time out over SSH.
- Evidence: specs/001-conversational-intake/verification.md

### Lessons learned

1. Define rule priority, a state table, when each fact or approval expires, and field meanings before writing tasks. Analysis found four high-severity interaction problems despite 100% task coverage.
2. Keep the business rules readable. Test boundaries, invalid responses, timeouts and sequences of actions for duplicate requests and stale approvals.
3. Ask whether a finding has occurred and whether another question or a handoff would suffice. Limit convergence rounds by simplifying a spec rule on its second problem. Eight rounds added 48 tasks to the original 49.
4. Tests enforce the rules supplied to them. Review interactions, maybe run short real conversations early, and simplify rules first because tests cannot identify unnecessary complexity.

## Related reading

- [Shape Up, "Decide When to Stop"](https://basecamp.com/shapeup/3.5-chapter-14): cutting scope to fit the time you want to spend.
- [Pragmatic Engineer on evals](https://newsletter.pragmaticengineer.com/p/evals): fixing failures seen in real conversations, not imagined ones.

<!-- closure:end -->
