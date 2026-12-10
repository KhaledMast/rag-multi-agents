import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from repositories.db_schemes import CeleryTaskExecution


class IdempotencyManager:
    def __init__(
        self,
        db_client: async_sessionmaker[AsyncSession],
        db_engine: Optional[AsyncEngine] = None,
    ):
        self.db_client = db_client
        self.db_engine = db_engine

    def create_args_hash(self, task_name: str, task_args: dict) -> str:
        combined_data = {
            **task_args,
            "task_name": task_name,
        }
        json_string = json.dumps(combined_data, sort_keys=True, default=str)
        return hashlib.sha256(json_string.encode("utf-8")).hexdigest()

    async def create_task_record(
        self,
        task_name: str,
        task_args: dict,
        celery_task_id: Optional[str] = None,
    ) -> CeleryTaskExecution:
        """Create a new task execution record."""
        args_hash = self.create_args_hash(task_name, task_args)
        parsed_task_id = (
            uuid.UUID(celery_task_id)
            if isinstance(celery_task_id, str)
            else celery_task_id
        )

        task_record = CeleryTaskExecution(
            task_name=task_name,
            task_args_hash=args_hash,
            task_args=task_args,
            celery_task_id=parsed_task_id,
            status="PENDING",
            started_at=datetime.now(timezone.utc),
        )

        async with self.db_client() as session:
            session.add(task_record)
            await session.commit()
            await session.refresh(task_record)
            return task_record

    async def update_task_status(
        self,
        execution_id: int,
        status: str,
        result: Optional[dict] = None,
    ) -> None:
        """Update task status and result."""
        async with self.db_client() as session:
            task_record = await session.get(CeleryTaskExecution, execution_id)
            if task_record:
                task_record.status = status
                if result is not None:
                    task_record.result = result
                if status in ("SUCCESS", "FAILURE"):
                    task_record.completed_at = datetime.now(timezone.utc)
                await session.commit()

    async def get_existing_task(
        self,
        task_name: str,
        task_args: dict,
        celery_task_id: str,
    ) -> Optional[CeleryTaskExecution]:
        """Retrieve the most recent execution matching task_name and task_args."""
        args_hash = self.create_args_hash(task_name, task_args)

        async with self.db_client() as session:
            stmt = (
                select(CeleryTaskExecution)
                .where(
                    CeleryTaskExecution.celery_task_id == celery_task_id,
                    CeleryTaskExecution.task_name == task_name,
                    CeleryTaskExecution.task_args_hash == args_hash,
                )
                .order_by(CeleryTaskExecution.created_at.desc())
                .limit(1)
            )
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def should_execute_task(
        self,
        task_name: str,
        task_args: dict,
        celery_task_id: str,
        task_time_limit: int = 600,
    ) -> tuple[bool, Optional[CeleryTaskExecution]]:
        """
        Check if task should be executed or return existing result.
        Returns (should_execute, existing_task_or_none).
        """
        existing_task = await self.get_existing_task(task_name, task_args, celery_task_id)

        if not existing_task:
            return True, None

        if existing_task.status == "SUCCESS":
            return False, existing_task

        if existing_task.status in ("PENDING", "STARTED", "RETRY"):
            if existing_task.started_at:
                started_at = existing_task.started_at
                if started_at.tzinfo is None:
                    started_at = started_at.replace(tzinfo=timezone.utc)

                time_elapsed = (datetime.now(timezone.utc) - started_at).total_seconds()
                if time_elapsed > (task_time_limit + 60):
                    return True, existing_task
            return False, existing_task

        # Re-execute if previous task ended in FAILURE
        return True, existing_task

    async def cleanup_old_tasks(self, time_retention: int = 86400) -> int:
        """Delete old task records older than time_retention seconds."""
        cutoff_time = datetime.now(timezone.utc) - timedelta(seconds=time_retention)

        async with self.db_client() as session:
            stmt = delete(CeleryTaskExecution).where(
                CeleryTaskExecution.created_at < cutoff_time
            )
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount or 0