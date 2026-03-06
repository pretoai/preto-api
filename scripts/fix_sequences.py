#!/usr/bin/env python3
"""
Fix PostgreSQL sequences for all tables.

This script ensures all auto-increment sequences are synced with the actual max IDs
in their respective tables.
"""

import asyncio
import sys
from pathlib import Path

# Add parent directory to path to import app modules
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text

from app.core.database import engine


async def fix_all_sequences():
    """Fix all sequences in the database."""

    async with engine.begin() as conn:
        # Get all sequences and their associated tables
        result = await conn.execute(text("""
            SELECT
                s.relname AS sequence_name,
                t.relname AS table_name,
                a.attname AS column_name
            FROM pg_class s
            JOIN pg_depend d ON d.objid = s.oid
            JOIN pg_class t ON d.refobjid = t.oid
            JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = d.refobjsubid
            WHERE s.relkind = 'S'
            AND t.relkind = 'r'
            AND d.deptype = 'a'
            ORDER BY t.relname;
        """))

        sequences = result.fetchall()

        if not sequences:
            print("No sequences found in database")
            return

        print(f"Found {len(sequences)} sequences to fix:")
        print("-" * 70)

        for seq_name, table_name, column_name in sequences:
            # Get current sequence value
            curr_val_result = await conn.execute(
                text(f"SELECT last_value FROM {seq_name}")
            )
            current_val = curr_val_result.scalar()

            # Get max ID from table (must be at least 1 for sequences)
            max_id_result = await conn.execute(
                text(f"SELECT COALESCE(MAX({column_name}), 1) FROM {table_name}")
            )
            max_id = max_id_result.scalar()

            # Fix sequence if needed
            if current_val < max_id:
                await conn.execute(
                    text(f"SELECT setval('{seq_name}', {max_id})")
                )
                print(f"✓ Fixed {table_name}.{column_name}: {current_val} → {max_id}")
            else:
                print(f"  OK    {table_name}.{column_name}: {current_val}")

        print("-" * 70)
        print("✓ All sequences fixed!")


async def main():
    """Main entry point."""
    try:
        await fix_all_sequences()
    except Exception as e:
        print(f"Error fixing sequences: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
