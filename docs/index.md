# Guess Who: Identity Under Fire — Documentation

Python rewrite of the game backend. Same game rules and Redis schema as the original Go service — built with FastAPI, async throughout.

---

## Contents

| Document | Description |
|----------|-------------|
| [architecture.md](architecture.md) | System components, package layout, data flow, domain model, Redis schema |
| [api-reference.md](api-reference.md) | Every endpoint — paths, request/response shapes, error codes |
| [game-instructions.md](game-instructions.md) | Player-facing guide: how to play, scoring summary, quick reference |
| [scoring-milestones.md](scoring-milestones.md) | Score calculation formulas, milestone definitions, leaderboard |
| [chaos-system.md](chaos-system.md) | Chaos error injection, failure tracking, milestone S3 |
| [decryption-challenge-design.md](decryption-challenge-design.md) | Two-stage cipher system, Witness Key derivation, Stage 2 mechanics |
| [security.md](security.md) | Auth, rate limiting, encryption, obfuscation measures |
| [infrastructure.md](infrastructure.md) | GCP deployment, environment variables, Docker |

---

## Quick start

```bash
pip install -e ".[dev]"
cp .env.example .env   # set JWT_SECRET at minimum
uvicorn app.main:app --reload --port 8080
```

Run tests:

```bash
pytest tests/ -v
```
