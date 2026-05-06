# Game Instructions

## Guess Who: Identity Under Fire

You are competing against other teams to identify hidden characters from a board of 64 anonymised candidates. Use the API to ask questions, narrow down the candidates, and make your guess — as fast as possible, with as few questions as possible.

---

## Getting Started

### 1. Register Your Team

```
POST /client/auth/signup
{
  "teamName": "your-team-name",
  "password": "your-password"
}
```

### 2. Log In

```
POST /client/auth/login
{
  "teamName": "your-team-name",
  "password": "your-password"
}
```

Save the `token` from the response — you'll need it in the `Authorization: Bearer <token>` header for protected endpoints. Also save your team's `id`.

---

## Playing the Game

### 3. Start a Session

```
POST /sessions/start
Authorization: Bearer <token>
X-Team-Id: <your-team-id>
```

You'll receive:
- `sessionId` — use this for all subsequent requests in this session
- `boardSize` — always 64
- `guessLimit` — always 3

> **Note:** You can have up to 2 active sessions at a time.

### 4. Get the Board

```
GET /sessions/{sessionId}/board
Authorization: Bearer <token>
```

Returns all 64 candidates, each with:
- A **fake ID** (e.g. `P01`, `P02`, …) — this is what you use when guessing
- A **20-trait subset** of the 64 available traits

### 5. Get the Available Questions

```
GET /sessions/{sessionId}/questions
```

Returns all 64 trait questions with their `questionId`, `traitKey`, and `type`. Use these to ask questions about the target character.

### 6. Ask Questions

```
POST /sessions/{sessionId}/ask
Authorization: Bearer <token>
{
  "questionId": "T07",
  "value": "brown"
}
```

`value` is required for `enum` and `numeric` trait types (e.g. "is their hair colour brown?"). For `boolean` traits, omit `value`.

**Plain answer:**
```json
{ "questionId": "T07", "traitKey": "hair_color", "encrypted": false, "answer": true }
```

**Encrypted answer:**
```json
{ "questionId": "T07", "traitKey": "hair_color", "encrypted": true, "ciphertext": "a3f9...", "cipherType": "xor" }
```

**Blocked answer (Stage 1 only):**
```json
{ "questionId": "T07", "traitKey": "hair_color", "blocked": true, "message": "This trait is classified." }
```

> **Tip:** The first question in a session is always a plain answer — never encrypted or blocked.

> **Tip:** Traits are session-wide. Once you ask a question, the answer applies to the target for the whole session.

### 7. Handle Encrypted Answers

When you receive `"encrypted": true`, use `POST /sessions/{sessionId}/decode` with the `questionId` to get the cipher details:

```
POST /sessions/{sessionId}/decode
Authorization: Bearer <token>
{
  "questionId": "T07",
  "encrypted": "a3f9..."
}
```

**Stage 1:** The response includes the `key` and `cipher` — use them to decrypt the answer.

**Stage 2 (48+ solves):** The response includes only the `cipher` algorithm, not the key. You must derive the Witness Key from your unencrypted answers (see below).

### 8. Make Your Guess

Once you've narrowed it down, submit your guess using the candidate's **fake ID**:

```
POST /sessions/{sessionId}/guess
Authorization: Bearer <token>
{
  "candidateId": "P12"
}
```

- **Correct:** You'll receive a score breakdown
- **Incorrect:** You lose one guess (you have 3 total). Each wrong guess costs **−200 points**
- **Stage 2 encrypted response:** You may receive a `"pending": true` response — see the Stage 2 section below

### 9. Reveal (Last Resort)

If you're stuck, you can reveal the target character — but only after asking **at least 5 questions**:

```
POST /sessions/{sessionId}/reveal
Authorization: Bearer <token>
```

This costs **−500 points** and ends the session.

---

## Stage 2: Cipher Master (Unlocks at 48 Solves)

Once your team has 48 total character solves, all new sessions enter Stage 2:

- **No blocking** — trait answers are never blocked
- **40% encryption** — same as Stage 1, but only using `xor`, `aes-128-gcm`, or `aes-256-cbc`
- **Encrypted guess responses** — 50% of guess responses return with an encrypted character ID

When you receive `"pending": true` from a guess:

