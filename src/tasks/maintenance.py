import asyncio
import logging

from core.celery_app import celery_app
from core.lifespan import managed_app_state
from services.idempotency_service import IdempotencyManager

logger = logging.getLogger(__name__)


@celery_app.task(
    bind=True,
    name="tasks.maintenance.clean_celery_executions_table",
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3, "countdown": 60},
)
def clean_celery_executions_table(self, time_retention: int = 86400):
    return asyncio.run(
        _clean_celery_executions_table(
            task_instance=self,
            time_retention=time_retention,
        )
    )


async def _clean_celery_executions_table(
    task_instance,
    time_retention: int = 86400,
) -> dict:
    async with managed_app_state() as state:
        idempotency_manager = IdempotencyManager(
            db_client=state.db_client,
            db_engine=state.db_engine,
        )

        deleted_count = await idempotency_manager.cleanup_old_tasks(
            time_retention=time_retention
        )

        logger.info(
            f"Maintenance task {task_instance.request.id}: cleaned up {deleted_count} old execution records."
        )

        return {
            "status": "SUCCESS",
            "deleted_records": deleted_count,
        }
