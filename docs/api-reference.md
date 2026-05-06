# API Reference

All endpoints are served by `guesswhoservicepy`. The Next.js frontend (`guesswhoui`) proxies most requests through its BFF API routes.

## Global Middleware

All requests pass through (applied in this order):

- **`TimeoutMiddleware`** — 60-second timeout on all handlers
- **`RequestLoggingMiddleware`** — structured JSON request/response logging
- **`CORSMiddleware`** — `Access-Control-Allow-Origin: *`, methods: GET POST PUT DELETE OPTIONS

---

## Authentication

Protected session endpoints require a JWT in the `Authorization: Bearer <token>` header.

**JWT Claims:**
- `teamId` — the team's unique identifier
- `exp` — expiry timestamp (72 hours from login)

**Algorithm:** HMAC-SHA256 (`JWT_SECRET` environment variable)

Tokens are issued by `POST /client/auth/login`.

**Admin endpoints** use separate header-based API key authentication:
- **Chaos endpoints:** `X-Key-Id: <CHAOS_API_KEY>`
- **Debug endpoints:** `X-Debug-Key: <DEBUG_API_KEY>`

Both use `hmac.compare_digest` (constant-time) for comparison.

---

## Session Endpoints

### Start Session

```
POST /sessions/start
```

**Rate limit:** Token bucket — capacity 10, refill rate 1/s  
**Auth:** `Authorization: Bearer <token>` (JWT)  
**Headers:** `X-Team-Id: <teamId>` (required — must match JWT claim)

**Response `200`:**
```json
{
  "sessionId": "s_a1b2c3d4",
  "boardSize": 64,
  "traitsAvailable": 64,
  "guessLimit": 3
}
```

**Notes:**
- Maximum 2 concurrent active sessions per team; returns `429` if exceeded
- Board is retrieved separately via `GET /sessions/{id}/board`
- Awards milestone **M1** (First Steps, 1000 pts) on session start
- `stage` is determined at start from `teamData.solves` — Stage 2 activates at 48 total solves

**Error responses:**
- `403` — team ID in header does not match a registered team
- `429` — max concurrent sessions reached or rate limit exceeded
- `500` — session creation failed (transient)

---

### Get Board

```
GET /sessions/{sessionId}/board
```

**Auth:** `Authorization: Bearer <token>`  
**Rate limit:** None

**Response `200`:**
```json
{
  "sessionId": "s_a1b2c3d4",
  "board": [
    {
      "candidateId": "P01",
      "traits": { "hair_color": "brown", "has_beard": true }
    }
  ],
  "traitDefinitions": [
    { "traitKey": "hair_color", "type": "enum", "values": ["brown", "black", "blonde"] }
  ]
}
```

**Notes:**
- `candidateId` values are fake session-scoped IDs (`P01`–`P64`) — real IDs are never exposed
- Each candidate shows only its 20-trait subset; traits not in the subset are omitted
- After `/ask` calls, the board reflects revealed trait values for revealed traits
- `traitDefinitions` lists all trait types and valid enum values

**Error responses:**
- `404` — session not found

---

### Get Session Status

```
GET /sessions/{sessionId}/status
```

**Auth:** `Authorization: Bearer <token>`  
**Rate limit:** None

**Response `200`:**
```json
{
  "sessionId": "s_a1b2c3d4",
  "active": true,
  "questionsAsked": 3,
  "guessesRemaining": 3,
  "startTime": "2026-05-07T10:00:00Z",
  "elapsedSeconds": 142
}
```

---

### Get Questions

```
GET /sessions/{sessionId}/questions
```

Also available at `GET /questions` (no session context required).

**Auth:** None  
**Rate limit:** None

**Response `200`:**
```json
{
  "questions": [
    { "questionId": "T01", "traitKey": "hair_color", "type": "enum" }
  ]
}
```

**Notes:**
- Returns all 64 trait definitions
- `type` is one of `"boolean"`, `"enum"`, or `"numeric"`
- `values` and human-readable question text are intentionally omitted

