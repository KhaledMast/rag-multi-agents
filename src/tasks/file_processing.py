import asyncio
import logging
from typing import Optional

from controllers import NLPController, ProcessController, ProjectController
from core.celery_app import celery_app
from core.config import get_settings
from core.lifespan import managed_app_state
from repositories import (
    AssetRepository,
    ChunkRepository,
    ProjectRepository,
    ResponseSignal,
)
from repositories.db_schemes import DataChunk
from repositories.enums.AssetTypeEnum import AssetTypeEnum
from services.idempotency_service import IdempotencyManager

logger = logging.getLogger(__name__)


@celery_app.task(
    bind=True,
    name="tasks.file_processing.process_project_files",
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3, "countdown": 60},
)
def process_project_files(
    self,
    project_id: int,
    file_id: Optional[str],
    chunk_size: int,
    overlap_size: int,
    do_reset: int,
):
    return asyncio.run(
        _process_project_files(
            task_instance=self,
            project_id=project_id,
            file_id=file_id,
            chunk_size=chunk_size,
            overlap_size=overlap_size,
            do_reset=do_reset,
        )
    )


async def _process_project_files(
    task_instance,
    project_id: int,
    file_id: Optional[str],
    chunk_size: int,
    overlap_size: int,
    do_reset: int,
):
    settings = get_settings()
    task_name = "tasks.file_processing.process_project_files"
    task_args = {
        "project_id": project_id,
        "file_id": file_id,
        "chunk_size": chunk_size,
        "overlap_size": overlap_size,
        "do_reset": do_reset,
    }

    async with managed_app_state() as state:
        idempotency_manager = IdempotencyManager(
            db_client=state.db_client,
            db_engine=state.db_engine,
        )

        should_execute, existing_task = await idempotency_manager.should_execute_task(
            task_name=task_name,
            task_args=task_args,
            celery_task_id=task_instance.request.id,
            task_time_limit=settings.CELERY_TASK_TIME_LIMIT,
        )

        if not should_execute and existing_task is not None:
            logger.warning(
                f"Skipping duplicate task {task_name} | status: {existing_task.status}"
            )
            return existing_task.result

        if existing_task is not None:
            await idempotency_manager.update_task_status(
                execution_id=existing_task.execution_id,
                status="PENDING",
            )
            task_record = existing_task
        else:
            task_record = await idempotency_manager.create_task_record(
                task_name=task_name,
                task_args=task_args,
                celery_task_id=task_instance.request.id,
            )

        await idempotency_manager.update_task_status(
            execution_id=task_record.execution_id,
            status="STARTED",
        )

        try:
            # Repositories (avec settings comme dans dependencies.py)
            project_repository = ProjectRepository(
                db_client=state.db_client, settings=settings
            )
            asset_repository = AssetRepository(
                db_client=state.db_client, settings=settings
            )
            chunk_repository = ChunkRepository(
                db_client=state.db_client, settings=settings
            )

            # Controllers (avec les mêmes dépendances que dependencies.py)
            project_controller = ProjectController(
                storage_service=state.storage_service
            )
            process_controller = ProcessController(
                project_controller=project_controller
            )
            nlp_controller = NLPController(
                vectordb_client=state.vectordb_client,
                generation_client=state.generation_client,
                embedding_client=state.embedding_client,
                reranking_client=state.reranking_client,
                template_parser=state.template_parser,
                settings=settings,
            )

            project = await project_repository.get_project_or_create_one(
                project_id=project_id
            )

            project_files_ids = {}
            if file_id:
                asset_record = await asset_repository.get_asset_record(
                    asset_project_id=project.project_id,
                    asset_name=file_id,
                )

                if asset_record is None:
                    result_payload = {"signal": ResponseSignal.FILE_ID_ERROR.value}
                    await idempotency_manager.update_task_status(
                        execution_id=task_record.execution_id,
                        status="FAILURE",
                        result=result_payload,
                    )
                    return result_payload

                project_files_ids = {
                    asset_record.asset_id: asset_record.asset_name
                }
            else:
                project_files = await asset_repository.get_all_project_assets(
                    asset_project_id=project.project_id,
                    asset_type=AssetTypeEnum.FILE.value,
                )
                project_files_ids = {
                    record.asset_id: record.asset_name
                    for record in project_files
                }

            if len(project_files_ids) == 0:
                result_payload = {"signal": ResponseSignal.NO_FILES_ERROR.value}
                await idempotency_manager.update_task_status(
                    execution_id=task_record.execution_id,
                    status="FAILURE",
                    result=result_payload,
                )
                return result_payload

            if do_reset == 1:
                collection_name = nlp_controller.create_collection_name(
                    project_id=project.project_id
                )
                await nlp_controller.vectordb_client.delete_collection(
                    collection_name=collection_name
                )
                await chunk_repository.delete_chunks_by_project_id(
                    project_id=project.project_id
                )

            no_records = 0
            no_files = 0

            for asset_id, current_file_id in project_files_ids.items():
                file_content = process_controller.get_file_content(
                    project_id=project_id,
                    file_id=current_file_id,
                )

                if file_content is None:
                    logger.error(f"Error while reading file: {current_file_id}")
                    continue

                file_chunks = process_controller.process_file_content(
                    file_content=file_content,
                    chunk_size=chunk_size,
                    overlap_size=overlap_size,
                )

                if file_chunks is None or len(file_chunks) == 0:
                    logger.error(f"No chunks generated for file_id: {current_file_id}")
                    continue

                file_chunks_records = [
                    DataChunk(
                        chunk_text=chunk.page_content,
                        chunk_metadata=chunk.metadata,
                        chunk_order=i + 1,
                        chunk_project_id=project.project_id,
                        chunk_asset_id=asset_id,
                    )
                    for i, chunk in enumerate(file_chunks)
                ]

                no_records += await chunk_repository.insert_many_chunks(
                    chunks=file_chunks_records
                )
                no_files += 1

            result_payload = {
                "signal": ResponseSignal.PROCESSING_SUCCESS.value,
                "inserted_chunks": no_records,
                "processed_files": no_files,
                "project_id": no_records,
                "do_reset": no_files,
            }

            await idempotency_manager.update_task_status(
                execution_id=task_record.execution_id,
                status="SUCCESS",
                result=result_payload,
            )

            logger.info(
                f"Processing completed for project {project_id}: {no_records} chunks from {no_files} files."
            )
            return result_payload

        except Exception as e:
            logger.exception(f"Unexpected error in process_project_files: {e}")
            await idempotency_manager.update_task_status(
                execution_id=task_record.execution_id,
                status="FAILURE",
                result={
                    "signal": ResponseSignal.PROCESSING_FAILED.value,
                    "error": str(e),
                },
            )
            raise