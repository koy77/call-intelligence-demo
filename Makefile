SHELL := /bin/bash
PY ?= python3
API ?= http://127.0.0.1:18110
WEB ?= http://127.0.0.1:18111
VENV ?= .venv

.PHONY: up down ps logs venv samples test test-backend test-frontend lint e2e load

up:
	docker compose up -d --build

down:
	docker compose down

ps:
	docker compose ps

logs:
	docker compose logs -f --tail=100

venv:
	uv venv $(VENV) --python 3.12
	uv pip install --python $(VENV)/bin/python -r backend/requirements-dev.txt

samples:
	$(PY) scripts/gen_samples.py

test-backend:
	cd backend && ../$(VENV)/bin/python -m pytest

test-frontend:
	cd frontend && npm test

test: test-backend test-frontend

lint:
	cd backend && ../$(VENV)/bin/ruff check app tests

e2e:
	PY=$(PY) bash scripts/e2e.sh

load:
	$(PY) scripts/load_test.py --api $(API) --calls 200 --concurrency 16
