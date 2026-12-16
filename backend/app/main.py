"""FastAPI entrypoint for DisputeIQ."""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.api.routes_demo import router as demo_router
from app.api.routes_disputes import router as disputes_router
from app.config import get_settings
from app.db.init_db import ensure_seeded

logger = logging.getLogger(__name__)

SIMULATION_NOTICE = (
    "All orders, customers, banks, and chargeback outcomes in DisputeIQ are simulated. "
    "Nothing is sent to any real bank."
)


class HealthResponse(BaseModel):
    """Health check payload."""

    status: str
    service: str
    environment: str
    groq_model: str
    hindsight_configured: bool
    groq_configured: bool
    simulation_notice: str


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if os.getenv("DISPUTEIQ_SKIP_STARTUP_DB") != "1":
            try:
                await ensure_seeded()
            except Exception as exc:
                logger.warning("Startup DB auto-seed skipped (%s: %s)", type(exc).__name__, exc)
        yield

    app = FastAPI(
        title="DisputeIQ API",
        version="0.1.0",
        description=(
            "Chargeback decisioning agent with Hindsight persistent memory (simulated data)."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(disputes_router)
    app.include_router(demo_router)

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    async def health() -> HealthResponse:
        """Return service readiness and non-secret configuration flags."""
        return HealthResponse(
            status="ok",
            service="disputeiq-backend",
            environment=settings.app_env,
            groq_model=settings.groq_model,
            hindsight_configured=bool(
                settings.hindsight_api_key
                and not settings.hindsight_api_key.startswith("your_")
            ),
            groq_configured=bool(
                settings.groq_api_key
                and not settings.groq_api_key.startswith("your_")
            ),
            simulation_notice=SIMULATION_NOTICE,
        )

    return app


app = create_app()
