
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.endpoints import health
from app.db.session import get_db
from app.main import app


client = TestClient(app)


def test_health_endpoint_returns_application_status():
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "application": "RouteForge",
        "environment": "development",
    }


def test_readiness_endpoint_checks_all_dependencies(monkeypatch):
    monkeypatch.setattr(
        health,
        "load_road_graph",
        lambda: object(),
    )
    monkeypatch.setattr(
        health,
        "load_operating_boundary",
        lambda: object(),
    )

    response = client.get("/api/v1/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "application": "RouteForge",
        "database": "available",
        "road_graph": "available",
        "operating_boundary": "available",
    }


def test_readiness_returns_503_when_database_is_unavailable(monkeypatch):
    class UnavailableDatabase:
        def execute(self, statement):
            raise SQLAlchemyError("Database connection failure")

    def unavailable_db():
        yield UnavailableDatabase()

    monkeypatch.setitem(
        app.dependency_overrides,
        get_db,
        unavailable_db,
    )

    response = client.get("/api/v1/ready")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Database is unavailable."
    }


def test_readiness_returns_503_when_road_graph_is_unavailable(
    monkeypatch,
):
    def fail_loading_graph():
        raise RuntimeError("Simulated graph loading failure")

    monkeypatch.setattr(
        health,
        "load_road_graph",
        fail_loading_graph,
    )
    monkeypatch.setattr(
        health,
        "load_operating_boundary",
        lambda: object(),
    )

    response = client.get("/api/v1/ready")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Road graph is unavailable or invalid."
    }


def test_readiness_returns_503_when_boundary_is_unavailable(
    monkeypatch,
):
    monkeypatch.setattr(
        health,
        "load_road_graph",
        lambda: object(),
    )

    def fail_loading_boundary():
        raise RuntimeError("Simulated boundary loading failure")

    monkeypatch.setattr(
        health,
        "load_operating_boundary",
        fail_loading_boundary,
    )

    response = client.get("/api/v1/ready")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Operating boundary is unavailable or invalid."
    }
