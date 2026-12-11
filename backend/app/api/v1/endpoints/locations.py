
from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.api.v1.dependencies import require_roles
from app.core.config import get_settings
from app.geospatial.graph import (
    GRAPH_PATH,
    find_nearest_node,
    is_within_operating_area,
    load_operating_boundary,
    load_road_graph,
)


router = APIRouter(
    prefix="/locations",
    tags=["Locations"],
    dependencies=[
        Depends(require_roles("admin", "dispatcher")),
    ],
)

NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"

MAX_RESULTS = 5
MAX_SNAPPING_DISTANCE_M = 1_000.0
CACHE_TTL_SECONDS = 86_400
MIN_REQUEST_INTERVAL_SECONDS = 1.1
MAX_CACHE_ENTRIES = 256

_search_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_request_lock = asyncio.Lock()
_last_request_at = 0.0


class PlaceResult(BaseModel):
    id: str
    name: str
    display_name: str
    latitude: float
    longitude: float
    is_within_network_bounds: bool
    nearest_road_distance_m: float
    is_routable: bool


class PlaceSearchResponse(BaseModel):
    query: str
    results: list[PlaceResult]
    network_coverage: str
    attribution: str = "© OpenStreetMap contributors"
    attribution_url: str = "https://www.openstreetmap.org/copyright"


async def _fetch_nominatim(
    query: str,
    user_agent: str,
    viewbox: tuple[float, float, float, float],
) -> list[dict[str, Any]]:
    global _last_request_at

    west, south, east, north = viewbox

    async with _request_lock:
        wait_seconds = (
            MIN_REQUEST_INTERVAL_SECONDS
            - (time.monotonic() - _last_request_at)
        )

        if wait_seconds > 0:
            await asyncio.sleep(wait_seconds)

        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                response = await client.get(
                    NOMINATIM_SEARCH_URL,
                    params={
                        "q": query,
                        "format": "jsonv2",
                        "limit": MAX_RESULTS,
                        "addressdetails": 1,
                        "viewbox": f"{west},{north},{east},{south}",
                        "bounded": 1,
                    },
                    headers={
                        "User-Agent": user_agent,
                        "Accept": "application/json",
                    },
                )

                response.raise_for_status()
                data = response.json()

        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Place search timed out. Please try again.",
            ) from exc

        except httpx.HTTPStatusError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=(
                    "The place search provider returned an error. "
                    "Please wait a moment and try again."
                ),
            ) from exc

        except (httpx.HTTPError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="The place search provider is currently unavailable.",
            ) from exc

        finally:
            _last_request_at = time.monotonic()

    if not isinstance(data, list):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The place search provider returned an invalid response.",
        )

    return data


async def _get_cached_results(
    query: str,
    user_agent: str,
    viewbox: tuple[float, float, float, float],
) -> list[dict[str, Any]]:
    cache_key = query.casefold()
    now = time.monotonic()

    cached = _search_cache.get(cache_key)

    if cached and now - cached[0] < CACHE_TTL_SECONDS:
        return cached[1]

    raw_results = await _fetch_nominatim(
        query,
        user_agent,
        viewbox,
    )

    if len(_search_cache) >= MAX_CACHE_ENTRIES:
        oldest_key = min(
            _search_cache,
            key=lambda key: _search_cache[key][0],
        )
        _search_cache.pop(oldest_key, None)

    _search_cache[cache_key] = (
        time.monotonic(),
        raw_results,
    )

    return raw_results


def _build_place_results(
    raw_results: list[dict[str, Any]],
    boundary: Any,
    graph: Any,
) -> list[PlaceResult]:
    results: list[PlaceResult] = []

    for item in raw_results:
        try:
            latitude = float(item["lat"])
            longitude = float(item["lon"])

            if not is_within_operating_area(
                latitude,
                longitude,
                boundary,
            ):
                continue

            nearest_node, snap_distance = find_nearest_node(
                graph,
                latitude,
                longitude,
            )

        except (KeyError, TypeError, ValueError):
            continue

        name = str(
            item.get("name")
            or item.get("display_name")
            or "Unnamed place"
        )

        results.append(
            PlaceResult(
                id=str(item.get("place_id", nearest_node)),
                name=name,
                display_name=str(
                    item.get("display_name") or name
                ),
                latitude=latitude,
                longitude=longitude,
                is_within_network_bounds=True,
                nearest_road_distance_m=round(
                    snap_distance,
                    2,
                ),
                is_routable=(
                    snap_distance <= MAX_SNAPPING_DISTANCE_M
                ),
            )
        )

    return results


def _build_search_candidates(query: str) -> list[str]:
    candidates = [query]

    normalized = query.casefold()

    if "dhaka" not in normalized:
        candidates.append(
            f"{query}, Dhaka, Bangladesh"
        )

    if "shapla" in normalized and "chattar" in normalized:
        candidates.append(
            "Shapla Square, Motijheel, Dhaka, Bangladesh"
        )

    unique_candidates: list[str] = []
    seen: set[str] = set()

    for candidate in candidates:
        key = candidate.casefold()

        if key not in seen:
            seen.add(key)
            unique_candidates.append(candidate)

    return unique_candidates


@router.get(
    "/search",
    response_model=PlaceSearchResponse,
    summary="Search for places and addresses",
)
async def search_places(
    q: str = Query(min_length=3, max_length=200),
) -> PlaceSearchResponse:
    query = " ".join(q.split())

    if len(query) < 3:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Enter at least three characters to search.",
        )

    settings = get_settings()
    user_agent = settings.geocoder_user_agent.strip()

    if not user_agent:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Place search is not configured. Set "
                "ROUTEFORGE_GEOCODER_USER_AGENT before starting the API."
            ),
        )

    try:
        boundary = load_operating_boundary()
        graph = load_road_graph()

    except (FileNotFoundError, OSError, ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "The Dhaka road network or operating boundary "
                "is unavailable."
            ),
        ) from exc

    west, south, east, north = boundary.bounds
    viewbox = (west, south, east, north)

    results: list[PlaceResult] = []

    for candidate in _build_search_candidates(query):
        raw_results = await _get_cached_results(
            candidate,
            user_agent,
            viewbox,
        )

        results = _build_place_results(
            raw_results,
            boundary,
            graph,
        )

        if results:
            break

    return PlaceSearchResponse(
        query=query,
        results=results,
        network_coverage=GRAPH_PATH.stem.replace(
            "_drive",
            "",
        ),
    )
