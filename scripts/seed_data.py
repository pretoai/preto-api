#!/usr/bin/env python3
"""
Consolidated seed data script with flags (Gap #20).

Usage:
    python scripts/seed_data.py --all
    python scripts/seed_data.py --pricing
    python scripts/seed_data.py --clickhouse
    python scripts/seed_data.py --recommendations
    python scripts/seed_data.py --pricing --clickhouse
"""

import argparse
import asyncio
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))


async def seed_pricing() -> None:
    """Seed model pricing data (Phase 2)."""
    print("📊 Seeding pricing data...")

    from app.core.database import get_db_context
    from app.models.model_pricing import ModelPricing

    async with get_db_context() as db:
        # OpenAI models
        models = [
            # GPT-4
            ModelPricing(
                provider="openai",
                model="gpt-4",
                display_name="GPT-4",
                prompt_cost_per_1m_tokens=3000000,  # $30/1M tokens
                completion_cost_per_1m_tokens=6000000,  # $60/1M tokens
                max_tokens=8192,
            ),
            ModelPricing(
                provider="openai",
                model="gpt-4-turbo",
                display_name="GPT-4 Turbo",
                prompt_cost_per_1m_tokens=1000000,  # $10/1M tokens
                completion_cost_per_1m_tokens=3000000,  # $30/1M tokens
                max_tokens=128000,
            ),
            # GPT-3.5
            ModelPricing(
                provider="openai",
                model="gpt-3.5-turbo",
                display_name="GPT-3.5 Turbo",
                prompt_cost_per_1m_tokens=50000,  # $0.50/1M tokens
                completion_cost_per_1m_tokens=150000,  # $1.50/1M tokens
                max_tokens=16385,
            ),
            # Anthropic Claude
            ModelPricing(
                provider="anthropic",
                model="claude-3-opus",
                display_name="Claude 3 Opus",
                prompt_cost_per_1m_tokens=1500000,  # $15/1M tokens
                completion_cost_per_1m_tokens=7500000,  # $75/1M tokens
                max_tokens=200000,
            ),
            ModelPricing(
                provider="anthropic",
                model="claude-3-sonnet",
                display_name="Claude 3 Sonnet",
                prompt_cost_per_1m_tokens=300000,  # $3/1M tokens
                completion_cost_per_1m_tokens=1500000,  # $15/1M tokens
                max_tokens=200000,
            ),
            ModelPricing(
                provider="anthropic",
                model="claude-3-haiku",
                display_name="Claude 3 Haiku",
                prompt_cost_per_1m_tokens=25000,  # $0.25/1M tokens
                completion_cost_per_1m_tokens=125000,  # $1.25/1M tokens
                max_tokens=200000,
            ),
        ]

        for model in models:
            db.add(model)

        await db.commit()

    print("✓ Pricing data seeded (6 models)")


async def seed_clickhouse() -> None:
    """Seed ClickHouse analytics data (Phase 2)."""
    print("📊 Seeding ClickHouse analytics data...")

    import random
    from datetime import datetime, timedelta

    import clickhouse_connect

    from app.config import settings

    # Connect to ClickHouse
    client = clickhouse_connect.get_client(
        host=settings.clickhouse_host,
        port=settings.clickhouse_port,
        username=settings.clickhouse_user,
        password=settings.clickhouse_password,
        database=settings.clickhouse_database,
        secure=settings.clickhouse_secure,
    )

    # Sample data configuration
    workspace_id = 1  # Assuming workspace ID 1 exists
    models = [
        ("openai", "gpt-4", 30.0, 60.0),
        ("openai", "gpt-4-turbo", 10.0, 30.0),
        ("openai", "gpt-3.5-turbo", 0.5, 1.5),
        ("anthropic", "claude-3-opus", 15.0, 75.0),
        ("anthropic", "claude-3-sonnet", 3.0, 15.0),
        ("anthropic", "claude-3-haiku", 0.25, 1.25),
    ]
    features = ["chat", "completion", "streaming"]
    end_users = ["user_1", "user_2", "user_3", "user_4", ""]

    # Generate sample data for last 30 days
    rows = []
    now = datetime.now()

    print("  Generating sample analytics data (30 days, ~1000 requests)...")

    for day in range(30):
        date = now - timedelta(days=day)

        # More requests on weekdays, during business hours
        requests_per_day = random.randint(20, 50) if date.weekday() < 5 else random.randint(5, 15)

        for _ in range(requests_per_day):
            # Random hour (weighted toward business hours 9-17)
            hour = random.choices(
                range(24), weights=[1, 1, 1, 1, 1, 2, 3, 5, 7, 9, 10, 10, 10, 10, 10, 9, 7, 5, 3, 2, 1, 1, 1, 1]
            )[0]
            timestamp = date.replace(hour=hour, minute=random.randint(0, 59), second=random.randint(0, 59))

            # Random model
            provider, model, prompt_cost_per_1m, completion_cost_per_1m = random.choice(models)

            # Random token counts (realistic ranges)
            prompt_tokens = random.randint(100, 2000)
            completion_tokens = random.randint(50, 1500)
            total_tokens = prompt_tokens + completion_tokens

            # Calculate costs (in cents)
            prompt_cost_cents = int((prompt_tokens / 1_000_000) * prompt_cost_per_1m * 100)
            completion_cost_cents = int((completion_tokens / 1_000_000) * completion_cost_per_1m * 100)
            total_cost_cents = prompt_cost_cents + completion_cost_cents

            # Random feature and user
            feature = random.choice(features)
            end_user_id = random.choice(end_users)

            # Response metadata (95% success rate)
            status = 200 if random.random() > 0.05 else random.choice([400, 429, 500, 503])
            latency_ms = random.randint(200, 5000) if status == 200 else random.randint(100, 1000)
            error_message = "" if status == 200 else f"Error {status}"

            row = {
                "request_id": f"req_{day}_{_}",
                "workspace_id": workspace_id,
                "api_key_prefix": "pk_test",
                "timestamp": timestamp,
                "date": timestamp.date(),
                "provider": provider,
                "model": model,
                "feature": feature,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
                "prompt_cost_cents": prompt_cost_cents,
                "completion_cost_cents": completion_cost_cents,
                "total_cost_cents": total_cost_cents,
                "end_user_id": end_user_id,
                "status": status,
                "latency_ms": latency_ms,
                "error_message": error_message,
                "prompt_hash": "",
                "completion_hash": "",
            }
            rows.append(row)

    # Insert data in batches
    print(f"  Inserting {len(rows)} sample requests...")

    # Convert to list of lists (column-oriented)
    if rows:
        column_names = list(rows[0].keys())
        data = [[row[col] for col in column_names] for row in rows]
        client.insert("llm_requests", data, column_names=column_names)

    print(f"✓ ClickHouse data seeded ({len(rows)} sample requests)")


