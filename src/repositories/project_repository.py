from typing import List, Tuple, Optional
from .base_repository import BaseRepository
from core.config import Settings
from .db_schemes import Project
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.exc import IntegrityError
from sqlalchemy import select, func
import math

class ProjectRepository(BaseRepository):

    def __init__(self, db_client: async_sessionmaker[AsyncSession], settings: Settings):
        super().__init__(db_client=db_client, settings=settings)

        self.db_client = db_client
                

    async def create_project(self, project: Project) -> Project:
        """
        Create a new project in the database.

        Args:
            project (Project): The project data to be inserted.

        Returns:
            Project: The newly created project object.
        """
        try:

            async with self.db_client() as session:
                async with session.begin():
                    session.add(project)
                await session.refresh(project)
            return project
             
        except IntegrityError:
            raise ValueError(f"Project with id {project.project_id} already exists")

    async def get_project_or_create_one(self, project_id: int) -> Project:
        """
        Retrieve a project by ID or create a new one if it doesn't exist.

        Args:
            project_id (int): The ID of the project to retrieve or create.

        Returns:
            Project: The retrieved or newly created project object.
        """

        async with self.db_client() as session:
                query = select(Project).where(Project.project_id == project_id)
                result = await session.execute(query)
                project = result.scalar_one_or_none()
                if project is None:
                    project = await self.create_project(Project(project_id=project_id))

        return project
       

    async def get_project(self, project_id: int) -> Optional[Project]:
        """
        Retrieve a project by ID without creating it if it doesn't exist.
        """
        async with self.db_client() as session:
            query = select(Project).where(Project.project_id == project_id)
            project = await session.execute(query)
            project = project.scalar_one_or_none()

        return project

    async def get_all_projects(self, page: int=1, page_size: int=10) -> Tuple[List[Project], int]:
        """
        Retrieve all projects from the database.

        Args:
            page (int): The page number for pagination.
            page_size (int): The maximum number of projects to retrieve per page.

        Returns:
            tuple[List[Project], int]: A tuple containing the list of retrieved project objects and the total number of pages.
        """
        async with self.db_client() as session:

            total_documents = await session.execute(select(func.count(Project.project_id)))

            total_documents = total_documents.scalar_one()

            if total_documents == 0:
                return [], 0

            total_pages = math.ceil(total_documents / page_size)

            skip = (page - 1) * page_size

            query = select(Project).offset(skip).limit(page_size)

            projects = await session.execute(query)
            projects = projects.scalars().all()

        return list(projects), total_pages
    