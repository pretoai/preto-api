#!/bin/bash

# Preto API - First-time setup script

set -e

echo "🚀 Setting up Preto API..."

# Check if Python 3.11+ is installed
if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3.11+ is required but not installed"
    exit 1
fi

PYTHON_VERSION=$(python3 --version | cut -d' ' -f2 | cut -d'.' -f1-2)
if [[ $(echo "$PYTHON_VERSION < 3.11" | bc) -eq 1 ]]; then
    echo "❌ Python 3.11+ required (found $PYTHON_VERSION)"
    exit 1
fi

echo "✓ Python $PYTHON_VERSION found"

# Check if uv is installed
if ! command -v uv &> /dev/null; then
    echo "📦 Installing uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
fi

echo "✓ uv installed"

# Create virtual environment
echo "📦 Creating virtual environment..."
uv venv

# Activate virtual environment
source .venv/bin/activate

# Install dependencies
echo "📦 Installing dependencies..."
uv pip install -e ".[dev]"

echo "✓ Dependencies installed"

# Copy environment file
if [ ! -f .env ]; then
    echo "📝 Creating .env file..."
    cp .env.example .env
    echo "⚠️  Please update .env with your configuration"
else
    echo "✓ .env file already exists"
fi

# Install pre-commit hooks
echo "🔧 Installing pre-commit hooks..."
pre-commit install

echo "✓ Pre-commit hooks installed"

# Database setup instructions
echo ""
echo "📊 Database Setup:"
echo "  1. Ensure PostgreSQL, ClickHouse, and Redis are running"
echo "  2. Or use Docker: cd deployments && docker-compose up -d"
echo "  3. Run migrations: make migrate"
echo "  4. Seed data: make seed"
echo ""
echo "🎉 Setup complete!"
echo ""
echo "Available commands:"
echo "  make dev              - Start development server"
echo "  make test             - Run tests"
echo "  make lint             - Run linter"
echo "  make help             - Show all commands"
