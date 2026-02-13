#!/usr/bin/env python3
"""Initialize ClickHouse schema."""

import re
import sys
from pathlib import Path

import clickhouse_connect

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.config import settings


def parse_sql_statements(sql: str) -> list[str]:
    """Parse SQL file into individual statements, handling multi-line statements."""
    # Remove comments
    sql = re.sub(r"--.*$", "", sql, flags=re.MULTILINE)

    # Split by semicolons, but keep multi-line statements together
    statements = []
    current = []

    for line in sql.split("\n"):
        line = line.strip()
        if not line:
            continue

        current.append(line)

        # If line ends with semicolon, it's the end of a statement
        if line.endswith(";"):
            statement = " ".join(current).strip().rstrip(";")
            if statement:
                statements.append(statement)
            current = []

    return statements


def setup_clickhouse_schema():
    """Create ClickHouse tables and views from schema file."""
    print("🔧 Setting up ClickHouse schema...")

    # Connect to ClickHouse
    client = clickhouse_connect.get_client(
        host=settings.clickhouse_host,
        port=settings.clickhouse_port,
        username=settings.clickhouse_user,
        password=settings.clickhouse_password,
        database=settings.clickhouse_database,
        secure=settings.clickhouse_secure,
    )

    # Read schema file
    schema_file = Path(__file__).parent / "clickhouse_schema.sql"
    schema_sql = schema_file.read_text()

    # Parse statements
    statements = parse_sql_statements(schema_sql)

    print(f"  Found {len(statements)} SQL statements")

    for i, statement in enumerate(statements, 1):
        try:
            # Show what we're creating
            if "CREATE TABLE" in statement:
                table_match = re.search(r"CREATE TABLE (?:IF NOT EXISTS )?(\w+)", statement)
                if table_match:
                    print(f"  [{i}/{len(statements)}] Creating table: {table_match.group(1)}")
            elif "CREATE MATERIALIZED VIEW" in statement:
                view_match = re.search(r"CREATE MATERIALIZED VIEW (?:IF NOT EXISTS )?(\w+)", statement)
                if view_match:
                    print(f"  [{i}/{len(statements)}] Creating view: {view_match.group(1)}")
            elif "CREATE INDEX" in statement:
                index_match = re.search(r"CREATE INDEX (?:IF NOT EXISTS )?(\w+)", statement)
                if index_match:
                    print(f"  [{i}/{len(statements)}] Creating index: {index_match.group(1)}")

            client.command(statement)

        except Exception as e:
            # Check if it's just "already exists" error
            if "already exists" in str(e).lower():
                print(f"      (already exists, skipping)")
            else:
                print(f"  ⚠️  Error: {e}")

    print("\n✓ ClickHouse schema setup complete")

    # Verify tables exist
    result = client.query("SHOW TABLES")
    tables = [row[0] for row in result.result_rows]

    if tables:
        print(f"\n📋 Tables in database:")
        for table in tables:
            print(f"  - {table}")
    else:
        print("\n⚠️  No tables found!")


if __name__ == "__main__":
    setup_clickhouse_schema()
