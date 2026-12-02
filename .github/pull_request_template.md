## Summary

Describe the problem solved, feature added, or bug fixed and why this change is needed.

## Scope of Changes

- [ ] Backend (`backend/`)
- [ ] Frontend (`frontend/`)
- [ ] RAG / Agent / Evals (`backend/app/rag/`, `backend/app/agent/`, `evals/`)
- [ ] DevOps / Deployment (`deploy/`, `.github/`, `Makefile`)

## Verification

- [ ] `make lint` passes (`ruff check` + `ruff format --check`)
- [ ] `make test` passes (`pytest tests/unit --cov=app`)
- [ ] `make frontend-test` passes (`npm run typecheck` + `npm test`)
- [ ] `make frontend-build` passes (`npm run build`)
- [ ] `docker compose -f deploy/docker-compose.yml --env-file deploy/.env.example config` succeeds
- [ ] Updated `deploy/.env.example`, Alembic migrations, or documentation if applicable
