# System Architecture

## Overview

Guess Who: Identity Under Fire is a competitive team-based game where teams race to identify a hidden character from a board of 64 anonymised candidates by asking trait-based questions. The system is composed of two services and a shared Redis instance.

```
┌────────────────────────────────────────────────────────────┐
│                        Browser                             │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐  │
│  │  Home Page   │  │  Team Page   │  │  Auth Pages      │  │
│  │ (master board│  │ (team board, │  │ (login/signup)   │  │
│  │  leaderboard)│  │  milestones) │  │                  │  │
│  └──────┬───────┘  └──────┬───────┘  └────────┬─────────┘  │
└─────────┼─────────────────┼───────────────────┼────────────┘
          │                 │                   │
          ▼                 ▼                   ▼
┌─────────────────────────────────────────────────────────────┐
│                   guesswhoui (Next.js)                      │
│                                                             │
│  BFF API Routes:                                            │
│  /api/auth/login      /api/auth/signup                      │
│  /api/game/leaderboard  /api/game/master-board              │
│  /api/team/progress   /api/team/reset                       │
│  /api/events (SSE — connects directly to Redis pub/sub)     │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTP
                           ▼
┌─────────────────────────────────────────────────────────────┐
│              guesswhoservicepy (Python / FastAPI)           │
│                                                             │
│  Session API:    /sessions/*                                │
│  Client API:     /client/*                                  │
│  Chaos API:      /chaos/*                                   │
│  Debug API:      /debug/*                                   │
└──────────────────────────┬──────────────────────────────────┘
                           │
                           ▼
                    ┌─────────────┐
                    │    Redis    │
                    │             │
                    │  Sessions   │
                    │  Teams      │
                    │  Leaderboard│
                    │  Pub/Sub    │
                    └─────────────┘
```

## Components

### guesswhoservicepy (Python Backend)

The Python service is the authoritative game engine. It manages all game state, enforces rules, and persists data to Redis. Built with **FastAPI** + **uvicorn**, fully async using `asyncio`.

**Package layout:**

| Package | Responsibility |
|---------|---------------|
| `app/routers/` | HTTP request parsing, response shaping (5 FastAPI routers) |
| `app/services/` | Business logic — session, scoring, chaos, encryption, milestones, catalog |
| `app/domain/` | Pure Pydantic v2 data models — no I/O, no side effects |
| `app/store/` | Redis data access layer with Lua scripts for atomic operations |
| `app/middleware/` | JWT `Depends`, token-bucket rate limiter, request logging middleware |
| `app/config.py` | `pydantic-settings` `Settings` class + `@lru_cache` singleton |
| `app/exceptions.py` | Typed exception hierarchy + `http_error_for()` mapper |
| `app/dependencies.py` | FastAPI `Depends()` providers wired from `app.state` |
| `app/main.py` | App factory, `lifespan` context manager, middleware stack registration |

**Service dependency graph:**

```
SessionService
├── CharacterCatalog  (loads characters.json at startup, sorted deterministically)
├── TraitCatalog      (64 hardcoded trait definitions, loaded at startup)
├── board_svc         (shuffles characters with seeded random.Random)
├── scoring_svc       (calculates score from time/questions/reliability)
├── MilestoneService  (awards milestone bonuses atomically via Lua)
├── ChaosService      (injects failures based on chaos window)
├── enc_svc           (encrypts/decrypts: caesar, vigenere, xor, aes-128-gcm, aes-256-cbc)
└── RedisStore        (all Redis ops + session_lock asynccontextmanager)
```

### guesswhoui (Next.js Frontend)

The Next.js app serves as both the UI and a Backend-for-Frontend (BFF). Its API routes proxy requests to the game backend, adding authentication headers from server-side cookies. The SSE route connects **directly to Redis pub/sub** — it does not pass through the game service.

**Pages:**

| Route | Auth | Description |
|-------|------|-------------|
| `/` | Public | Master board (all 64 characters) + live leaderboard |
| `/auth/login` | Public | Team login form |
| `/auth/signup` | Public | Team registration form |
| `/team` | Required | Team dashboard: metrics, milestones, team board |

### Redis

Redis serves dual roles: persistent data store and pub/sub message bus.

- **Data store:** Teams, sessions (24h TTL), leaderboard sorted set, masterboard hash + sets, solved character tracking
- **Pub/Sub:** `game_updates` channel carries `{"teamId":"...","characterId":"..."}` on every correct solve. Next.js SSE route subscribes and streams events to browsers in real-time.

---

## Data Flow

### Game Session Flow

```
Team → POST /client/auth/login
     ← JWT token + team info

Team → POST /sessions/start  (X-Team-Id + Authorization headers)
     ← sessionId, boardSize (64), traitsAvailable, guessLimit

Team → GET /sessions/{id}/board
     ← 64 candidates with fake IDs (P01..P64), each with their 20-trait subset

Team → GET /sessions/{id}/questions
     ← list of {questionId, traitKey, type}

Team → POST /sessions/{id}/ask  {questionId: "T07", value: "brown"}
     ← plain answer, encrypted answer, or blocked
        (50–200ms random jitter added; first question exempt from all rolls)

Team → POST /sessions/{id}/guess  {candidateId: "P12"}
     ← correct:   full score breakdown
        incorrect: guessesRemaining decremented
        Stage 2 encrypted: pending decryption challenge
        (max 3 guesses; wrong guess = −200 pts)

     OR

Team → POST /sessions/{id}/reveal  (requires ≥5 questions)
     ← targetCandidate fake ID + stats
        (−500 pts penalty)
```

### Real-Time Update Flow

```
Correct solve → guesswhoservicepy publishes to Redis "game_updates"
Next.js /api/events SSE route → streams event to all connected browsers
Browser → revalidates leaderboard, master board, and team progress via SWR
```

