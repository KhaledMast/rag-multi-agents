import asyncio
import logging

from controllers import NLPController
from core.celery_app import celery_app
from core.config import get_settings
from core.lifespan import managed_app_state
from repositories import ChunkRepository, ProjectRepository, ResponseSignal

logger = logging.getLogger(__name__)


@celery_app.task(
    bind=True,
    name="tasks.data_indexing.index_data_content",
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3, "countdown": 60},
)
def index_data_content(self, project_id: int, do_reset: int):
    logger.info(f"index_data_content started for project_id={project_id}")
    return asyncio.run(
        _index_data_content(
            task_instance=self,
            project_id=project_id,
            do_reset=do_reset,
        )
    )


async def _index_data_content(task_instance, project_id: int, do_reset: int):
    settings = get_settings()

    async with managed_app_state() as state:
        project_repository = ProjectRepository(
            db_client=state.db_client,
            settings=settings,
        )
        chunk_repository = ChunkRepository(
            db_client=state.db_client,
            settings=settings,
        )

        project = await project_repository.get_project(
            project_id=project_id
        )

        if not project:
            task_instance.update_state(
                state="FAILURE",
                meta={"signal": ResponseSignal.PROJECT_NOT_FOUND_ERROR.value},
            )
            raise Exception(f"No project found for project_id: {project_id}")

        nlp_controller = NLPController(
            vectordb_client=state.vectordb_client,
            generation_client=state.generation_client,
            embedding_client=state.embedding_client,
            reranking_client=state.reranking_client,
            template_parser=state.template_parser,
            settings=settings,
        )

        collection_name = nlp_controller.create_collection_name(
            project_id=project.project_id
        )

        await state.vectordb_client.create_collection(
            collection_name=collection_name,
            embedding_size=state.embedding_client.embedding_size,
            do_reset=bool(do_reset),
        )

        has_records = True
        page_no = 1
        inserted_items_count = 0

        while has_records:
            page_chunks = await chunk_repository.get_project_chunks(
                project_id=project.project_id,
                page_no=page_no,
            )

            if not page_chunks or len(page_chunks) == 0:
                has_records = False
                break

            page_no += 1
            chunks_ids = [c.chunk_id for c in page_chunks]

            is_inserted = await nlp_controller.index_into_vector_db(
                project=project,
                chunks=page_chunks,
                chunks_ids=chunks_ids,
            )

            if not is_inserted:
                task_instance.update_state(
                    state="FAILURE",
                    meta={"signal": ResponseSignal.INSERT_INTO_VECTORDB_ERROR.value},
                )
                raise Exception(
                    f"Cannot insert into vectorDB | project_id: {project_id}"
                )

            inserted_items_count += len(page_chunks)

        task_instance.update_state(
            state="SUCCESS",
            meta={"signal": ResponseSignal.INSERT_INTO_VECTORDB_SUCCESS.value},
        )

        logger.info(
            f"Vector indexing completed for project_id={project_id}: {inserted_items_count} items."
        )

        return {
            "signal": ResponseSignal.INSERT_INTO_VECTORDB_SUCCESS.value,
            "inserted_items_count": inserted_items_count,
        }