---

### Ask Question

```
POST /sessions/{sessionId}/ask
```

**Rate limit:** Token bucket — capacity 60, refill rate 5/s  
**Auth:** `Authorization: Bearer <token>`

**Request body:**
```json
{
  "questionId": "T07",
  "value": "brown"
}
```

`value` is required for `enum` and `numeric` trait types; ignored for `boolean`.

**Response `200` — plain answer:**
```json
{
  "questionId": "T07",
  "traitKey": "hair_color",
  "encrypted": false,
  "answer": true
}
```

**Response `200` — encrypted answer:**
```json
{
  "questionId": "T07",
  "traitKey": "hair_color",
  "encrypted": true,
  "ciphertext": "a3f9c2d1...",
  "cipherType": "xor"
}
```

**Response `200` — blocked (Stage 1 only, 25% probability):**
```json
{
  "questionId": "T07",
  "traitKey": "hair_color",
  "blocked": true,
  "message": "This trait is classified. You are not permitted to know this value."
}
```

**Probability flow (after the first question):**

Stage 1:
```
Roll 1: Block? (25% chance → secrets.token_bytes(1)[0] < 64)
  YES → blocked response; question NOT recorded; does not count toward total
  NO  → record question; reveal trait on board
        Roll 2: Encrypt? (40% chance → secrets.token_bytes(1)[0] < 102)
          YES → encrypted response
          NO  → plain response
```

Stage 2:
```
No blocking. 40% encrypt roll only.
```

**Notes:**
- 50–200ms random jitter applied after service call, before response
- The **first question in a session is always exempt** from blocking and encryption
- Traits are revealed session-wide — all candidates share the same answer for a given trait
- Awards milestone **M2** (First Question, 1000 pts) on first ask
- Awards milestone **M3** (Getting Warmer, 1000 pts) on third ask
- Awards milestone **S3** (Chaos Survivor, 2000 pts) on successful ask during active chaos window
- Chaos may cause this endpoint to return errors (see [chaos-system.md](chaos-system.md))

**Error responses:**
- `400` — invalid `questionId`, or `value` required but missing
- `404` — session not found
- `409` — session already completed
- Various chaos error codes — see chaos documentation

---

### Submit Guess

```
POST /sessions/{sessionId}/guess
```

**Auth:** `Authorization: Bearer <token>`  
**Rate limit:** None

**Request body:**
```json
{
  "candidateId": "P12",
  "evidence": []
}
```

`candidateId` must be a fake ID from the board (e.g. `P01`–`P64`).

**Response `200` — correct guess (Stage 1 or unencrypted Stage 2):**
```json
{
  "correct": true,
  "questionsAsked": 5,
  "timeElapsed": 142,
  "score": 1750,
  "sessionEnded": true,
  "guessesRemaining": 3,
  "guessedCount": 1
}
```

**Response `200` — incorrect guess:**
```json
{
  "correct": false,
  "sessionEnded": false,
  "guessesRemaining": 2,
  "guessedCount": 1
}
```

**Response `200` — Stage 2 encrypted (50% probability):**
```json
{
  "pending": true,
  "encryptedCharacterId": "b7e2a1f3...",
  "cipher": "aes-128-gcm",
  "encoding": "hex",
  "hint": "Derive the Witness Key from your unencrypted trait answers using HKDF-SHA256 (salt=sessionId, info=\"guesswho-witness-v1\"), then decrypt to reveal the character ID"
}
```

**Notes:**
- Maximum 3 guesses per session; wrong guess: −200 pts applied immediately
- Correct guess awards **M4** (Got One!, 1000 pts)
- Correct guess in ≤3 questions awards **S1** (Sharp Shooter, 2000 pts)
- Fastest solve overall awards **S2** (Speed Demon, 2000 pts)
- When `pending: true`, the session stays open — resolve via `POST /sessions/{id}/decrypt`

