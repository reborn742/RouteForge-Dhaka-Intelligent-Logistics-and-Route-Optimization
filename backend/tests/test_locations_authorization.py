
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from shapely.geometry import box

from app.api.v1.endpoints import locations
from app.core.security import create_access_token
from app.models.user import User


@pytest.fixture
def role_headers_factory(testing_session_local):
    def create_headers(role: str) -> dict[str, str]:
        with testing_session_local() as db:
            user = User(
                email=f"{role}@locations-test.routeforge",
                full_name=f"Test {role.title()}",
                password_hash="unused-test-password-hash",
                role=role,
                is_active=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)

            token = create_access_token(subject=user.id)

        return {"Authorization": f"Bearer {token}"}

    return create_headers


@pytest.fixture
def mocked_location_search(monkeypatch):
    monkeypatch.setattr(
        locations,
        "get_settings",
        lambda: SimpleNamespace(
            geocoder_user_agent="RouteForge authorization tests"
        ),
    )

    monkeypatch.setattr(
        locations,
        "load_operating_boundary",
        lambda: box(90.0, 23.0, 91.0, 24.0),
    )

    monkeypatch.setattr(
        locations,
        "load_road_graph",
        lambda: object(),
    )

    monkeypatch.setattr(
        locations,
        "is_within_operating_area",
        lambda latitude, longitude, boundary: True,
    )

    monkeypatch.setattr(
        locations,
        "find_nearest_node",
        lambda graph, latitude, longitude: ("test-node", 12.5),
    )

    async def fake_fetch_nominatim(query, user_agent, viewbox):
        return [
            {
                "place_id": 12345,
                "name": "Gulshan",
                "display_name": "Gulshan, Dhaka, Bangladesh",
                "lat": "23.7921765",
                "lon": "90.4155528",
            }
        ]

    monkeypatch.setattr(
        locations,
        "_fetch_nominatim",
        fake_fetch_nominatim,
    )

    locations._search_cache.clear()


def test_location_search_requires_authentication(
    unauthenticated_client,
):
    response = unauthenticated_client.get(
        "/api/v1/locations/search",
        params={"q": "Gulshan"},
    )

    assert response.status_code == 401


@pytest.mark.parametrize("role", ["viewer", "operator"])
def test_viewer_and_operator_cannot_search_locations(
    api_app,
    role_headers_factory,
    role,
):
    headers = role_headers_factory(role)

    with TestClient(api_app, headers=headers) as test_client:
        response = test_client.get(
            "/api/v1/locations/search",
            params={"q": "Gulshan"},
        )

    assert response.status_code == 403


def test_admin_can_search_locations(
    client,
    mocked_location_search,
):
    response = client.get(
        "/api/v1/locations/search",
        params={"q": "Gulshan"},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["query"] == "Gulshan"
    assert len(data["results"]) == 1
    assert data["results"][0]["name"] == "Gulshan"
    assert data["results"][0]["is_routable"] is True


def test_dispatcher_can_search_locations(
    api_app,
    role_headers_factory,
    mocked_location_search,
):
    headers = role_headers_factory("dispatcher")

    with TestClient(api_app, headers=headers) as test_client:
        response = test_client.get(
            "/api/v1/locations/search",
            params={"q": "Gulshan"},
        )

    assert response.status_code == 200
    assert response.json()["results"][0]["name"] == "Gulshan"
