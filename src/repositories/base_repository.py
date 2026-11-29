from core.config import Settings
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

class BaseRepository:
    def __init__(self, db_client: async_sessionmaker[AsyncSession], settings: Settings):
        self.db_client = db_client
        self.settings = settings
        