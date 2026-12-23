import asyncio

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

# Requests handled at once. Each holds one connection while it waits for a thread,
# so letting in more than the pool can serve would lock everything up. The rest of
# the pool is for the background loops.
MAX_REQUESTS = 25

engine = create_engine(settings.database_url, pool_pre_ping=True, pool_size=10, max_overflow=MAX_REQUESTS)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


class RequestGate:
    """Queues requests above the limit, instead of letting them wait for each other."""

    def __init__(self, app, limit: int = MAX_REQUESTS):
        self.app = app
        self.slots = asyncio.Semaphore(limit)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] == "/api/health":
            return await self.app(scope, receive, send)
        async with self.slots:
            await self.app(scope, receive, send)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
