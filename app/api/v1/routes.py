"""Version 1 API routes."""

from fastapi import APIRouter

from app.api.v1.demo import router as demo_router
from app.api.v1.lineage import router as lineage_router
from app.api.v1.schemas import router as schemas_router

router = APIRouter()
router.include_router(schemas_router)
router.include_router(lineage_router)
router.include_router(demo_router)


@router.get("/health", tags=["health"])
async def versioned_health() -> dict[str, str]:
    """Return service readiness for the versioned API."""

    return {"status": "ok"}
