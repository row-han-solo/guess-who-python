# Decryption Challenge Design: Two-Stage Encryption System

> **Status: Fully implemented.** Both Stage 1 and Stage 2 are live in `guesswhoservicepy`.
> Last updated: May 2026

---

## Overview

The encryption challenge is a progressive difficulty system that activates as teams progress through the game. It operates in two stages, each with distinct mechanics and cipher pools.

In Stage 1, the decryption key is provided via the `/decode` endpoint — the challenge is implementing the cipher. In Stage 2, the key must be derived from the player's own game history using the Witness Key mechanism.

```
Start ──► Stage 1: Cipher Apprentice ──► [48 solves] ──► Stage 2: Cipher Master
           (key provided via /decode)                    (key derived via Witness Key)
```

---

## Cipher Selection

### Design Constraints

1. **Stage 1 (key provided):** Ciphers should be educational and manually implementable.
2. **Stage 2 (key derived):** Ciphers must have a large enough key space that brute-forcing is infeasible. The plaintext is always short (a fake candidate ID like `"P34"`), so a small key space allows exhaustive search.

### Chosen Cipher Set

| # | Cipher | Stage | Key | Key Space | Output Encoding |
|---|--------|-------|-----|-----------|-----------------|
| 1 | `caesar` | Stage 1 only | Shift value 1–25 | 25 | Plaintext |
| 2 | `vigenere` | Stage 1 only | 8-char keyword | ~26^8 | Plaintext |
| 3 | `xor` | Both stages | First 8 bytes of key (16 hex chars) | 2^64 | Lowercase hex |
| 4 | `aes-128-gcm` | Both stages | First 16 bytes of key (32 hex chars) | 2^128 | Hex (12B nonce prepended) |
| 5 | `aes-256-cbc` | Both stages | Full 32-byte key (64 hex chars) | 2^256 | Hex (16B IV prepended) |

**Stage 1** randomly selects from all 5 ciphers per session.  
**Stage 2** randomly selects from `xor`, `aes-128-gcm`, and `aes-256-cbc` only.

The cipher pool selection happens in `app/domain/session.py` → `new_session()` using `random.Random(seed).choice(cipher_pool)`.

`caesar` and `vigenere` are excluded from Stage 2 because their key spaces are too small to resist brute-force when plaintext structure is known (fake IDs are `P01`–`P64`).

---

## Cipher Reference

### `caesar`

Each letter (a–z, A–Z) is shifted forward by the key value. Non-letter characters are unchanged.

- **Key derivation:** `key_bytes[0] % 25 + 1` → shift (range 1–25)
- **Decrypt:** shift each letter back by the key amount (mod 26)
- **Key format returned by `/decode`:** integer string, e.g. `"3"`
- **Example:** `"true"` with shift 3 → `"wuxh"`

### `vigenere`

Polyalphabetic substitution. Each letter is shifted by the corresponding letter of the keyword (cycling). Non-letter characters are unchanged.

- **Key derivation:** `"".join(chr(ord("a") + b % 26) for b in key_bytes)`
- **Decrypt:** for each letter, subtract the corresponding keyword letter's shift (a=0 … z=25), mod 26
- **Key format returned by `/decode`:** lowercase alphabetic string, e.g. `"bcded..."` (8 chars)

### `xor`

Each byte of the UTF-8 plaintext is XOR'd with the corresponding byte of the key (cycling). Output is lowercase hex.

- **Key bytes:** `bytes.fromhex(key_hex[:16])` — first 8 bytes of the 32-byte session key
- **Decrypt:** `hex_decode(ciphertext)`, then XOR each byte with `key[i % len(key)]`, decode as UTF-8

```python
key = bytes.fromhex(key_hex[:16])           # first 8 bytes
data = bytes.fromhex(ciphertext_hex)
plaintext = bytes(b ^ key[i % len(key)] for i, b in enumerate(data)).decode()
```

### `aes-128-gcm`

AES in Galois/Counter Mode with a 128-bit key. Authenticated encryption — a wrong key produces an authentication error, not garbage plaintext. This is what makes it suitable for Stage 2: if decryption succeeds without error, the derived Witness Key is correct.

- **Key bytes:** `bytes.fromhex(key_hex[:32])` — first 16 bytes of the 32-byte session key
- **Ciphertext format (hex-encoded):** `[12-byte nonce][ciphertext + 16-byte auth tag]`
- **Decrypt:** `nonce = decoded[:12]`, `AESGCM(key).decrypt(nonce, decoded[12:], None).decode()`
- **Libraries:** `cryptography.hazmat.primitives.ciphers.aead.AESGCM` (Python), `crypto.subtle` (Web Crypto API), `crypto/aes` + `crypto/cipher` (Go)

### `aes-256-cbc`

AES in Cipher Block Chaining mode with a 256-bit key. PKCS7 padding applied before encryption.

