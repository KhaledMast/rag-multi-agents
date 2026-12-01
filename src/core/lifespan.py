import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from core.app_state import AppState
from core.config import get_settings
from services.file_storage_service import FileStorageService
from stores.llm.LLMProviderFactory import LLMProviderFactory
from stores.llm.templates.template_parser import TemplateParser
from stores.vectordb.VectorDBProviderFactory import VectorDBProviderFactory
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

logger = logging.getLogger("uvicorn.error")


class AppLifespan:

    async def build_state(self) -> AppState:
        settings = get_settings()

        storage_service = FileStorageService()

        postgres_url = (
            f"postgresql+asyncpg://{settings.POSTGRES_USERNAME}:{settings.POSTGRES_PASSWORD}"
            f"@{settings.POSTGRES_HOST}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DATABASE}"
        )

        db_engine = create_async_engine(postgres_url, echo=False)

        db_client = async_sessionmaker(
            bind=db_engine,
            expire_on_commit=False,
        )
        
        # mongodb_client = AsyncIOMotorClient(settings.MONGODB_URL) // mongo_conn
        # mongodb_database = mongodb_client[settings.MONGODB_DATABASE] // db_client
        # await ensure_database_indexes(mongodb_client, settings.MONGODB_DATABASE)

        llm_provider_factory = LLMProviderFactory(settings)

        generation_client = llm_provider_factory.create(provider=settings.GENERATION_BACKEND)
        generation_client.set_generation_model(model_id=settings.GENERATION_MODEL_ID)

        embedding_client = llm_provider_factory.create(provider=settings.EMBEDDING_BACKEND)
        embedding_client.set_embedding_model(
            model_id=settings.EMBEDDING_MODEL_ID,
            embedding_size=settings.EMBEDDING_MODEL_SIZE,
        )

        reranking_client = llm_provider_factory.create(provider=settings.RERANK_BACKEND)
        reranking_client.set_rerank_model(model_id=settings.RERANK_MODEL_ID)

        vectordb_provider_factory = VectorDBProviderFactory(
            db_client=db_client,
            storage_service=storage_service,
            settings=settings,
        )
        vectordb_client = vectordb_provider_factory.create(provider=settings.VECTOR_DB_BACKEND)
        if vectordb_client is not None:
            await vectordb_client.connect()

        template_parser = TemplateParser()

        return AppState(
            storage_service=storage_service,
            db_engine=db_engine,
            db_client=db_client,
            generation_client=generation_client,
            embedding_client=embedding_client,
            reranking_client=reranking_client,
            vectordb_client=vectordb_client,
            template_parser=template_parser,
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    manager = AppLifespan()

    try:
        app.state.app_state = await manager.build_state()
    except Exception as e:
        logger.error(f"Critical error occurred while starting the application: {e}")
        raise

    yield

    await app.state.app_state.shutdown()
    logger.info("Application shut down cleanly.")
