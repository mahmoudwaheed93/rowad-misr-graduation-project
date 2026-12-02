COMPOSE := docker compose -f deploy/docker-compose.yml

ifneq ($(wildcard backend/.venv/bin/python),)
PYTHON := $(CURDIR)/backend/.venv/bin/python
else ifneq ($(wildcard backend/.venv/Scripts/python.exe),)
PYTHON := $(CURDIR)/backend/.venv/Scripts/python.exe
else
PYTHON := python
endif

.PHONY: up down logs test lint format index eval frontend-test frontend-build

up:
	$(COMPOSE) up -d --build

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f

test:
	cd backend && "$(PYTHON)" -m pytest tests/unit -v --cov=app --cov-report=term-missing

lint:
	cd backend && "$(PYTHON)" -m ruff check app tests && "$(PYTHON)" -m ruff format --check app tests

format:
	cd backend && "$(PYTHON)" -m ruff format app tests scripts ../evals && "$(PYTHON)" -m ruff check --fix app tests scripts ../evals

index:
	cd backend && "$(PYTHON)" scripts/bootstrap.py

eval:
	"$(PYTHON)" evals/run.py

frontend-test:
	cd frontend && npm run typecheck && npm test

frontend-build:
	cd frontend && npm run build
