# Security

This document describes the security measures implemented in `guesswhoservicepy` to increase the difficulty of the game and protect the API.

---

## Authentication

### JWT Tokens

Teams authenticate using JWT (JSON Web Tokens) issued by `POST /client/auth/login`.

**Token structure:**
- `teamId` — unique team identifier
- `exp` — expiry timestamp (72 hours from issue)

**Configuration:** Algorithm: HMAC-SHA256, secret: `JWT_SECRET` environment variable

**Protected endpoints:**
- `GET /client/team/progress` — `Authorization: Bearer <token>`
- `POST /client/team/reset` — `Authorization: Bearer <token>`
- All `/sessions/*` endpoints — `Authorization: Bearer <token>`

**Implementation:** `app/middleware/auth.py` — FastAPI `Depends`-based dependency using `HTTPBearer` + `PyJWT`. Returns the `teamId` claim as a string; the router stores it and uses it for all session operations.

### Admin Endpoint Authentication

Chaos and debug endpoints use separate header-based API keys compared using `hmac.compare_digest` (constant-time, prevents timing attacks):

| Endpoint group | Header | Setting |
|---------------|--------|---------|
| `/chaos/*` | `X-Key-Id` | `CHAOS_API_KEY` |
| `/debug/*` | `X-Debug-Key` | `DEBUG_API_KEY` |

If the corresponding environment variable is not set, the endpoints return `503` (not configured). If the key is wrong, they return `401`.

---

## Password Security

Team passwords are stored as **bcrypt hashes** using `passlib[bcrypt]` with a cost factor of 14. Plain-text passwords are never stored or logged.

```python
_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=14)
hash = _pwd_context.hash(password)
ok   = _pwd_context.verify(password, hash)
```

---

## Rate Limiting

Token-bucket rate limiting (`app/middleware/rate_limit.py`) is applied to high-frequency endpoints. The rate limiter is per-team (authenticated) or per-IP (unauthenticated), using an `asyncio.Lock`-protected in-memory store.

| Endpoint | Capacity | Refill Rate |
|----------|----------|-------------|
| `POST /sessions/start` | 10 tokens | 1/second |
| `POST /sessions/{id}/ask` | 60 tokens | 5/second |

Exceeding the limit returns `429 Too Many Requests`. Rate limiting is enabled via `RATE_LIMIT_ENABLED=true`.

---

## Answer Encryption

To prevent teams from trivially reading trait answers, the service encrypts a proportion of responses.

### How It Works

1. At session creation, a **cryptographically random 32-byte key** is generated (`secrets.token_bytes(32)`) and stored in the session (`encryptKey`, hex-encoded)
2. A **cipher type** is randomly selected at session creation (seeded RNG from `os.urandom(8)`)
3. On `POST /sessions/{id}/ask`:
   - The **first question is never encrypted** (to allow teams to establish a baseline)
   - Subsequent questions have a **40% probability** of encryption (`secrets.token_bytes(1)[0] < 102`)
4. Encrypted responses contain `"ciphertext"` and `"cipherType"` — no key

### Cipher Details

| Cipher | Key Material | Output Format |
|--------|-------------|---------------|
| `caesar` | Shift = `key_bytes[0] % 25 + 1` | Plaintext (shifted letters) |
| `vigenere` | Keyword from `chr(ord("a") + b % 26)` for each byte | Plaintext (shifted letters) |
| `xor` | First 8 bytes of session key | Lowercase hex |
| `aes-128-gcm` | First 16 bytes of session key | Hex (12B nonce + ciphertext + 16B tag) |
| `aes-256-cbc` | Full 32-byte session key | Hex (16B IV + PKCS7-padded ciphertext) |

The cipher type is fixed for the duration of a session and is visible in the board response. All encryption uses the `cryptography` library (`>=43.0.0`).

### Key Management

- Keys are generated using `secrets.token_bytes(32)` (cryptographically secure)
- Keys are stored in the session JSON in Redis (24-hour TTL)
- Each session has a unique key — keys are never reused across sessions

---

## Fake Candidate IDs

Real character IDs (`C01`–`C64`) are never exposed to teams during a session. Each session assigns **fake IDs** to candidates using a deterministic mapping derived from the session seed.

- `candidateIdMap`: fakeID → realID (stored in session, never returned to players)
- `candidateIdMapRev`: realID → fakeID (stored in session)

