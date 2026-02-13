# Preto API

**LLM Cost Optimization & Analytics Backend**

Production-ready Python/FastAPI backend for the Preto.ai SaaS platform providing LLM cost optimization, analytics, and recommendations.

## 🚀 Quick Start

```bash
# Install dependencies
make install

# Setup environment
cp .env.example .env

# Run migrations
make migrate

# Start development server
make dev
```

## 📖 Full Documentation

See comprehensive setup, API reference, and deployment guide in the [full README](docs/README_FULL.md).

## 🎯 Key Features

- 36+ REST API endpoints across 9 domains
- Real-time analytics with ClickHouse
- 5 ML-ready recommendation rules
- 13 background jobs for automation
- GDPR compliant (data export, deletion)
- Stripe billing integration
- Kubernetes-ready with HPA

## 🏗️ Project Status

✅ **All 8 phases complete** - Production ready!

- Phase 0: Foundation (42 files)
- Phase 1: Auth & Account Management (39 files)
- Phase 2: Dashboard & Analytics (18 files)
- Phase 3: Recommendations (8 files)
- Phase 4: Alerts & Notifications (18 files)
- Phase 5: Settings, Team & Keys (19 files)
- Phase 6: Background Jobs (16 files)
- Phase 7: Onboarding & Billing (9 files)
- Phase 8: Production Readiness (14 files)

**Total: 180+ files, 22/22 critical gaps addressed**

## 📊 Tech Stack

- FastAPI + Python 3.11+
- PostgreSQL + ClickHouse + Redis
- Celery + Beat
- Docker + Kubernetes
- Prometheus + Structured Logging

## 📄 License

Proprietary - Preto.ai