- **Key bytes:** `bytes.fromhex(key_hex)` — the full 32-byte session key
- **Ciphertext format (hex-encoded):** `[16-byte IV][ciphertext]`
- **Decrypt:** `iv = decoded[:16]`, `AES-256-CBC.decrypt(key, iv, decoded[16:])`, strip PKCS7 padding

---

## Stage 1: Cipher Apprentice

### Activation

Active from the start of the game. The **first ask in a session is always exempt** from blocking and encryption.

### Ask Endpoint Mechanics

`POST /sessions/{sessionId}/ask`

**Probability flow (after the first question):**

```
Roll 1: Block? (25% → secrets.token_bytes(1)[0] < 64)
  YES → Blocked response. Question NOT recorded. Does not count toward question total.
  NO  → Record question. Reveal trait on board.
        Roll 2: Encrypt? (40% → secrets.token_bytes(1)[0] < 102)
          YES → Encrypt answer with session cipher. Return ciphertext + cipherType.
          NO  → Return plain boolean answer.
```

Net probabilities: **25% blocked** | **30% encrypted** | **45% plain**

### Ask Responses

**Blocked:**
```json
{
  "questionId": "T07",
  "traitKey": "hair_color",
  "blocked": true,
  "message": "This trait is classified. You are not permitted to know this value."
}
```

**Encrypted:**
```json
{
  "questionId": "T07",
  "traitKey": "hair_color",
  "encrypted": true,
  "ciphertext": "a3f9c2d1...",
  "cipherType": "xor"
}
```

**Plain:**
```json
{
  "questionId": "T07",
  "traitKey": "hair_color",
  "encrypted": false,
  "answer": true
}
```

### Decode Endpoint — Stage 1

`POST /sessions/{sessionId}/decode`

Verifies the question was encrypted in this session (via `session.encrypted_questions`), then returns the **full cipher info including the key**.

**Request:**
```json
{ "questionId": "T07", "encrypted": "a3f9c2d1..." }
```

**Stage 1 Response (key included):**
```json
{
  "cipher": "xor",
  "key": "a1b2c3d4e5f6a7b8",
  "encoding": "hex",
  "hint": "XOR cipher; hex-decode the ciphertext, XOR with key bytes (cycling)"
}
```

Awards milestone **M5** (Encrypted Answer Handled, 1000 pts) on first successful call.

### Stage 1 Ends When

The team reaches **48 total character solves**. All subsequent sessions enter Stage 2.

---

## Stage 2: Cipher Master

### Activation

When `teamData.solves >= 48` at the time of `POST /sessions/start`, the session is assigned `stage = 2`. This is set once at session creation and does not change.

### Ask Endpoint Mechanics — Stage 2

- **0% blocking**: Trait blocking is lifted entirely
- **40% encryption**: Same probability as Stage 1
- **60% plain boolean**: Normal response

The cipher pool is restricted to `xor`, `aes-128-gcm`, and `aes-256-cbc`.

### Guess Response Encryption — Stage 2

There is a **50% chance** (`secrets.token_bytes(1)[0] < 128`) that any guess response returns with an encrypted character ID. This applies to both correct and incorrect guesses.

**Normal guess response (Stage 1 or unencrypted Stage 2):**
```json
{
  "correct": true,
  "score": 1750,
  "sessionEnded": true,
  "guessesRemaining": 3,
  "questionsAsked": 5,
  "timeElapsed": 142
}
```

**Encrypted guess response (Stage 2, 50% chance):**
```json
{
  "pending": true,
  "encryptedCharacterId": "b7e2a1f3...",
  "cipher": "aes-128-gcm",
  "encoding": "hex",
  "hint": "Derive the Witness Key from your unencrypted trait answers using HKDF-SHA256 (salt=sessionId, info=\"guesswho-witness-v1\"), then decrypt to reveal the character ID"
}
```

When `pending: true`:
- The session is **not marked as complete** — it stays open and occupies an active session slot
- The player must resolve the pending decryption via `POST /sessions/{id}/decrypt`
- The encrypted `characterId` is always a **fake ID** (e.g. `"P34"`) — never the real character ID

### Session Lifecycle with Pending Decryption

```
Guess submitted → 50% roll triggers encrypted response
  │
  ├─ session.pendingDecryption = True
  ├─ session.pendingGuessCorrect = <True|False>
  ├─ session.pendingEncryptedResponse = <encrypted fake ID>
  └─ session.completed = False  ← NOT marked complete yet
                │
                ▼
  Player derives Witness Key → decrypts → submits /decrypt
                │
  ┌─────────────┴──────────────────────┐
  │ Guess was CORRECT                  │ Guess was INCORRECT
  │ Decryption correct                 │ Decryption correct
  │ → Full score applied               │ → −200 penalty applied
  │ → SP1 milestone awarded (4000 pts) │ → Guess count decremented
  │ → Session marked complete          │ → Session continues
  └────────────────────────────────────┘
```

