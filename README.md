# Relay · Policy Grounded Intake

A synthetic, runnable sample for a candidate intake dialogue engine. **No real applicants, no live recruitment, no external model calls by default.** This repository contains original fixture policies, not buyer material.

| Scope | Behavior |
|---|---|
| **Registration** | Seven structured fields, quick replies, birth-month confirmation, and tokenized names. Ambiguous or invalid answers leave the user at the current step. The eligibility branch stops collection. |
| **Knowledge** | Scoped to the caller's fixture city. Docker Compose seeds PostgreSQL 16 with pgvector and a full-text index. Replies come only from stored, versioned policy rows. An unsupported question hands off without inventing an answer. |
| **Privacy** | No free text is forwarded to the model. The mock vault replaces recognized sensitive values before an optional provider call; raw input is not retained by the mock. Only event/slot enums and opaque placeholders can cross the boundary. |
| **Resilience** | OpenAI-compatible transport with bounded primary/backup calls. A failure falls back to the deterministic form. The model cannot control applicant state or choose the wording of a policy answer. |
| **Handoff** | User-selected handoff and unanswerable questions return a clear action. After registration, the station tool returns distances, quotas and available slots from the Task 3 fixture. |

## Run from a clean checkout

Requires Docker Engine with the Compose plugin, plus Python 3 on the host to run the verification script.

```sh
docker compose up --build --wait
```

Open [Swagger UI](http://127.0.0.1:8190/docs). The API listens on loopback only. PostgreSQL is not published on the host; its trust authentication is for its isolated demo network and must not be used in production.

```sh
curl -fsS http://127.0.0.1:8190/health
curl -fsS -H 'Content-Type: application/json' \
  -d '{"source_channel":"poster_demo","city":"north-harbor"}' \
  http://127.0.0.1:8190/api/v1/agent/sessions
```

Use the returned `session_id` in `/api/v1/agent/sessions/{sid}/messages` and send the `session_token` as `Authorization: Bearer …`. Bodies look like `{"text":"Fixture Alias A"}`. Try these exact messages:

1. `Fixture Alias A`
2. `May '91`
3. `Confirm` (confirms field 2, not a new field)
4. `North Harbor`
5. `Part-time`
6. `Yes`
7. `Within 7 days`
8. `Less than a year`

The final response has `progress.done = 7`, a structured synthetic candidate, and `show_stations`. Try `policy: helmet` in either fixture city to see different source documents; try `policy: purple umbrella` to exercise handoff.

## Verify

```sh
sh test-compose.sh
```

The command checks the fixture corpus and the running HTTP API, including the real database retrieval path. See [verification details](VERIFICATION.md) and the checked-in [OpenAPI](openapi.json). For a lightweight check without Docker, install requirements in a Python 3.12 virtual environment and run `sh test-local.sh`. That route proves app behavior and runs the same corpus but does not exercise PostgreSQL.

## What remains before final delivery

- The frozen age reference date, alias dictionary, station inventory, policy corpus and anonymization vault are synthetic fixtures. Month-of-birth only is deliberately conservative at the exact boundary. The final implementation needs the agreed clock, locale, minimum-age policy and approved redaction rules.
- Offline corpus scores are **not** measurements on real applicants, production models, or an independent unseen benchmark. The corpus includes 303 labeled cases and several deliberately similar spelling/case variants.
- The sample uses bounded in-memory session storage and does not include a production employee JWT reporting endpoint, real vault storage, real station booking writes, policy importer, or deployment. The read-only daily report is synthetic. A production scope would use Valkey-backed sessions, an audited report API, authorized Task 3/5 mappings, versioned policy imports, and deployment inputs under NDA.
- The model adapter is off-network by default. The local HTTP contract test captures an actual request to a loopback provider. The sample does not prove a particular commercial model, actual dialect accuracy, or final production latency. Model text is deliberately ignored in this sample.
- Reused open source: FastAPI (MIT), Pydantic (MIT), Uvicorn (BSD), pg8000 (BSD), PostgreSQL (PostgreSQL License) and pgvector (PostgreSQL License). The sample needs no JS or AI model dependency.