When a team submits a guess with a fake ID, the service resolves it to the real ID internally. This prevents teams from correlating answers across sessions.

In Stage 2, encrypted guess responses also use the fake candidate ID as plaintext — never the real character ID.

---

## Timing Obfuscation

`POST /sessions/{id}/ask` adds a **random 50–200ms delay** using `asyncio.sleep(random.randint(50, 200) / 1000)` **after** the service call, before the response is sent. This prevents timing attacks that could be used to infer whether an answer is encrypted, blocked, or plain.

---

## Trait Subset Obfuscation

Each candidate is assigned a **random subset of 20 traits** (from the full 64) during board generation, using a seeded `random.Random` instance that advances across all 64 candidates. This means:

- Teams cannot ask all 64 questions for any given candidate
- Different sessions produce different trait subsets per candidate
- The `/questions` endpoint omits human-readable question text and valid enum values, returning only `questionId`, `traitKey`, and `type` — forcing teams to reason about traits without a complete enumeration

---

## Board Randomisation

Each session uses a **cryptographically random 64-bit seed** (`struct.unpack("<q", os.urandom(8))[0]`) to:

1. Shuffle the board (Fisher-Yates via `random.Random(seed).shuffle(candidates)`)
2. Select the target character (`random.Random(seed + 1000).choice(candidates)`)

This ensures the target cannot be predicted from the session ID and board order varies between sessions.

---

## Session Locking

Every mutating session operation (ask, guess, reveal, decrypt) acquires a **Redis-based distributed lock** (`SET session_lock:{sessionId} {token} NX EX 10`) before reading/modifying the session. The lock is released via a Lua conditional-DEL script. This prevents race conditions from concurrent requests on the same session.

---

## Concurrent Session Limit

Each team is limited to **2 concurrent active sessions**. Attempting to start a third returns `429`. This prevents teams from running many parallel sessions to increase solve rate.

---

## Guess Limit

Each session allows a maximum of **3 guesses**. Wrong guesses cost **−200 points** each. When all guesses are exhausted, the session ends without a solve. This prevents brute-force guessing of the 64-candidate board.

---

## Reveal Restriction

`POST /sessions/{id}/reveal` requires **at least 5 questions asked** before the target is revealed (waived if all guesses are exhausted). This prevents teams from immediately revealing the answer without engaging with the game mechanics.

---

## Witness Key Security (Stage 2)

The Stage 2 decryption key is derived via HKDF-SHA256 from the team's actual game history. Key properties:

- **Session-scoped:** HKDF salt = session ID — keys from different sessions are always different even with identical answers
- **History-dependent:** IKM is derived from unencrypted answers received live; not reconstructable without participating in the session
- **Large key space:** `aes-128-gcm` (2^128) and `aes-256-cbc` (2^256) resist brute force
- **Authenticated ciphers detect wrong keys:** `aes-128-gcm` tag verification means wrong keys produce an error, not garbage — no oracle needed

The server validates submitted Witness Keys using `hmac.compare_digest` before attempting decryption.

---

## Security Measures Summary

| Measure | Implementation |
|---------|---------------|
| JWT authentication | HMAC-SHA256 via `PyJWT`; validated on every protected request |
| Admin API key auth | `hmac.compare_digest` (constant-time); separate keys for chaos and debug |
| Password hashing | `passlib[bcrypt]` with cost factor 14 |
| Rate limiting | Token bucket; per-team or per-IP; `asyncio.Lock`-protected |
| Answer encryption | 40% of answers encrypted; 5 cipher types; random 32-byte key per session |
| Fake candidate IDs | Real IDs never exposed; per-session deterministic fake ID mapping |
| Timing jitter | 50–200ms random `asyncio.sleep` on `/ask` after service call |
| Trait subsets | 20 of 64 traits per candidate; seeded random; questions omit text/values |
| Board randomisation | Cryptographically random int64 seed per session |
| Session locking | Redis SET NX EX lock with Lua conditional-DEL release |
| Concurrent session limit | Max 2 per team; enforced at `POST /sessions/start` |
| Guess limit | Max 3 per session; −200 pts per wrong guess |
| Reveal restriction | Requires ≥5 questions (waived if guesses exhausted) |
| Witness Key | HKDF-SHA256 with session ID salt; authenticated cipher validation |
