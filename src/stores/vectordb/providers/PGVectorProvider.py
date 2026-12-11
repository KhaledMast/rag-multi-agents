from ..VectorDBInterface import VectorDBInterface
from ..VectorDBEnums import (DistanceMethodEnums, PgVectorTableSchemeEnums, 
                             PgVectorDistanceMethodEnums, PgVectorIndexTypeEnums)
import logging, json
from typing import List
from repositories.db_schemes import RetrievedDocument
from sqlalchemy import text as sql_text

class PGVectorProvider(VectorDBInterface):

    def __init__(self, db_client, default_vector_size: int = 786, 
                 distance_method: str = None, index_threshold: int = 100):

        self.db_client = db_client
        self.distance_method = distance_method
        self.default_vector_size = default_vector_size
        self.index_threshold = index_threshold

        if distance_method == DistanceMethodEnums.COSINE.value:
            self.distance_method = PgVectorDistanceMethodEnums.COSINE.value
        elif distance_method == DistanceMethodEnums.DOT.value:
            self.distance_method = PgVectorDistanceMethodEnums.DOT.value
        else:
            self.distance_method = PgVectorDistanceMethodEnums.COSINE.value

        self.pgvector_table_prefix = PgVectorTableSchemeEnums._PREFIX.value

        self.logger = logging.getLogger("uvicorn")
        self.default_index_name = lambda collection_name: f"{collection_name}_vector_idx"


    async def connect(self):
        try:
            async with self.db_client() as session:
                async with session.begin():
                    await session.execute(sql_text("create extension if not exists vector;"))
        except Exception as e:
            self.logger.error(f"Failed to connect to PostgreSQL database: {e}")
            raise e
        
    async def disconnect(self):
        pass
    
    async def is_collection_existed(self, collection_name: str) -> bool:
        record = None
        async with self.db_client() as session:
            async with session.begin():
                query = sql_text('SELECT * From pg_tables WHERE tablename = :collection_name')
                results = await session.execute(query, {"collection_name": collection_name})
                record = results.scalar_one_or_none()
        return record
    
    async def list_all_collections(self) -> List:
        records = []
        async with self.db_client() as session:
            async with session.begin():
                query = sql_text('SELECT tablename From pg_tables WHERE tablename LIKE :prefix')
                results = await session.execute(query, {"prefix": f"{self.pgvector_table_prefix}%"}})
                records = results.scalars().all()
        return records

    async def get_collection_info(self, collection_name: str) -> dict:
        async with self.db_client() as session:
            async with session.begin():
                
                query_info = sql_text('''
                    SELECT schemaname, tablename, tableowner, tablespace, hasindexes
                    FROM pg_tables
                    WHERE tablename = :collection_name
                ''')

                result_info = await session.execute(query_info, {"collection_name": collection_name})

                table_data = result_info.fetchone()

                if not table_data:
                    return None

                query_count = sql_text(f'''
                    SELECT COUNT(*)
                    FROM {collection_name}
                ''')
                
                result_count = await session.execute(query_count)
               
                return {
                    "table_info": dict(table_data._mapping),
                    "record_count": result_count.scalar()
                }
    
    async def delete_collection(self, collection_name: str):
        async with self.db_client() as session:
            self.logger.info(f"Deleting collection: {collection_name}")
            async with session.begin():
                query = sql_text(f'DROP TABLE IF EXISTS "{collection_name}"')
                await session.execute(query)

        return True

    async def create_collection(self, collection_name: str, 
                                embedding_size: int,
                                do_reset: bool = False):
        if do_reset:
            _ = await self.delete_collection(collection_name=collection_name)

        is_collection_existed = await self.is_collection_existed(collection_name)

        if not is_collection_existed:
            self.logger.info(f"Creating collection: {collection_name} with embedding size: {embedding_size}")
            
            async with self.db_client() as session:
                async with session.begin():
                    query = sql_text(
                        f'CREATE TABLE {collection_name} ('
                            f'{PgVectorTableSchemeEnums.ID.value} bigserial PRIMARY KEY,'
                            f'{PgVectorTableSchemeEnums.TEXT.value} text, '
                            f'{PgVectorTableSchemeEnums.VECTOR.value} vector({embedding_size}), '
                            f"{PgVectorTableSchemeEnums.METADATA.value} jsonb DEFAULT '{{}}', "
                            f'{PgVectorTableSchemeEnums.CHUNK_ID.value} integer, '
                            f' FOREIGN KEY ({PgVectorTableSchemeEnums.CHUNK_ID.value}) REFERENCES chunks(chunk_id)'
                        ');'
                    )
                    await session.execute(query)
            return True
        return False

    async def is_index_existed(self, collection_name: str) -> bool:
        index_name = self.default_index_name(collection_name)
        async with self.db_client() as session:
            async with session.begin():

                query = sql_text('''
                    SELECT 1 
                    FROM pg_indexes 
                    WHERE tablename = :collection_name 
                    AND indexname = :index_name
                ''')

                result = await session.execute(query, {"collection_name": collection_name, "index_name": index_name})
                record = result.scalar_one_or_none()

        return bool(record)

    async def create_vector_index(self, collection_name: str, index_type: str = PgVectorIndexTypeEnums.HNSW.value):
        is_index_existed = await self.is_index_existed(collection_name=collection_name)

        if is_index_existed:
            return False

        async with self.db_client() as session:
            async with session.begin():

                query = sql_text(f'SELECT COUNT(*) FROM {collection_name}')
                result = await session.execute(query)
                records_count = result.scalar_one()

                if records_count < self.index_threshold:
                    return False

                self.logger.info(f"START: Creating vector index for collection: {collection_name}")

                index_name = self.default_index_name(collection_name=collection_name)
                query_index = sql_text(
                    f'CREATE INDEX {index_name} ON {collection_name} '
                    f'USING {index_type} ({PgVectorTableSchemeEnums.VECTOR.value} {self.distance_method})'
                )
                await session.execute(query_index)

                self.logger.info(f"END: Creating vector index for collection: {collection_name}")

    async def reset_vector_index(self, collection_name: str, index_type: str = PgVectorIndexTypeEnums.HNSW.value) -> bool:
        index_name = self.default_index_name(collection_name=collection_name)

        async with self.db_client() as session:
            async with session.begin():
                query = sql_text(f'DROP INDEX IF EXISTS {index_name}')
                await session.execute(query)

        return await self.create_vector_index(collection_name=collection_name, index_type=index_type)

    async def insert_one(self, collection_name: str, text: str, vector: list,
                         metadata: dict = None, 
                         record_id: str = None):
        
        is_collection_existed = await self.is_collection_existed(collection_name)

        if not is_collection_existed:
            self.logger.error(f"Can not insert new record to non-existed collection: {collection_name}")
            return False

        if not record_id:
            self.logger.error(f"Record ID is required for inserting into collection: {collection_name}")
            return False

        async with self.db_client() as session:
            async with session.begin():                
                query = sql_text(
                    f'INSERT INTO {collection_name} ('
                        f'{PgVectorTableSchemeEnums.TEXT.value}, '
                        f'{PgVectorTableSchemeEnums.VECTOR.value}, '
                        f'{PgVectorTableSchemeEnums.METADATA.value}, '
                        f'{PgVectorTableSchemeEnums.CHUNK_ID.value}'
                    ') VALUES ('
                        ':text, '
                        ':vector, '
                        ':metadata, '
                        ':chunk_id'
                    ')'
                )
                await session.execute(query, {
                    "text": text,
                    "vector": "[" + ",".join([ str(v) for v in vector ]) + "]",
                    "metadata": json.dumps(metadata) if metadata else '{}',
                    "chunk_id": record_id
                })

        await self.create_vector_index(collection_name=collection_name)

        return True

    async def insert_many(self, collection_name: str, texts: list, 
                            vectors: list, metadata: list = None, 
                            record_ids: list = None, batch_size: int = 50):

        is_collection_existed = await self.is_collection_existed(collection_name)

        if not is_collection_existed:
            self.logger.error(f"Can not insert new record to non-existed collection: {collection_name}")
            return False

        if len(vectors) != len(record_ids) or len(vectors) != len(texts):
            self.logger.error(f"Length of vectors, record_ids, and texts must be the same.")
            return False

        if not metadata or len(metadata) == 0:
            metadata = [None] * len(texts)

        async with self.db_client() as session:
            async with session.begin():
                for i in range(0, len(texts), batch_size):
                    batch_end = i + batch_size
                    batch_texts = texts[i:batch_end]
                    batch_vectors = vectors[i:batch_end]
                    batch_metadata = metadata[i:batch_end]
                    batch_record_ids= record_ids[i:batch_end]

                    values = []

                    for _text, _vector, _metadata, _record_id in zip(batch_texts, batch_vectors, batch_metadata, batch_record_ids):
                        values.append({
                            "text": _text,
                            "vector": "[" + ",".join([ str(v) for v in _vector ]) + "]",
                            "metadata": json.dumps(_metadata) if _metadata else '{}',
                            "chunk_id": _record_id
                        })

                    query = sql_text(
                        f'INSERT INTO {collection_name} ('
                            f'{PgVectorTableSchemeEnums.TEXT.value}, '
                            f'{PgVectorTableSchemeEnums.VECTOR.value}, '
                            f'{PgVectorTableSchemeEnums.METADATA.value}, '
                            f'{PgVectorTableSchemeEnums.CHUNK_ID.value})'
                            f'VALUES (:text, :vector, :metadata, :chunk_id)'
                    )

                    await session.execute(query, values)

        await self.create_vector_index(collection_name=collection_name)

        return True

    async def search_by_vector(self, collection_name: str, vector: list, limit: int = 5):

        is_collection_existed = await self.is_collection_existed(collection_name)

        if not is_collection_existed:
            self.logger.error(f"Can not search in non-existed collection: {collection_name}")
            return []

        vector_str = "[" + ",".join([ str(v) for v in vector ]) + "]"

        async with self.db_client() as session:
            async with session.begin():
                query = sql_text(f"""
                    SELECT {PgVectorTableSchemeEnums.TEXT.value} AS text,
                        {PgVectorTableSchemeEnums.METADATA.value} AS metadata,
                        1 - ({PgVectorTableSchemeEnums.VECTOR.value} <=> :vector) AS score
                    FROM {collection_name}
                    ORDER BY {PgVectorTableSchemeEnums.VECTOR.value} <=> :vector
                    LIMIT :limit
                """)

                results = await session.execute(query, {"vector": vector_str, "limit": limit})
                records = results.fetchall()

        retrieved_documents = []
        for record in records:
            raw_metadata = record.metadata
            if isinstance(raw_metadata, str):
                parsed_metadata = json.loads(raw_metadata)
            else:
                parsed_metadata = raw_metadata if raw_metadata else {}

            retrieved_documents.append(
                RetrievedDocument(
                    text=record.text,
                    score=record.score,
                    metadata=parsed_metadata
                )
            )

        return retrieved_documents
