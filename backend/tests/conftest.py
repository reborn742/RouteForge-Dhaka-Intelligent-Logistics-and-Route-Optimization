
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.router import api_router
from app.core.security import create_access_token, get_password_hash
from app.db.base import Base
from app.db.session import get_db
from app.models.operator_vehicle_assignment import OperatorVehicleAssignment
from app.models.user import User
import app.models  # noqa: F401


TEST_ADMIN_PASSWORD = "RouteForgeTestAdmin123!"
TEST_ADMIN_PASSWORD_HASH = get_password_hash(TEST_ADMIN_PASSWORD)


@pytest.fixture
def test_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    yield engine

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture
def testing_session_local(test_engine):
    return sessionmaker(
        bind=test_engine,
        autoflush=False,
        expire_on_commit=False,
    )


@pytest.fixture
def test_admin(testing_session_local):
    with testing_session_local() as db:
        admin = User(
            email="admin@routeforge.test",
            full_name="RouteForge Test Administrator",
            password_hash=TEST_ADMIN_PASSWORD_HASH,
            role="admin",
            is_active=True,
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)

        return admin


@pytest.fixture
def admin_token(test_admin):
    return create_access_token(subject=test_admin.id)


@pytest.fixture
def api_app(testing_session_local):
    app = FastAPI()
    app.include_router(api_router, prefix="/api/v1")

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
def client(api_app, admin_token):
    with TestClient(
        api_app,
        headers={
            "Authorization": f"Bearer {admin_token}",
        },
    ) as test_client:
        yield test_client


@pytest.fixture
def unauthenticated_client(api_app):
    with TestClient(api_app) as test_client:
        yield test_client


@pytest.fixture
def operator_client_factory(api_app, testing_session_local):
    """Create an authenticated operator assigned to a specific vehicle."""

    def create_operator_client(vehicle_id: int, run_id: int):
        with testing_session_local() as db:
            operator = User(
                email=f"operator-{run_id}@routeforge.test",
                full_name=f"Test Operator {run_id}",
                password_hash=get_password_hash(
                    "RouteForgeTestOperator123!"
                ),
                role="operator",
                is_active=True,
            )
            db.add(operator)
            db.flush()

            assignment = OperatorVehicleAssignment(
                user_id=operator.id,
                vehicle_id=vehicle_id,
            )
            db.add(assignment)
            db.commit()
            db.refresh(operator)

            token = create_access_token(subject=operator.id)

        return TestClient(
            api_app,
            headers={"Authorization": f"Bearer {token}"},
        )

    return create_operator_client