### Decode Endpoint — Stage 2

`POST /sessions/{sessionId}/decode`

In Stage 2, the decode endpoint returns **only the cipher algorithm** — the `key` field is omitted.

**Stage 2 Response (key absent):**
```json
{
  "cipher": "aes-128-gcm",
  "encoding": "hex",
  "hint": "AES-128-GCM; first 12 bytes of hex output are the nonce"
}
```

---

## Witness Key Mechanism

The decryption key for Stage 2 is derived deterministically from the player's own game history — specifically, the unencrypted boolean answers they received during the session.

### Key Derivation Algorithm

```
1. Collect all questions asked in this session where the answer was NOT encrypted:
   session.encrypted_questions[questionId] == False

2. For each such question, retrieve the stored plain answer from:
   session.unencrypted_trait_answers  →  {traitKey: answer_string}

3. Form pairs: "{traitKey}={answer}"
   where answer is the plain string (e.g. "true", "false", "brown")

4. Sort the pairs alphabetically by traitKey

5. Join with newline separator:
   ikm = "faculty=true\nhair_color=false\nyear_group=true"

6. Apply HKDF-SHA256:
   witness_key_bytes = HKDF(
     algorithm = SHA-256,
     length    = 32,
     salt      = session_id.encode("utf-8"),
     info      = b"guesswho-witness-v1",
   ).derive(ikm.encode("utf-8"))

7. Hex-encode: witness_key = witness_key_bytes.hex()  # 64 hex chars
```

The resulting 32-byte `witness_key` is used as the decryption key. Each cipher uses a different slice:

| Cipher | Key bytes used |
|--------|---------------|
| `xor` | First 8 bytes (`key_hex[:16]`) |
| `aes-128-gcm` | First 16 bytes (`key_hex[:32]`) |
| `aes-256-cbc` | All 32 bytes (`key_hex`) |

### Example

A player asked 5 questions. Questions 1, 3, and 5 were unencrypted:

| # | traitKey | answer | encrypted |
|---|----------|--------|-----------|
| Q1 | `hair_color` | `"false"` | No |
| Q2 | `wears_glasses` | — | Yes |
| Q3 | `faculty` | `"true"` | No |
| Q4 | `os_primary` | — | Yes |
| Q5 | `year_group` | `"true"` | No |

Sorted unencrypted pairs (alphabetical by traitKey):
```
faculty=true
hair_color=false
year_group=true
```

IKM string (joined with `\n`):
```
faculty=true\nhair_color=false\nyear_group=true
```

Apply `HKDF-SHA256(salt=session_id, info=b"guesswho-witness-v1", length=32)` on the IKM bytes. Hex-encode the result.

### Implementation (Python)

```python
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes

def derive_witness_key(session_id: str, trait_answers: dict[str, str]) -> str:
    pairs = sorted(f"{k}={v}" for k, v in trait_answers.items())
    ikm = "\n".join(pairs).encode()
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=session_id.encode(),
        info=b"guesswho-witness-v1",
    )
    return hkdf.derive(ikm).hex()
```

---

## Decrypt Endpoint

`POST /sessions/{sessionId}/decrypt`

Players submit the decrypted character ID and the Witness Key they derived.

**Request:**
```json
{
  "candidateId": "P34",
  "witnessKey": "a1b2c3...64hexchars..."
}
```

**Server-side validation:**
1. Re-derive the expected Witness Key from `session.unencrypted_trait_answers`
2. Compare using `hmac.compare_digest` (constant-time)
3. Decrypt `session.pending_encrypted_response` with the validated key
4. Compare decrypted value with `candidateId` submitted

**Response — correct decryption, correct guess:**
```json
{
  "correct": true,
  "score": 1850,
  "stats": { "timeSeconds": 142, "questionsAsked": 5, "failedRequests": 0 },
  "message": "Cipher Master! You decrypted the response and identified the character."
}
```

**Response — correct decryption, incorrect guess:**
```json
{
  "correct": false,
  "guessesRemaining": 2,
  "message": "Decryption accepted but your original guess was wrong. −200 penalty applied."
}
```

**Scoring:**

| Scenario | Effect |
|----------|--------|
| Correct guess + correct decryption | Full solve score applied. SP1 milestone awarded (4000 pts). Session ends. |
| Incorrect guess + correct decryption | −200 wrong-guess penalty applied. Guess count decremented. Session continues. |

Wrong decryption attempts are **not penalised** — players may retry indefinitely.

---

## Milestone Summary

| Milestone | Name | Trigger | Stage | Points |
|-----------|------|---------|-------|--------|
| M5 | Encrypted Answer Handled | First successful `/decode` call | Stage 1 | 1000 |
| SP1 | Cipher Master | Correct decryption of an encrypted guess response using the Witness Key | Stage 2 | 4000 |

