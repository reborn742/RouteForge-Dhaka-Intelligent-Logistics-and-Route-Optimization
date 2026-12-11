
import logging
from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User


settings = get_settings()
logger = logging.getLogger("routeforge")

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.api_v1_prefix}/auth/token",
)


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decode_access_token(token)

    if payload is None:
        raise credentials_exception

    try:
        user_id = int(payload["sub"])
        token_version = payload["ver"]
    except (KeyError, TypeError, ValueError):
        raise credentials_exception

    user = db.scalar(
        select(User).where(User.id == user_id)
    )

    if (
        user is None
        or not user.is_active
        or user.token_version != token_version
    ):
        raise credentials_exception

    return user


def require_roles(*allowed_roles: str) -> Callable:
    """Allow access only to authenticated users with an approved role."""

    def role_checker(
        request: Request,
        current_user: User = Depends(get_current_user),
    ) -> User:
        if current_user.role not in allowed_roles:
            logger.warning(
                "Authorization denied",
                extra={
                    "event": "authorization_denied",
                    "request_id": getattr(
                        request.state,
                        "request_id",
                        None,
                    ),
                    "user_id": current_user.id,
                    "role": current_user.role,
                },
            )

            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )

        return current_user

    return role_checker