**Error responses:**
- `400` — invalid or missing `candidateId`
- `404` — session not found or candidate not on board
- `409` — session completed or no guesses remaining

---

### Reveal Target

```
POST /sessions/{sessionId}/reveal
```

**Auth:** `Authorization: Bearer <token>`  
**Rate limit:** None

**Response `200`:**
```json
{
  "targetCandidate": "P34",
  "penalty": -500,
  "stats": {
    "timeSeconds": 142,
    "questionsAsked": 5,
    "failedRequests": 0
  }
}
```

**Notes:**
- Requires **≥5 questions asked** (waived if all guesses are already exhausted)
- Applies −500 pts penalty and marks session as completed
- Returns the fake candidate ID (`P34`), not the real character ID

**Error responses:**
- `409` — fewer than 5 questions asked (and session not yet completed)
- `404` — session not found

---

### Decode (Get Cipher Info)

```
POST /sessions/{sessionId}/decode
```

**Auth:** `Authorization: Bearer <token>`  
**Rate limit:** None

**Request body:**
```json
{
  "questionId": "T07",
  "encrypted": "a3f9c2d1..."
}
```

**Response `200` — Stage 1 (key included):**
```json
{
  "cipher": "xor",
  "key": "a1b2c3d4e5f6a7b8",
  "encoding": "hex",
  "hint": "XOR cipher; hex-decode the ciphertext, XOR with key bytes (cycling)"
}
```

**Response `200` — Stage 2 (key omitted):**
```json
{
  "cipher": "aes-128-gcm",
  "encoding": "hex",
  "hint": "AES-128-GCM; first 12 bytes of hex output are the nonce"
}
```

**Notes:**
- Awards milestone **M5** (Encrypted Answer Handled, 1000 pts) on first successful call
- In Stage 2 the `key` field is absent — derive it using the Witness Key mechanism

**Error responses:**
- `400` — `questionId` or `encrypted` missing, or question was not encrypted in this session
- `404` — session not found
- `500` — cipher info error

---

### Submit Decryption (Stage 2)

```
POST /sessions/{sessionId}/decrypt
```

**Auth:** `Authorization: Bearer <token>`  
**Headers:** `X-Team-Id: <teamId>` (required)

**Request body:**
```json
{
  "candidateId": "P34",
  "witnessKey": "a1b2c3d4e5f6a7b8a1b2c3d4e5f6a7b8a1b2c3d4e5f6a7b8a1b2c3d4e5f6a7b8"
}
```

`witnessKey` is the 64-char hex Witness Key derived from unencrypted trait answers. `candidateId` is the fake ID obtained by decrypting `encryptedCharacterId` from the guess response.

**Response `200` — correct decryption, underlying guess was correct:**
```json
{
  "correct": true,
  "score": 1850,
  "stats": { "timeSeconds": 142, "questionsAsked": 5, "failedRequests": 0 },
  "message": "Cipher Master! You decrypted the response and identified the character."
}
```

**Response `200` — correct decryption, underlying guess was wrong:**
```json
{
  "correct": false,
  "guessesRemaining": 2,
  "message": "Decryption accepted but your original guess was wrong. −200 penalty applied."
}
```

**Notes:**
- The server validates the Witness Key by re-deriving it from `session.unencryptedTraitAnswers`
- Awards milestone **SP1** (Cipher Master, 4000 pts) on correct decryption of a correct guess
- Wrong decryption attempts are not penalised — players may retry

**Error responses:**
- `400` — missing fields, not Stage 2, or no pending decryption

---

## Client Endpoints

### Sign Up

```
POST /client/auth/signup
```

**Auth:** None

**Request body:**
```json
{ "teamName": "string", "password": "string" }
```

**Response `201`:**
```json
{ "message": "Team created successfully" }
```

**Error responses:**
- `400` — missing fields
- `409` — team name already taken

---

### Login

```
POST /client/auth/login
```

**Auth:** None

**Request body:**
```json
{ "teamName": "string", "password": "string" }
```

