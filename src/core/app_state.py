from dataclasses import dataclass
from services.file_storage_service import FileStorageService
from stores.llm.LLMInterface import LLMInterface
from stores.llm.templates.template_parser import TemplateParser
from stores.vectordb.VectorDBInterface import VectorDBInterface 
from sqlalchemy.ext.asyncio import AsyncSession, AsyncEngine, async_sessionmaker


@dataclass
class AppState:
    """It groups together all the shared resources of the RAG app"""
    storage_service: FileStorageService
    db_engine: AsyncEngine
    db_client: async_sessionmaker[AsyncSession]
    generation_client: LLMInterface
    embedding_client: LLMInterface
    reranking_client: LLMInterface
    vectordb_client: VectorDBInterface
    template_parser: TemplateParser

    async def shutdown(self) -> None:
        await self.db_engine.dispose()
        if self.vectordb_client is not None:
            await self.vectordb_client.disconnect()
            