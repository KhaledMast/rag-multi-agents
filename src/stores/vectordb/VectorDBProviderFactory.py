from .providers import QdrantDBProvider, PGVectorProvider
from .VectorDBEnums import VectorDBEnums
from services.file_storage_service import FileStorageService
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

class VectorDBProviderFactory:

    def __init__(self, db_client: async_sessionmaker[AsyncSession], storage_service: FileStorageService, settings):
        self.config = settings
        self.storage = storage_service 
        self.db_client = db_client
        self._providers = {
            VectorDBEnums.QDRANT.value: self._create_qdrant,
            VectorDBEnums.PGVECTOR.value: self._create_pgvector,
        }

    
    def create(self, provider: str):
        if not provider:
            return None
        provider_key = provider.strip().upper()
        if provider_key not in self._providers:
            return None
        return self._providers[provider_key]()


    def _create_qdrant(self):
        qdrant_db_client = self.config.QDRANT_URL or self.storage.get_database_path(db_name=self.config.VECTOR_DB_PATH)
        return QdrantDBProvider(
            db_client=qdrant_db_client,
            distance_method=self.config.VECTOR_DB_DISTANCE_METHOD,
            default_vector_size=self.config.EMBEDDING_MODEL_SIZE,
            index_threshold=self.config.VECTOR_DB_PGVEC_INDEX_THRESHOLD,
        )

    def _create_pgvector(self):
        return PGVectorProvider(
            db_client=self.db_client,
            distance_method=self.config.VECTOR_DB_DISTANCE_METHOD,
            default_vector_size=self.config.EMBEDDING_MODEL_SIZE,
            index_threshold=self.config.VECTOR_DB_PGVEC_INDEX_THRESHOLD,
        )