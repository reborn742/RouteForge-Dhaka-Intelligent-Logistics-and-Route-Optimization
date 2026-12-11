
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.geospatial.graph import (
    load_operating_boundary,
    load_road_graph,
)


router = APIRouter(tags=["Health"])

logger = logging.getLogger("routeforge")


def _dependency_unavailable(
    dependency: str,
    exc: Exception,
) -> HTTPException:
    """Log an unavailable dependency and return a safe HTTP 503."""
    logger.error(
        "Readiness dependency unavailable",
        extra={
            "event": "readiness_dependency_failed",
            "dependency": dependency,
            "error_type": type(exc).__name__,
        },
        exc_info=(type(exc), exc, exc.__traceback__),
    )

    messages = {
        "database": "Database is unavailable.",
        "road_graph": "Road graph is unavailable or invalid.",
        "operating_boundary": "Operating boundary is unavailable or invalid.",
    }

    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=messages[dependency],
    )


@router.get("/health")
def health_check() -> dict[str, str]:
    """Report whether the API process is responding."""
    settings = get_settings()

    return {
        "status": "ok",
        "application": settings.app_name,
        "environment": settings.app_env,
    }


@router.get("/ready")
def readiness_check(
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Verify that critical application dependencies are available."""
    settings = get_settings()

    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise _dependency_unavailable("database", exc) from exc

    try:
        load_road_graph()
    except Exception as exc:
        raise _dependency_unavailable("road_graph", exc) from exc

    try:
        load_operating_boundary()
    except Exception as exc:
        raise _dependency_unavailable("operating_boundary", exc) from exc

    return {
        "status": "ready",
        "application": settings.app_name,
        "database": "available",
        "road_graph": "available",
        "operating_boundary": "available",
    }
