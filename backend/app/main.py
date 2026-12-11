
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging_config import configure_logging
from app.geospatial.graph import (
    find_nearest_node,
    load_operating_boundary,
    load_road_graph,
)


settings = get_settings()

configure_logging(debug=settings.debug)

logger = logging.getLogger("routeforge")


def _initialize_geospatial_resources() -> None:
    """Load and warm all geospatial resources before serving requests."""
    started_at = time.perf_counter()

    logger.info(
        "Geospatial resource initialization started",
        extra={"event": "geospatial_initialization_started"},
    )

    boundary = load_operating_boundary()
    graph = load_road_graph()

    # Building the spatial index is lazy. A nearest-node lookup using
    # an existing graph node forces its construction during startup.
    first_node_id, first_node_attributes = next(
        iter(graph.nodes(data=True))
    )

    latitude = float(first_node_attributes["y"])
    longitude = float(first_node_attributes["x"])

    find_nearest_node(
        graph,
        latitude,
        longitude,
    )

    duration_ms = round(
        (time.perf_counter() - started_at) * 1000,
        2,
    )

    logger.info(
        "Geospatial resources initialized",
        extra={
            "event": "geospatial_initialization_completed",
            "duration_ms": duration_ms,
            "graph_nodes": graph.number_of_nodes(),
            "graph_edges": graph.number_of_edges(),
            "boundary_type": boundary.geom_type,
            "warmup_node_id": str(first_node_id),
        },
    )


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Initialize required resources before accepting application traffic."""
    logger.info(
        "RouteForge application startup initiated",
        extra={"event": "application_startup_started"},
    )

    await asyncio.to_thread(
        _initialize_geospatial_resources
    )

    logger.info(
        "RouteForge application startup completed",
        extra={"event": "application_startup_completed"},
    )

    yield

    logger.info(
        "RouteForge application shutdown initiated",
        extra={"event": "application_shutdown"},
    )


app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
    version="0.1.0",
    description="Intelligent logistics and route optimization platform.",
    lifespan=lifespan,
)


@app.middleware("http")
async def request_logging_middleware(
    request: Request,
    call_next,
):
    """Log HTTP requests without recording sensitive request data."""
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id

    started_at = time.perf_counter()
    status_code = 500

    try:
        response = await call_next(request)
        status_code = response.status_code

        response.headers["X-Request-ID"] = request_id

        return response

    finally:
        duration_ms = round(
            (time.perf_counter() - started_at) * 1000,
            2,
        )

        logger.info(
            "HTTP request completed",
            extra={
                "event": "http_request",
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": status_code,
                "duration_ms": duration_ms,
            },
        )


@app.exception_handler(Exception)
async def unexpected_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    """Log unexpected exceptions without exposing internal details."""
    request_id = getattr(
        request.state,
        "request_id",
        "unknown",
    )

    logger.exception(
        "Unhandled application exception",
        extra={
            "event": "unhandled_exception",
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": 500,
        },
    )

    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error.",
            "request_id": request_id,
        },
        headers={
            "X-Request-ID": request_id,
        },
    )


app.include_router(
    api_router,
    prefix=settings.api_v1_prefix,
)


@app.get("/", tags=["Root"])
def root() -> dict[str, str]:
    return {
        "application": settings.app_name,
        "message": "RouteForge API is running.",
        "documentation": "/docs",
    }
