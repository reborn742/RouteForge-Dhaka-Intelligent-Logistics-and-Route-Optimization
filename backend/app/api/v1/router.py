
from fastapi import APIRouter

from app.api.v1.endpoints import (
    analytics,
    auth,
    deliveries,
    dispatch,
    fleet,
    health,
    locations,
    operator_assignments,
    routing,
    users,
)


api_router = APIRouter()

api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(operator_assignments.router)
api_router.include_router(locations.router)
api_router.include_router(routing.router)
api_router.include_router(fleet.router)
api_router.include_router(deliveries.router)
api_router.include_router(dispatch.router)
api_router.include_router(analytics.router)
