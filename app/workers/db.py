"""Shared async database helper for Celery worker tasks.

Each Celery task runs `asyncio.run()` which creates a fresh event loop, so we
cannot reuse the module-level engine from `app.core.database` (it is bound to
the FastAPI event loop).  Instead every task should use the context manager
below, which creates a *small* engine (pool_size=1, max_overflow=0) and
disposes it on exit.  This keeps the total connection count bounded: at most
one connection per concurrent task instead of the default 5 + 10 overflow.
"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings


@asynccontextmanager
async def worker_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield a short-lived async session backed by a single-slot pool.

    Usage inside a Celery task::

        async def _my_task_impl():
            async with worker_session() as db:
                result = await db.execute(...)
                await db.commit()
    """
    engine = create_async_engine(
        settings.database_url,
        echo=False,
        pool_size=1,
        max_overflow=0,
        pool_pre_ping=True,
        connect_args={"timeout": 10},
    )
    session_factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )
    try:
        async with session_factory() as session:
            yield session
    finally:
        await engine.dispose()
