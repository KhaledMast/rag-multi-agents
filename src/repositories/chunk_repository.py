from typing import List, Optional
from .base_repository import BaseRepository
from .db_schemes import DataChunk
from core.config import Settings
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy import select, delete, func
from sqlalchemy.exc import IntegrityError
from bson.objectid import ObjectId

class ChunkRepository(BaseRepository):

    def __init__(self, db_client: async_sessionmaker[AsyncSession], settings: Settings):
        super().__init__(db_client=db_client, settings=settings)
               
        self.db_client = db_client


    async def create_chunk(self, chunk: DataChunk) -> DataChunk:
        """
        Create a new data chunk in the database.

        Args:
            chunk (DataChunk): The data chunk to be inserted.

        Returns:
            DataChunk: The newly created data chunk object.
        """
        try:

            async with self.db_client() as session:
                async with session.begin():
                    session.add(chunk)
                await session.refresh(chunk)
            return chunk
        
        except IntegrityError as e :
            raise ValueError(
                f"Failed to create chunk (invalid project_id={chunk.chunk_project_id}, "
                f"asset_id={chunk.chunk_asset_id}): {e}"
            )

    async def get_chunk(self, chunk_id: int) -> Optional[DataChunk]:
        """
        Retrieve a data chunk by its chunk ID.

        Args:
            chunk_id (int): The ID of the data chunk to retrieve.

        Returns:
            DataChunk: The retrieved data chunk object.
        """
        async with self.db_client() as session:
            query = select(DataChunk).where(DataChunk.chunk_id == chunk_id)
            chunk = await session.execute(query)
            chunk = chunk.scalar_one_or_none()

        return chunk

    async def insert_many_chunks(self, chunks: List[DataChunk], batch_size: int = 1000) -> int:
        """
        Insert multiple data chunks into the database.

        Args:
            chunks (List[DataChunk]): A list of data chunk objects to be inserted.

        Returns:
            int: The number of data chunk objects that were inserted.
        """
        if not chunks:
            return 0

        async with self.db_client() as session:
            async with session.begin():
                for i in range(0, len(chunks), batch_size):
                    batch = chunks[i:i + batch_size]
                    session.add_all(batch)

        return len(chunks)

    async def delete_chunks_by_project_id(self, project_id: int) -> int:
        async with self.db_client() as session:
            async with session.begin():
                result = await session.execute(
                    delete(DataChunk).where(DataChunk.chunk_project_id == project_id)
                )

        return result.rowcount


    async def get_project_chunks(self, project_id: int, page_no: int=1, page_size: int=50):

        async with self.db_client() as session:
            query = select(DataChunk).where(DataChunk.chunk_project_id == project_id).order_by(DataChunk.chunk_order).offset((page_no - 1) * page_size).limit(page_size)
            chunks = await session.execute(query)
            chunks = chunks.scalars().all()

        return list(chunks)

    async def get_total_chunks_count(self, project_id: ObjectId):
        total_count = 0
        async with self.db_client() as session:
            query = select(func.count(DataChunk.chunk_id)).where(DataChunk.chunk_project_id == project_id)
            records_count = await session.execute(query)
            total_count = records_count.scalar()
        
        return total_count