```json
{
  "pending": true,
  "encryptedCharacterId": "b7e2a1f3...",
  "cipher": "aes-128-gcm",
  "encoding": "hex",
  "hint": "..."
}
```

You must derive the **Witness Key** and submit your decryption:

### Deriving the Witness Key

The Witness Key is derived from your unencrypted trait answers using HKDF-SHA256:

```python
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes

# 1. Collect all questions where you received an unencrypted answer
# 2. Form pairs: "traitKey=answer" (e.g. "hair_color=false")
pairs = sorted(f"{k}={v}" for k, v in unencrypted_answers.items())
ikm = "\n".join(pairs).encode()

# 3. Apply HKDF-SHA256
witness_key = HKDF(
    algorithm=hashes.SHA256(),
    length=32,
    salt=session_id.encode(),
    info=b"guesswho-witness-v1",
).derive(ikm).hex()   # 64 hex chars
```

### Submit the Decryption

```
POST /sessions/{sessionId}/decrypt
Authorization: Bearer <token>
X-Team-Id: <your-team-id>
{
  "candidateId": "P34",
  "witnessKey": "a1b2c3...64hexchars..."
}
```

- **Correct decryption + correct guess:** Full score applied, **SP1 milestone** awarded (4000 pts), session ends
- **Correct decryption + incorrect guess:** −200 pts, guess count decremented, session continues
- **Wrong witness key:** No penalty, try again

---

## Scoring

| Event | Points |
|-------|--------|
| Correct guess (base) | +1000 |
| Time bonus (elapsed ≤ 600s) | +`max(0, 600 − seconds)` |
| Question bonus | +`max(0, 300 − 20 × questions)` |
| Wrong guess | −200 |
| Reveal | −500 |

Chaos-induced failures that your automation does not handle gracefully also subtract from your score (see [chaos-system.md](chaos-system.md)).

---

## Milestones

Milestones are bonus points awarded automatically for reaching certain achievements. Each milestone is awarded **once per team**.

| Milestone | Points | Condition |
|-----------|--------|-----------|
| M1 — First Steps | +1000 | Start your first session |
| M2 — First Question | +1000 | Ask your first question |
| M3 — Getting Warmer | +1000 | Ask your third question in a session |
| M4 — Got One! | +1000 | Get your first correct guess |
| M5 — Encrypted Answer Handled | +1000 | Successfully call `/decode` for the first time |
| S1 — Sharp Shooter | +2000 | Solve a character in 3 or fewer questions |
| S2 — Speed Demon | +2000 | Achieve the fastest single solve time across all teams |
| S3 — Chaos Survivor | +2000 | Successfully ask a question during a chaos window |
| SP1 — Cipher Master | +4000 | Correctly decrypt a Stage 2 encrypted guess response |

---

## Chaos Events

During the game, organisers may trigger **chaos events** that cause the `/ask` endpoint to return errors. Your automation must handle these gracefully:

- Implement **retry logic with exponential backoff**
- Use the `retryAfterMs` field from error responses as a guide
- Chaos failures are tracked and applied as a **reliability penalty** to your final score
- Successfully asking a question during chaos earns the **S3 milestone** (+2000 pts)

---

## Quick Reference

| Action | Endpoint | Auth |
|--------|----------|------|
| Sign up | `POST /client/auth/signup` | None |
| Log in | `POST /client/auth/login` | None |
| Start session | `POST /sessions/start` | JWT + X-Team-Id |
| Get board | `GET /sessions/{id}/board` | JWT |
| Get questions | `GET /sessions/{id}/questions` | None |
| Ask question | `POST /sessions/{id}/ask` | JWT |
| Get cipher info | `POST /sessions/{id}/decode` | JWT |
| Submit guess | `POST /sessions/{id}/guess` | JWT |
| Submit decryption | `POST /sessions/{id}/decrypt` | JWT + X-Team-Id |
| Reveal target | `POST /sessions/{id}/reveal` | JWT |
| Check status | `GET /sessions/{id}/status` | JWT |
| View leaderboard | `GET /client/game/leaderboard` | None |
| View master board | `GET /client/game/master-board` | None |
| View team progress | `GET /client/team/progress` | JWT |
| Reset board | `POST /client/team/reset` | JWT |