**Response `200`:**
```json
{
  "token": "<jwt>",
  "team": { "id": "team-uuid", "name": "string", "color": "#a1b2c3" }
}
```

**Error responses:**
- `400` — missing fields
- `401` — invalid credentials

---

### Get Leaderboard

```
GET /client/game/leaderboard
```

**Auth:** None

**Response `200`:**
```json
{
  "entries": [
    {
      "teamId": "string",
      "score": 8500,
      "name": "string",
      "color": "#a1b2c3",
      "solves": 5,
      "fastestSolveMs": 45000
    }
  ]
}
```

---

### Get Master Board

```
GET /client/game/master-board
```

**Auth:** None

**Response `200`:**
```json
{
  "characters": [
    {
      "id": "C01",
      "imagePath": "/images/C01.png",
      "solvedByTeams": [
        { "teamId": "team-abc", "color": "#a1b2c3" }
      ]
    }
  ]
}
```

---

### Get Team Progress

```
GET /client/team/progress
```

**Auth:** `Authorization: Bearer <token>`

**Response `200`:**
```json
{
  "id": "team-uuid",
  "teamName": "string",
  "teamColor": "#a1b2c3",
  "challengeStartTime": "2026-05-07T10:00:00Z",
  "totalSolves": 3,
  "solvedCharacters": ["C12", "C34"],
  "fastestSolve": 45000,
  "totalScore": 8500,
  "completedMilestones": [
    { "id": "M1", "name": "First Steps", "score": 1000, "timeTaken": "" }
  ],
  "activeSessionId": "s_a1b2c3d4"
}
```

---

### Reset Team Progress

```
POST /client/team/reset
```

**Auth:** `Authorization: Bearer <token>`

**Response `200`:**
```json
{ "message": "Team progress reset successfully" }
```

**Notes:** Clears active session ID and solved character set. Does not reset score or milestones.

---

## Chaos Endpoints

Require `X-Key-Id: <CHAOS_API_KEY>`. Returns `503` if `CHAOS_API_KEY` is not configured; `401` if the key is wrong.

### Trigger Chaos

```
POST /chaos/trigger
```

**Request body:**
```json
{
  "enabled": true,
  "windowSeconds": 90,
  "intervalSeconds": 240
}
```

**Response `200`:**
```json
{
  "chaosEnabled": true,
  "message": "Chaos mode activated. Session APIs will experience intermittent failures during chaos windows.",
  "windowSeconds": 90,
  "intervalSeconds": 240
}
```

---

### Get Chaos Status

```
GET /chaos/status
```

**Response `200`:**
```json
{
  "chaosEnabled": true,
  "windowSeconds": 90,
  "intervalSeconds": 240
}
```

---

## Debug Endpoints

Require `X-Debug-Key: <DEBUG_API_KEY>`. Returns `503` if not configured; `401` if wrong.

### List All Teams

```
GET /debug/teams
```

Returns full state for every team including active session details.

---

### Get Team Detail

```
GET /debug/team/{teamId}
```

Returns full team hash + active session JSON.

---

### Delete Team

```
DELETE /debug/team/{teamId}
```

Deletes team data and all associated sessions.

---

### Flush All Data

```
POST /debug/flush
```

**Response `200`:**
```json
{ "status": "ok", "message": "All Redis data has been flushed. Ready for a fresh run." }
```

**Warning:** Calls `FLUSHALL` then re-seeds the masterboard hash. Destructive — dev/test only.

---

### Debug Decrypt

```
POST /debug/decrypt
```

**Request body:**
```json
{
  "ciphertext": "a3f9c2d1...",
  "cipherType": "xor",
  "keyHex": "a1b2c3d4e5f6a7b8"
}
```

**Response `200`:**
```json
{ "plaintext": "true", "cipherType": "xor" }
```

---

## Utility Endpoints

### Health Check

```
GET /health
```

**Response `200`:** `{ "status": "healthy" }`

---

### API Info

```
GET /
```

**Response `200`:** JSON map of all endpoint paths.