async def seed_recommendations() -> None:
    """Seed recommendation data (Phase 3)."""
    print("📊 Seeding recommendation data...")
    print("ℹ️  Recommendations are generated dynamically via API")
    print("   Use: POST /api/v1/recommendations/generate")
    print("✓ No seed data needed (recommendations auto-generated)")


async def seed_pii_document_types() -> None:
    """Seed predefined PII document types (Phase 3.1).

    These are inserted for ALL workspaces (is_predefined=True). Because document_types
    has a unique constraint on (workspace_id, type_key) we use ON CONFLICT DO NOTHING
    so the seed is idempotent and safe to re-run.
    """
    print("🔐 Seeding predefined PII document types...")

    predefined = [
        ("passport", "Passport"),
        ("pan_card", "PAN Card"),
        ("aadhaar_card", "Aadhaar Card"),
        ("bank_statement", "Bank Statement"),
        ("driving_license", "Driving License"),
        ("voter_id", "Voter ID"),
        ("salary_slip", "Salary Slip"),
        ("tax_return", "Tax Return (ITR)"),
        ("insurance_policy", "Insurance Policy"),
        ("general", "General Document"),
    ]

    from sqlalchemy import text

    from app.core.database import get_db_context
    from app.models.workspace import Workspace

    async with get_db_context() as db:
        result = await db.execute(text("SELECT id FROM workspaces"))
        workspace_ids = [row[0] for row in result.fetchall()]

        inserted = 0
        for workspace_id in workspace_ids:
            for type_key, display_name in predefined:
                await db.execute(
                    text("""
                        INSERT INTO document_types (workspace_id, type_key, display_name, is_predefined)
                        VALUES (:workspace_id, :type_key, :display_name, true)
                        ON CONFLICT (workspace_id, type_key) DO NOTHING
                    """),
                    {"workspace_id": workspace_id, "type_key": type_key, "display_name": display_name},
                )
                inserted += 1

        await db.commit()
        print(f"✓ PII document types seeded ({len(predefined)} types × {len(workspace_ids)} workspaces = {inserted} rows attempted)")


async def main() -> None:
    """Main seed function."""
    parser = argparse.ArgumentParser(description="Seed Preto API database")
    parser.add_argument("--all", action="store_true", help="Seed all data")
    parser.add_argument("--pricing", action="store_true", help="Seed pricing data")
    parser.add_argument(
        "--clickhouse",
        action="store_true",
        help="Seed ClickHouse analytics data",
    )
    parser.add_argument(
        "--recommendations",
        action="store_true",
        help="Seed recommendation data",
    )
    parser.add_argument(
        "--pii",
        action="store_true",
        help="Seed predefined PII document types (Phase 3.1)",
    )

    args = parser.parse_args()

    # If no flags, show help
    if not any([args.all, args.pricing, args.clickhouse, args.recommendations, args.pii]):
        parser.print_help()
        return

    print("🌱 Seeding Preto API database...")

    # Seed based on flags
    if args.all or args.pricing:
        await seed_pricing()

    if args.all or args.clickhouse:
        await seed_clickhouse()

    if args.all or args.recommendations:
        await seed_recommendations()

    if args.all or args.pii:
        await seed_pii_document_types()

    print("🎉 Seeding complete!")


if __name__ == "__main__":
    asyncio.run(main())
