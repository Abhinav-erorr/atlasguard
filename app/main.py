"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.routes import router as v1_router
from app.config import get_settings
from app.db import engine
from app.errors import (
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)

_DEMO_PAGE = Path(__file__).parent / "static" / "index.html"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Dispose of the database connection pool when the app shuts down."""

    try:
        yield
    finally:
        await engine.dispose()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""

    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        debug=settings.debug,
        version="0.3.0",
        lifespan=lifespan,
    )
    application.add_exception_handler(StarletteHTTPException, http_exception_handler)
    application.add_exception_handler(RequestValidationError, validation_exception_handler)
    application.add_exception_handler(Exception, unhandled_exception_handler)

    @application.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        """Return service readiness."""

        return {"status": "ok"}

    @application.get("/", include_in_schema=False)
    async def home() -> FileResponse:
        """Serve the guided project walkthrough."""

        return FileResponse(_DEMO_PAGE, media_type="text/html")

    application.include_router(v1_router, prefix="/api/v1")
    return application


app = create_app()
