from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_database_session
from app.modules.billing.usage import release_uncommitted_credits


async def database_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with get_database_session(request.app.state.settings) as session:
        try:
            yield session
        finally:
            await release_uncommitted_credits(session)
