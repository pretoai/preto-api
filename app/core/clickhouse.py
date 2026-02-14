"""ClickHouse database connection and query utilities."""

from typing import Any

import clickhouse_connect
from clickhouse_connect.driver import Client

from app.config import settings

# Global ClickHouse client
_client: Client | None = None


def get_clickhouse_client() -> Client:
    """
    Get or create ClickHouse client instance.

    Returns:
        Client: ClickHouse client
    """
    global _client
    if _client is None:
        _client = clickhouse_connect.get_client(
            host=settings.clickhouse_host,
            port=settings.clickhouse_port,
            username=settings.clickhouse_user,
            password=settings.clickhouse_password,
            database=settings.clickhouse_database,
            secure=settings.clickhouse_secure,
            connect_timeout=3,
            send_receive_timeout=5,
        )
    return _client


def execute_query(query: str, parameters: dict[str, Any] | None = None) -> Any:
    """
    Execute a ClickHouse query.

    Args:
        query: SQL query string
        parameters: Query parameters

    Returns:
        Query results
    """
    client = get_clickhouse_client()
    return client.query(query, parameters=parameters or {})


def execute_command(command: str, parameters: dict[str, Any] | None = None) -> None:
    """
    Execute a ClickHouse command (INSERT, CREATE, etc.).

    Args:
        command: SQL command string
        parameters: Command parameters
    """
    client = get_clickhouse_client()
    client.command(command, parameters=parameters or {})


def insert_df(table: str, df: Any) -> None:
    """
    Insert pandas DataFrame into ClickHouse table.

    Args:
        table: Table name
        df: Pandas DataFrame
    """
    client = get_clickhouse_client()
    client.insert_df(table, df)


async def init_clickhouse() -> None:
    """Initialize and test ClickHouse connection."""
    client = get_clickhouse_client()
    # Test connection with simple query
    client.command("SELECT 1")


async def close_clickhouse() -> None:
    """Close ClickHouse connection."""
    global _client
    if _client is not None:
        _client.close()
        _client = None
