from .base_repository import BaseRepository
from core.config import Settings
from .db_schemes import Asset
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy import select, delete
from sqlalchemy.exc import IntegrityError

class AssetRepository(BaseRepository):

    def __init__(self, db_client: async_sessionmaker[AsyncSession], settings: Settings):
        super().__init__(db_client=db_client, settings=settings)
                
        self.db_client = db_client

    async def create_asset(self, asset: Asset):

        try:
            async with self.db_client() as session:
                async with session.begin():
                    session.add(asset)
                await session.refresh(asset)
            return asset
        
        except IntegrityError:
            raise ValueError(f"Asset '{asset.asset_name}' already exists in project {asset.asset_project_id}")


    async def get_all_project_assets(self, asset_project_id: int, asset_type: str):

        async with self.db_client() as session:
            query = select(Asset).where(Asset.asset_project_id == asset_project_id, Asset.asset_type == asset_type)
            assets = await session.execute(query)
            assets = assets.scalars().all()

        return list(assets)

    async def get_asset_record(self, asset_project_id: int, asset_name: str):

        async with self.db_client() as session:
            query = select(Asset).where(Asset.asset_project_id == asset_project_id, Asset.asset_name == asset_name)
            asset = await session.execute(query)
            asset = asset.scalar_one_or_none()

        return asset