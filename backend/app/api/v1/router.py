
from fastapi import APIRouter

from app.api.v1.endpoints import (
    analytics,
    deliveries,
    dispatch,
    fleet,
    health,
    locations,
    routing,
)


api_router = APIRouter()

api_router.include_router(health.router)
api_router.include_router(locations.router)
api_router.include_router(routing.router)
api_router.include_router(fleet.router)
api_router.include_router(deliveries.router)
api_router.include_router(dispatch.router)
api_router.include_router(analytics.router)
