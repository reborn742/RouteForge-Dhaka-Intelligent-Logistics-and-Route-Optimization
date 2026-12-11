
import networkx as nx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from shapely.geometry import box

from app.api.v1.endpoints import routing
from app.core.security import create_access_token, get_password_hash
from app.db.session import get_db
from app.models.user import User


@pytest.fixture
def graph():
    result = nx.MultiDiGraph()

    result.add_node("A", x=90.4000, y=23.7800)
    result.add_node("B", x=90.4001, y=23.7800)
    result.add_edge("A", "B", length=20.0)

    return result


@pytest.fixture
def routing_app(monkeypatch, graph, testing_session_local):
    app = FastAPI()
    app.include_router(routing.router)

    monkeypatch.setattr(routing, "load_road_graph", lambda: graph)
    monkeypatch.setattr(
        routing,
        "load_operating_boundary",
        lambda: box(90.0, 23.0, 91.0, 24.0),
    )

    def fake_nearest_node(_graph, latitude, longitude):
        if latitude < 23.78005:
            return "A", 3.0
        return "B", 4.0

    monkeypatch.setattr(
        routing,
        "find_nearest_node",
        fake_nearest_node,
    )

    def override_get_db():
        db = testing_session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    yield app

    app.dependency_overrides.clear()


@pytest.fixture
def client(routing_app, admin_token):
    with TestClient(
        routing_app,
        headers={
            "Authorization": f"Bearer {admin_token}",
        },
    ) as test_client:
        yield test_client


@pytest.fixture
def unauthenticated_client(routing_app):
    with TestClient(routing_app) as test_client:
        yield test_client


def create_role_client(
    routing_app,
    testing_session_local,
    role: str,
):
    with testing_session_local() as db:
        user = User(
            email=f"{role}@routing.test",
            full_name=f"Test {role.title()}",
            password_hash=get_password_hash("TestPassword123!"),
            role=role,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        token = create_access_token(subject=user.id)

    return TestClient(
        routing_app,
        headers={
            "Authorization": f"Bearer {token}",
        },
    )


def request_body(algorithm="both"):
    return {
        "origin": {
            "latitude": 23.7800,
            "longitude": 90.4000,
        },
        "destination": {
            "latitude": 23.7801,
            "longitude": 90.4001,
        },
        "algorithm": algorithm,
    }


def test_both_algorithms_return_route(client):
    response = client.post(
        "/routing/shortest-path",
        json=request_body(),
    )

    assert response.status_code == 200

    data = response.json()

    assert data["network"]["nodes"] == 2
    assert data["network"]["directed_edges"] == 1
    assert len(data["algorithm_results"]) == 2

    for result in data["algorithm_results"]:
        assert result["distance_m"] == pytest.approx(20.0)
        assert result["path_node_count"] == 2
        assert result["geometry"]["type"] == "LineString"
        assert len(result["geometry"]["coordinates"]) == 2


def test_single_algorithm_can_be_selected(client):
    response = client.post(
        "/routing/shortest-path",
        json=request_body("dijkstra"),
    )

    assert response.status_code == 200
    assert len(response.json()["algorithm_results"]) == 1
    assert response.json()["algorithm_results"][0]["algorithm"] == "Dijkstra"


def test_origin_outside_operating_area_is_rejected(client):
    body = request_body()
    body["origin"]["latitude"] = 25.0

    response = client.post("/routing/shortest-path", json=body)

    assert response.status_code == 422
    assert "Origin is outside" in response.json()["detail"]


def test_invalid_coordinate_is_rejected(client):
    body = request_body()
    body["origin"]["latitude"] = 91.0

    response = client.post("/routing/shortest-path", json=body)

    assert response.status_code == 422


def test_extra_request_fields_are_rejected(client):
    body = request_body()
    body["unexpected"] = True

    response = client.post("/routing/shortest-path", json=body)

    assert response.status_code == 422


def test_unreachable_route_returns_422(client, graph):
    graph.remove_edge("A", "B")

    response = client.post(
        "/routing/shortest-path",
        json=request_body("dijkstra"),
    )

    assert response.status_code == 422
    assert "No directed road route exists" in response.json()["detail"]


def test_missing_routing_data_returns_503(client, monkeypatch):
    def fail_loading():
        raise ValueError("Invalid road graph")

    monkeypatch.setattr(routing, "load_road_graph", fail_loading)

    response = client.post(
        "/routing/shortest-path",
        json=request_body(),
    )

    assert response.status_code == 503


def test_routing_requires_authentication(unauthenticated_client):
    response = unauthenticated_client.post(
        "/routing/shortest-path",
        json=request_body(),
    )

    assert response.status_code == 401


@pytest.mark.parametrize("role", ["operator", "viewer"])
def test_routing_rejects_unauthorized_roles(
    routing_app,
    testing_session_local,
    role,
):
    with create_role_client(
        routing_app,
        testing_session_local,
        role,
    ) as role_client:
        response = role_client.post(
            "/routing/shortest-path",
            json=request_body(),
        )

    assert response.status_code == 403


def test_dispatcher_can_calculate_routes(
    routing_app,
    testing_session_local,
):
    with create_role_client(
        routing_app,
        testing_session_local,
        "dispatcher",
    ) as dispatcher_client:
        response = dispatcher_client.post(
            "/routing/shortest-path",
            json=request_body(),
        )

    assert response.status_code == 200
