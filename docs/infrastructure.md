# Infrastructure

The Guess Who platform is deployed on Google Cloud Platform (GCP) using Terraform. Infrastructure is defined as code in the `terraform/` directory (in the platform repository).

---

## Architecture

```
GCP Project
├── Cloud Run
│   ├── guesswhoservicepy  (Python / FastAPI backend)
│   └── guesswhoui         (Next.js frontend)
├── Artifact Registry      (container images)
├── Redis (Memorystore)    (game state + pub/sub)
└── GitHub Actions Runner  (CI/CD)
```

The Python service is a drop-in replacement for the Go service — same Redis schema, same endpoint paths, same port (8080). No infrastructure changes are required to switch from Go to Python.

---

## Environments

### Development (`terraform/environments/dev/`)

Provisions all infrastructure components. State is stored in a GCS backend.

**Key resources:**
- Cloud Run services for `guesswhoservicepy` and `guesswhoui`
- Redis instance (Memorystore)
- Artifact Registry for container images
- IAM bindings for service accounts
- GitHub Actions self-hosted runner

### Production (`terraform/environments/prod/`)

Mirrors the dev structure with production-appropriate sizing and configuration. Separate GCS backend for state isolation.

---

## Docker

The `Dockerfile` uses a two-stage build to keep the final image small:

```dockerfile
FROM python:3.12-slim AS builder
WORKDIR /app
COPY pyproject.toml .
RUN pip install --no-cache-dir .

FROM python:3.12-slim
WORKDIR /app
COPY --from=builder /usr/local/lib/python3.12/site-packages \
                    /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin
COPY . .
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", \
     "--workers", "1", "--log-level", "warning"]
```

**Build locally:**
```bash
docker build -t guesswhoservicepy .
docker run \
  -e REDIS_ADDR=host.docker.internal:6379 \
  -e JWT_SECRET=change-me \
  -p 8080:8080 \
  guesswhoservicepy
```

**Note:** `--workers 1` is intentional. The rate limiter and chaos service hold in-memory state that is not shared across processes. For horizontal scaling, extract this state to Redis.

---

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `PORT` | HTTP server port | `8080` |
| `REDIS_ADDR` | Redis address (`host:port`) | `localhost:6379` |
| `JWT_SECRET` | Secret for signing/verifying JWT tokens | `a-very-secret-key` |
| `DEBUG_API_KEY` | API key for `/debug/*` endpoints; leave empty to disable | — |
| `CHAOS_API_KEY` | API key for `/chaos/*` endpoints; leave empty to disable | — |
| `CHAOS_ENABLED` | Start with chaos enabled | `false` |
| `CHAOS_WINDOW_SECONDS` | Initial chaos window duration (seconds) | `90` |
| `CHAOS_INTERVAL_SECONDS` | Initial chaos window interval (seconds) | `240` |
| `RATE_LIMIT_ENABLED` | Enable token-bucket rate limiting | `false` |
| `LOG_LEVEL` | `debug`, `info`, `warn`, or `error` | `warn` |
| `GCP_PROJECT_ID` | GCP project ID for structured logging | `verificationguesswho` |

Copy `.env.example` to `.env` and fill in the required values before running locally.

---

## Deployment

Container images are built and pushed to Artifact Registry via GitHub Actions (using the self-hosted runner on GCP). Cloud Run services are updated by deploying new image revisions.

**Build and deploy flow:**
1. Push to `main` branch triggers the GitHub Actions workflow
2. Runner builds the Docker image for `guesswhoservicepy`
3. Image is pushed to Artifact Registry
4. Cloud Run service is updated with the new image revision
5. Traffic is automatically routed to the new revision

---

## Startup Sequence

On startup, `app/main.py` runs the following in the `lifespan` context manager:

1. Configure logging (`structlog` + Python `logging`)
2. Create async Redis client and ping to verify connectivity — exits if Redis is unreachable
3. Load `CharacterCatalog` from `data/characters.json`
4. Load `TraitCatalog` (64 hardcoded trait definitions)
5. Create `RedisStore` and register Lua scripts
6. Call `store.initialize_masterboard()` — idempotent: seeds the masterboard HASH with all 64 character IDs if not already present
7. Create `ChaosService`, `MilestoneService`, `SessionService`
8. Wire all services into `app.state`
9. Log configuration summary and yield (server starts accepting requests)

On shutdown (SIGTERM): close the async Redis connection cleanly.

---

## Health Check

```
GET /health
```

Returns `{"status": "healthy"}` with HTTP 200. Suitable for Cloud Run health checks and load balancer probes.

---

## GCP APIs Required

- `run.googleapis.com` — Cloud Run
- `artifactregistry.googleapis.com` — Artifact Registry
- `redis.googleapis.com` — Memorystore for Redis
- `compute.googleapis.com` — Compute Engine (GitHub Actions runner)
- `iam.googleapis.com` — IAM
- `cloudresourcemanager.googleapis.com` — Resource Manager
