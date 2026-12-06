from fastapi import APIRouter
from datetime import datetime, timezone

base_router = APIRouter(
    prefix="/api/v1",
    tags=["api_v1"],
)

@base_router.get("/")
async def welcome():
    return {
        "message": "Welcome to the FastAPI application!",
        "datetime": datetime.now(timezone.utc).isoformat()
    }
