# Chaos System

The chaos system injects controlled failures into the game to simulate unreliable infrastructure. Teams must handle these failures gracefully in their automation, and doing so during a chaos window awards bonus points.

---

## Overview

When chaos is active, `POST /sessions/{id}/ask` may return error responses instead of trait answers. Teams that successfully ask a question during a chaos window earn the **S3 milestone** (Chaos Survivor, 2000 pts).

The chaos system tracks failures per session:
- `failedRequests` — requests that returned a chaos error response
- `timeouts` — requests that timed out
- `unhandled5xx` — requests that returned an unhandled 5xx

These counters feed into the **reliability penalty** in the scoring system (see [scoring-milestones.md](scoring-milestones.md)).

---

## How It Works

The `ChaosService` (in `app/services/chaos.py`) maintains in-memory state (enabled flag, window config) and an `asyncio.Lock` for thread-safe RNG access.

**Chaos window check** (per `POST /sessions/{id}/ask` call):

```python
elapsed = (now - session.created_at).total_seconds()
position = int(elapsed) % interval_seconds
in_window = position < window_seconds
```

If the session is within a chaos window, there is a **60% probability** of failure:

```python
should_fail = rng.random() < 0.6
```

If the call should fail, a chaos error is selected from a weighted distribution:

| Error | Weight | Status | Error Code |
|-------|--------|--------|------------|
| Service unavailable | 35% | 503 | `service_unavailable` |
| Rate limited | 25% | 429 | `rate_limited` |
| Internal error | 25% | 500 | `internal_server_error` |
| Request timeout | 15% | 408 | `request_timeout` |

Each error includes a `retryAfterMs` value (500–3000ms random).

---

## Triggering Chaos

Chaos is controlled via the admin API using the `X-Key-Id` header.

**Enable chaos:**
```
POST /chaos/trigger
X-Key-Id: <CHAOS_API_KEY>

{
  "enabled": true,
  "windowSeconds": 90,
  "intervalSeconds": 240
}
```

**Parameters:**
- `enabled` — `true` to activate, `false` to deactivate
- `windowSeconds` — how long each chaos window lasts (optional; 0 = keep current)
- `intervalSeconds` — how often chaos windows occur (optional; 0 = keep current)

**Disable chaos:**
```
POST /chaos/trigger
X-Key-Id: <CHAOS_API_KEY>

{ "enabled": false }
```

**Check status:**
```
GET /chaos/status
X-Key-Id: <CHAOS_API_KEY>
```

Response:
```json
{
  "chaosEnabled": true,
  "windowSeconds": 90,
  "intervalSeconds": 240
}
```

---

## Chaos Error Responses

When chaos causes a failure on `POST /sessions/{id}/ask`, the response body uses the chaos service's error format:

**503 Service Unavailable:**
```json
{
  "error": "service_unavailable",
  "message": "Service temporarily unavailable. The server is experiencing intermittent issues. Retry after the suggested delay.",
  "retryAfterMs": 1234
}
```

**429 Rate Limited:**
```json
{
  "error": "rate_limited",
  "message": "Too many requests. The server is under heavy load. Back off and retry with exponential delay.",
  "retryAfterMs": 2500
}
```

Teams should implement retry logic with exponential backoff. Successfully retrying and getting a valid answer earns the **S3 milestone**.

---

## Effect on Scoring

Chaos-induced failures are tracked per session and applied as a **reliability penalty** to the final score:

```
reliability_penalty = (5 × failedRequests) + (2 × timeouts) + (10 × unhandled5xx)
```

Teams that handle chaos gracefully (retry successfully without excessive failures) will have smaller penalties.

---

## Milestone: S3 — Chaos Survivor

**Award:** 2000 pts  
**Condition:** Successfully complete a `POST /sessions/{id}/ask` call (receive a valid trait answer) while an active chaos window is in progress for the session.

This milestone is awarded **once per team** (idempotent). It rewards teams that implement robust retry logic and continue playing through chaos events.

---

## Configuration

| Environment Variable | Description | Default |
|---------------------|-------------|---------|
| `CHAOS_ENABLED` | Whether chaos starts enabled | `false` |
| `CHAOS_API_KEY` | Required to trigger/query chaos via API | — |
| `CHAOS_WINDOW_SECONDS` | Initial chaos window duration | `90` |
| `CHAOS_INTERVAL_SECONDS` | Initial chaos window interval | `240` |

---

## Implementation Notes

- Chaos state is held in-memory in `ChaosService` — not persisted to Redis. Restarting the service resets chaos to the startup configuration.
- Chaos affects **only** `POST /sessions/{id}/ask`
- The chaos profile (window/interval seconds) is stored in each `Session` object at start time (`ChaosProfile` field), allowing per-session reliability scoring even if the global config changes mid-game
- Chaos is designed to be triggered by event organisers during the game, not by participating teams
- The `asyncio.Lock` inside `ChaosService` protects the shared `random.Random` instance from concurrent access — no `threading.Lock` needed since the service is single-threaded async
