# Guess Who API — Python

Python rewrite of the Guess Who: Identity Under Fire hackathon API.
Identical endpoints and Redis schema as the Go original, written in idiomatic FastAPI.

## Stack

- **FastAPI** + **uvicorn** — async HTTP
- **redis[asyncio]** — async Redis client
- **PyJWT** — JWT auth
- **passlib[bcrypt]** — password hashing
- **cryptography** — AES-GCM, AES-CBC, HKDF
- **pydantic-settings** — config + `.env` support
- **structlog** — structured JSON logging

## Quick start

```bash
# Install
pip install -e ".[dev]"

# Configure (copy and edit)
cp .env.example .env

# Run (requires Redis on localhost:6379)
uvicorn app.main:app --reload --port 8080
```

## Tests

```bash
pytest tests/ -v
```

## Docker

```bash
docker build -t guesswhoservicepy .
docker run -e REDIS_ADDR=host.docker.internal:6379 -p 8080:8080 guesswhoservicepy
```

## Environment variables

See [.env.example](.env.example) for all available settings.

## API overview

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/client/auth/signup` | — | Register team |
| POST | `/client/auth/login` | — | Login, get JWT |
| GET | `/client/game/leaderboard` | — | Current scores |
| GET | `/client/game/master-board` | — | Character solve map |
| GET | `/client/team/progress` | JWT | Team stats |
| POST | `/client/team/reset` | JWT | Reset progress |
| POST | `/sessions/start` | JWT + X-Team-Id | Start game session |
| GET | `/sessions/{id}/board` | JWT | Get candidate board |
| GET | `/sessions/{id}/status` | JWT | Session status |
| GET | `/sessions/{id}/questions` | — | Available questions |
| POST | `/sessions/{id}/ask` | JWT | Ask a question |
| POST | `/sessions/{id}/guess` | JWT | Submit a guess |
| POST | `/sessions/{id}/reveal` | JWT | Reveal answer |
| POST | `/sessions/{id}/decode` | JWT | Get cipher hint |
| POST | `/sessions/{id}/decrypt` | JWT + X-Team-Id | Submit decryption |
| POST | `/chaos/trigger` | X-Key-Id | Enable/disable chaos |
| GET | `/chaos/status` | X-Key-Id | Chaos state |
| GET | `/debug/teams` | X-Debug-Key | List all teams |
| GET | `/debug/team/{id}` | X-Debug-Key | Team detail |
| DELETE | `/debug/team/{id}` | X-Debug-Key | Delete team |
| POST | `/debug/flush` | X-Debug-Key | Flush all Redis data |
| POST | `/debug/decrypt` | X-Debug-Key | Debug decryption |
| GET | `/health` | — | Health check |
