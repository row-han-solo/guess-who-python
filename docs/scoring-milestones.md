# Scoring & Milestones

This document describes how points are calculated and how milestones are awarded in Guess Who: Identity Under Fire.

> **Implementation source:** `app/services/scoring.py` and `app/domain/milestone.py`. The formulas below match the code exactly.

---

## Score Calculation

Points are awarded on a **correct guess** (`POST /sessions/{id}/guess`). The total score for a solve is:

```
total = base + timeBonus + questionBonus − reliabilityPenalty
```

### Base Score

**1000 points** for every correct guess. Always applied regardless of time, questions, or penalties.

### Time Bonus

Rewards fast solves. Decreases linearly from 600 to 0 over 10 minutes:

```python
time_bonus = max(0, 600 - elapsed_seconds)
```

| Time Elapsed | Approximate Bonus |
|-------------|-------------------|
| 0s | 600 pts |
| 60s | 540 pts |
| 300s | 300 pts |
| 600s | 0 pts |
| > 600s | 0 pts |

### Question Bonus

Rewards solving with fewer questions. Decreases by 20 pts per question up to 15 questions, then applies a small additional penalty:

```python
bonus = 300 - (20 * questions_asked)    # positive for q ≤ 15
if bonus < 0:
    excess = questions_asked - 15
    question_bonus = -(5 * excess)      # small penalty for q > 15
else:
    question_bonus = bonus
```

| Questions Asked | Bonus |
|----------------|-------|
| 1 | 280 pts |
| 5 | 200 pts |
| 10 | 100 pts |
| 15 | 0 pts |
| 16 | −5 pts |
| 20 | −25 pts |

### Reliability Penalty

Penalises teams for chaos-induced failures that were not handled gracefully. Tracked per session:

```python
reliability_penalty = (5 * failed_requests) + (2 * timeouts) + (10 * unhandled_5xx)
```

| Failure type | Penalty per occurrence |
|-------------|----------------------|
| `failedRequests` | 5 pts |
| `timeouts` | 2 pts |
| `unhandled5xx` | 10 pts |

Teams that implement robust retry logic will have lower failure counts and smaller penalties.

---

## Score Adjustments (Applied Immediately)

These deductions are applied at the time of the event, not only on correct solves:

| Event | Adjustment |
|-------|-----------|
| Wrong guess (`POST /sessions/{id}/guess`) | −200 pts |
| Reveal target (`POST /sessions/{id}/reveal`) | −500 pts |
| Wrong guess via Stage 2 decrypt | −200 pts |

---

## Milestones

Milestones are one-time bonus awards. Each milestone is awarded **at most once per team** (idempotent via Lua script — duplicate awards are silently ignored). Bonus points are added to the team's total score atomically when earned.

Teams do not claim milestones manually — the service awards them automatically.

### Core Milestones (1000 pts each)

| ID | Name | Condition |
|----|------|-----------|
| M1 | First Steps | Start a session (`POST /sessions/start`) |
| M2 | First Question | Ask your first question in any session |
| M3 | Getting Warmer | Ask your third question in a session |
| M4 | Got One! | Submit a correct guess |
| M5 | Encrypted Answer Handled | First successful call to `POST /sessions/{id}/decode` |

### Stretch Milestones (2000 pts each)

| ID | Name | Condition |
|----|------|-----------|
| S1 | Sharp Shooter | Solve a character in 3 or fewer questions |
| S2 | Speed Demon | Achieve the single fastest solve time across all teams |
| S3 | Chaos Survivor | Successfully ask a question during an active chaos window |

### Special Milestones (4000 pts)

| ID | Name | Condition |
|----|------|-----------|
| SP1 | Cipher Master | Correctly decrypt an encrypted Stage 2 guess response using the Witness Key |

SP1 is awarded once per team upon a correct call to `POST /sessions/{id}/decrypt` where the underlying guess was correct.

### Milestone Behaviour

- All milestone awards are **fire-and-forget** — failures in milestone processing never block game flow
- Milestone IDs are stored as a comma-separated string in Redis (`team:<id>` hash, `milestones` field)
- The team progress endpoint (`GET /client/team/progress`) returns the list of earned milestone IDs with names and point values
- The Lua `award_milestone` script ensures atomicity: the milestone check, append, score increment, and leaderboard update all happen in a single atomic operation

---

## Leaderboard

The leaderboard ranks all teams by **total score** (descending), powered by a Redis sorted set (`leaderboard` key).

**Leaderboard entry fields:**

| Field | Description |
|-------|-------------|
| `teamId` | Team identifier |
| `name` | Team display name |
| `color` | Team colour (hex) |
| `solves` | Total correct guesses |
| `score` | Cumulative score (milestones, solves, penalties all included) |
| `fastestSolveMs` | Fastest single solve in milliseconds |

**Implementation:**
- Scores are stored in a Redis ZSET — `ZINCRBY leaderboard <delta> <teamId>` on every score change
- Fastest solve tracked with a conditional Lua script (only updates if new time is strictly faster than stored value)
- The leaderboard endpoint uses a single Redis pipeline for all team data (one round-trip)

---

## Atomic Score Updates

Score updates on correct solve are performed by the `update_team_stats` Lua script:

```lua
HINCRBY team:<teamId> score <delta>
HINCRBY team:<teamId> solves 1
SADD    team:<teamId>:solved_characters <characterId>
ZINCRBY leaderboard <delta> <teamId>
SADD    all_team_ids <teamId>
```

This ensures score, solve count, solved character tracking, leaderboard position, and masterboard are all updated in a single atomic operation with no race conditions.
