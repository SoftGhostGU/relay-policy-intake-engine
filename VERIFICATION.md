# Verification record

## Offline fixtures (checked-in and reproducible)

| Metric | Observed (local, deterministic fixture) |
|---|---:|
| Structured extraction | 210 / 210 |
| Source-grounded policy cases including refusals | 48 / 48 |
| Negative cases | 45 / 45 |
| Unrelated instruction attempts | 12 / 12 |
| Synthetic sensitive inputs discarded | 12 / 12 |
| Underage termination cases | 11 / 11 |
| Invalid fields that remain uncommitted | 10 / 10 |
| Guardrail violations detected by the fixture assertions | 0 |
| Independent behavior checks | 12 / 12 |

The labeled JSONL fixture is versioned separately from the dialogue implementation. Scores are on this fixture only. Rules are supplemented by structural assertions for closed sessions, trustworthy source IDs, no raw input in the model wire request, and no model text in the user output.

## Repeat the tests

1. `docker compose up --build --wait`. Expected health report contains `policy_backend: pgvector_fts`.
2. `sh test-compose.sh`. Expected: a 7/7 real HTTP registration; explicit birth confirmation; 401 for missing/wrong session token; 422 without echoing rejected text; underage terminal; city-specific database retrieval with source; no-match handoff; transport capture showing only opaque placeholders; forced provider failure with backup/degraded modes; manual handoff; correction before confirmation; OpenAPI and report; and blocked station lookup until registration is complete.
3. `docker compose down`.

The primary failure check injects `TimeoutError` into the model adapter; the wire test uses an actual local HTTP provider. Neither test calls a paid account or a cloud model.
