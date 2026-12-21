# Internal message contract

`POST /conversations/{id}/messages` calls the same synchronous intake service used by tests and future adapters. The service accepts a verified caller context, conversation UUID, message ID and text. HTTP-specific objects stay in the adapter.

## Request

The forwarding service must authenticate the customer and verify ownership against its trusted assignment before every call, including first use and retries. It supplies `Authorization: Bearer <service-token>` and `X-Customer-ID` from that verified assignment over TLS or a protected local tunnel. Never accept the owner from customer input. Require a nonempty opaque owner key. Authenticate before accessing records. No public ingress.

JSON body, with no extra fields, contains a nonblank opaque string message_id unique within this conversation and nonblank text. Preserve original text. Example synthetic request and a possible 200 result follow.

```json
{"message_id":"m1","text":"Preciso de 20 uniformes."}
```

```json
{
  "conversation_id":"00000000-0000-4000-8000-000000000001",
  "reply":"Qual é o seu nome?",
  "lead":{
    "name":null,"email":null,"phone":null,"city":null,
    "business_type":null,"product":"uniformes","intended_use":null,
    "deadline":null,"delivery_destination":null,
    "quantity":{"exact_count":20,"estimate":null,"minimum_answer":null,"threshold":null}
  },
  "missing_fields":["name","phone","city"],
  "status":"collecting"
}
```

Return all shown keys. Fact values are strings or null. Counts and threshold are integers or null, minimum_answer is boolean or null. Missing fields are ordered field names. Status is collecting, product_choice, sales_offer, below_minimum_paused, awaiting_confirmation, confirmed or sales_requested. Only confirmed means ready. Reply is a Portuguese string or null for silence. Keep internal evidence, owner and operator records private.

## Ordering, retries and failures

1. Authenticate and validate. Acquire the conversation lock, check the verified owner, then look up the message ID. Return the original 200 body for any committed ID in that conversation, even with changed text or later state. IDs in other conversations are independent. The caller must use a new ID for new input and deliver each reply at most once. A replay is never permission to send again. Suppress pending deliveries during takeover.
2. For a new ID, process the next turn in lock acquisition order. Read current state and ordered history, apply [extraction](extraction.md) when allowed, then atomically commit the [records](../data-model.md) and response before returning. Never run external sales actions.
3. Use sanitized JSON errors with one code and no input echoes. Return 401 unauthorized for missing or invalid credentials, 403 forbidden for absent verified scope or owner mismatch, 422 invalid_request for malformed path or body, 502 invalid_extraction for unusable output and 503 unavailable for provider, lock or storage failure. No partial writes. Retry transient failures with the same ID. Resolve uncertain commits through replay. Disable request body, secret, path identifier and provider payload logging.

Operator control is a separate internal service command requiring an authorized operator identity, conversation scope, event ID and takeover or resume action. Deny the forwarding credential alone. Serialize and audit it under the same lock. Customer text and extraction results cannot invoke it.
