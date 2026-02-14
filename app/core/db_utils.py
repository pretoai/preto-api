"""Database utility functions."""

from sqlalchemy import text

from app.core.database import engine


async def fix_sequences() -> None:
    """
    Fix all PostgreSQL sequences to match current max IDs.

    This prevents IntegrityError when sequences get out of sync with actual data,
    which can happen when data is manually inserted or restored from backups.
    """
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
            AND d.deptype = 'a';
        """))

        sequences = result.fetchall()

        for seq_name, table_name, column_name in sequences:
            # Get max ID from table (must be at least 1 for sequences)
            max_id_result = await conn.execute(
                text(f"SELECT COALESCE(MAX({column_name}), 1) FROM {table_name}")
            )
            max_id = max_id_result.scalar()

            # Set sequence to max ID (PostgreSQL sequences start at 1)
            await conn.execute(text(f"SELECT setval('{seq_name}', {max_id})"))