---

## Domain Model

### Session

Core game state, persisted as JSON in Redis. All fields use camelCase aliases (`alias_generator=to_camel`) so the Redis schema is identical to the Go original. The `seed` field is excluded from serialisation (`Field(exclude=True)`).

| Field | Type | Description |
|-------|------|-------------|
| `sessionId` | `str` | Session identifier |
| `teamId` | `str` | Owning team |
| `createdAt` | `datetime` | Used for time bonus calculation |
| `completed` | `bool` | Whether session has ended |
| `guessesRemaining` | `int` | Starts at 3 |
| `candidates` | `list[Candidate]` | All 64 characters (shuffled) |
| `targetCandidate` | `Candidate \| None` | The hidden target |
| `candidateIdMap` | `dict[str, str]` | fakeID → realID |
| `candidateIdMapRev` | `dict[str, str]` | realID → fakeID |
| `candidateTraitSubsets` | `dict[str, list[str]]` | Per-candidate 20-trait subset |
| `revealedTraits` | `list[str]` | Trait keys revealed session-wide |
| `questionsAsked` | `list[str]` | Ordered question IDs |
| `encryptKey` | `str` | 32-byte random key, hex-encoded (64 chars) |
| `encryptCipher` | `str` | Selected cipher for this session |
| `encryptedQuestions` | `dict[str, bool]` | Which question IDs had encrypted answers |
| `unencryptedTraitAnswers` | `dict[str, str]` | `{traitKey: answer}` for plain answers (Witness Key input) |
| `chaosProfile` | `ChaosProfile` | Active chaos window configuration |
| `failedRequests` | `int` | Chaos-induced failures (score penalty) |
| `timeouts` | `int` | Chaos-induced timeouts (score penalty) |
| `unhandled5xx` | `int` | Chaos-induced 5xx errors (score penalty) |
| `stage` | `int` | `1` or `2` (set at session start from team solve count) |
| `pendingDecryption` | `bool` | Stage 2: encrypted guess response awaiting resolution |
| `pendingGuessCorrect` | `bool` | Whether the pending guess was correct |
| `pendingEncryptedResponse` | `str` | The encrypted character ID sent to the player |

### Candidate

| Field | Type | Description |
|-------|------|-------------|
| `candidateId` | `str` | `C01`–`C64` (real ID, never sent to players) |
| `displayName` | `str` | Always empty (anonymised) |
| `imagePath` | `str` | `/images/C{nn}.png` |
| `traits` | `dict[str, Any]` | All 64 trait values |

### TraitDefinition

| Field | Type | Description |
|-------|------|-------------|
| `questionId` | `str` | `T01`–`T64` |
| `traitKey` | `str` | e.g. `"hair_color"` |
| `type` | `TraitType` | `"boolean"`, `"enum"`, or `"numeric"` |
| `values` | `list[str] \| None` | Valid values for enum/numeric traits |

### ScoreBreakdown

| Field | Description |
|-------|-------------|
| `base` | 1000 for every correct guess |
| `timeBonus` | `max(0, 600 − elapsed_seconds)` — linear decay, zero after 10 minutes |
| `questionBonus` | `300 − 20 × q` until q = 15; `−5 × (q − 15)` penalty for q > 15 |
| `reliabilityPenalty` | `5 × failed + 2 × timeouts + 10 × unhandled5xx` |
| `total` | `base + timeBonus + questionBonus − reliabilityPenalty` |

### Milestone

String enum. Values and points:

| ID | Points | Category |
|----|--------|----------|
| `M1`–`M5` | 1000 each | Core |
| `S1`–`S3` | 2000 each | Stretch |
| `SP1` | 4000 | Special (Stage 2 only) |

---

## Redis Schema

Identical to the Go service — same key names, same data types, same TTLs.

| Key Pattern | Type | TTL | Contents |
|-------------|------|-----|----------|
| `team:<teamId>` | HASH | None | `name`, `password_hash`, `registered_at`, `color`, `score`, `solves`, `fastest_solve_ns`, `milestones` (comma-separated), `active_session_id` |
| `team:<teamId>:solved_characters` | SET | None | Character IDs solved by this team |
| `session:<sessionId>` | STRING | 24h | JSON-encoded `Session` |
| `session_lock:<sessionId>` | STRING | 10s | Token held by the current request holder |
| `leaderboard` | ZSET | None | member=teamId, score=total score |
| `masterboard` | HASH | None | field=characterId, value=JSON array of teamIds |
| `masterboard:<charId>` | SET | None | Set of teamIds that solved this character |
| `team_names_to_ids` | HASH | None | teamName → teamId |
| `all_team_ids` | SET | None | All registered team IDs |

### Atomic Lua Scripts

Four Lua scripts handle operations that must be atomic (`RedisStore.__init__` registers them via `client.register_script()`):

1. **`update_team_stats`** — `HINCRBY` score + solves, `SADD` solved chars, `ZINCRBY` leaderboard, `SADD` masterboard set
2. **`update_fastest_solve`** — conditional `HSET fastest_solve_ns` (only if new time is strictly faster)
3. **`award_milestone`** — idempotent milestone append to comma-separated list + score increment + leaderboard update
4. **`release_session_lock`** — conditional `DEL` (only if the stored token matches the caller's token)

### Session Locking

`session_lock` in `app/store/redis.py` is an `asynccontextmanager` that acquires a 10-second SET NX EX lock before any mutating session operation and releases it on exit using the Lua conditional-DEL script. This replaces Go's `defer store.ReleaseSessionLock(...)`.

```python
async with session_lock(store, session_id):
    session = await store.read_session(session_id)
    # mutate session ...
    await store.write_session(session)
```
