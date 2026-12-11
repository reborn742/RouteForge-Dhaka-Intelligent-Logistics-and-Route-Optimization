
from app.core.security import create_access_token


def test_non_numeric_user_subject_is_rejected(
    unauthenticated_client,
):
    token = create_access_token(
        subject="not-a-numeric-user-id",
    )

    response = unauthenticated_client.get(
        "/api/v1/auth/me",
        headers={
            "Authorization": f"Bearer {token}",
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == (
        "Invalid or expired authentication credentials."
    )
    assert response.headers["www-authenticate"] == "Bearer"
