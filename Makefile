.PHONY: help venv install frontend migrate run test reset integrations docker-up docker-down clean

PYTHON ?= .venv/bin/python
PIP ?= .venv/bin/pip
UVICORN ?= .venv/bin/uvicorn
HOST ?= 127.0.0.1
PORT ?= 8000

help:
	@echo "make install      create .venv and install Python dependencies"
	@echo "make frontend     install frontend dependencies and build static/"
	@echo "make migrate      apply Alembic migrations"
	@echo "make run          migrate, then run the app with reload on $(HOST):$(PORT)"
	@echo "make test         run the pytest suite"
	@echo "make integrations validate the integration registry and government tracker"
	@echo "make reset        reset seeded demo data (app must be running)"
	@echo "make docker-up    build and start app + PostgreSQL"
	@echo "make docker-down  stop the Compose stack"
	@echo "make clean        remove venv, caches and local data"

venv:
	python3 -m venv .venv

install: venv
	$(PIP) install -r requirements.txt

frontend:
	cd frontend && npm ci
	cd frontend && npm run build

migrate:
	$(PYTHON) -m backend.cli migrate

run: migrate
	$(UVICORN) backend.main:app --reload --host $(HOST) --port $(PORT)

test:
	$(PYTHON) -m pytest -q

integrations:
	$(PYTHON) scripts/check_integrations.py

reset:
	curl -fsS -X POST http://$(HOST):$(PORT)/api/demo/reset

docker-up:
	docker compose up --build

docker-down:
	docker compose down

clean:
	rm -rf .venv __pycache__ .pytest_cache data frontend/node_modules frontend/.vite
	find backend tests -type d -name __pycache__ -prune -exec rm -rf {} +
