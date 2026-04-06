.PHONY: help install dev worker beat migrate migrate-new migrate-down fix-sequences test test-unit test-integration coverage lint format typecheck check-all docker-build docker-push clean seed seed-hiringcube-recs sendgrid-templates

help:
	@echo "Preto API - Available Commands"
	@echo "================================"
	@echo "Setup:"
	@echo "  make install          Install dependencies with uv"
	@echo "  make seed                  Seed database with test data"
	@echo "  make sendgrid-templates    Create SendGrid Dynamic Templates"
	@echo ""
	@echo "Development:"
	@echo "  make dev             Run FastAPI development server"
	@echo "  make worker          Run Celery worker"
	@echo "  make beat            Run Celery Beat scheduler"
	@echo ""
	@echo "Database:"
	@echo "  make migrate         Run database migrations"
	@echo "  make migrate-new     Create new migration (MSG='description')"
	@echo "  make migrate-down    Rollback last migration"
	@echo "  make fix-sequences   Fix all database sequences (auto-increment IDs)"
	@echo ""
	@echo "Testing:"
	@echo "  make test            Run all tests"
	@echo "  make test-unit       Run unit tests only"
	@echo "  make test-integration Run integration tests only"
	@echo "  make coverage        Generate coverage report"
	@echo ""
	@echo "Quality:"
	@echo "  make lint            Run ruff linter"
	@echo "  make format          Format code with ruff"
	@echo "  make typecheck       Run mypy type checker"
	@echo "  make check-all       Run all quality checks"
	@echo ""
	@echo "Docker:"
	@echo "  make docker-build    Build Docker images"
	@echo "  make docker-push     Push images to registry"
	@echo ""
	@echo "Cleanup:"
	@echo "  make clean           Remove cache and build files"

install:
	@echo "Installing dependencies with uv..."
	uv pip install -e ".[dev]"

dev:
	@echo "Starting FastAPI development server..."
	uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

worker:
	@echo "Starting Celery worker..."
	uv run celery -A app.workers.celery_app worker --loglevel=info

beat:
	@echo "Starting Celery Beat scheduler..."
	uv run celery -A app.workers.celery_app beat --loglevel=info

migrate:
	@echo "Running database migrations..."
	uv run alembic upgrade head

migrate-new:
	@echo "Creating new migration: $(MSG)"
	uv run alembic revision --autogenerate -m "$(MSG)"

migrate-down:
	@echo "Rolling back last migration..."
	uv run alembic downgrade -1

fix-sequences:
	@echo "Fixing database sequences..."
	uv run python scripts/fix_sequences.py

test:
	@echo "Running all tests..."
	uv run pytest

test-unit:
	@echo "Running unit tests..."
	uv run pytest -m unit

test-integration:
	@echo "Running integration tests..."
	uv run pytest -m integration

coverage:
	@echo "Generating coverage report..."
	uv run pytest --cov=app --cov-report=html --cov-report=term

lint:
	@echo "Running ruff linter..."
	uv run ruff check .

format:
	@echo "Formatting code with ruff..."
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	@echo "Running mypy type checker..."
	uv run mypy app

check-all: lint typecheck test
	@echo "All quality checks passed!"

docker-build:
	@echo "Building Docker images..."
	docker build -t preto-api:latest -f Dockerfile .
	docker build -t preto-api-worker:latest -f deployments/docker/Dockerfile.worker .

docker-push:
	@echo "Pushing Docker images..."
	docker push preto-api:latest
	docker push preto-api-worker:latest

seed:
	@echo "Seeding database..."
	uv run python scripts/seed_data.py --all

seed-hiringcube-recs:
	@echo "Seeding HiringCube Gemini recommendations..."
	PRETO_API_URL=$(PRETO_API_URL) DATABASE_URL=$(DATABASE_URL) uv run python scripts/seed_hiringcube_recommendations.py

sendgrid-templates:
	@echo "Creating SendGrid Dynamic Templates..."
	uv run python scripts/setup_sendgrid_templates.py

clean:
	@echo "Cleaning cache and build files..."
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".mypy_cache" -exec rm -rf {} + 2>/dev/null || true
	rm -rf htmlcov/
	rm -rf dist/
	rm -rf build/
	rm -rf *.egg-info
