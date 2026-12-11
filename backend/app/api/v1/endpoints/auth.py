
import hashlib
import hmac
import logging
import math
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_current_user
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    get_password_hash,
    verify_password,
)
from app.db.session import get_db
from app.models.login_throttle import LoginThrottle
from app.models.user import User
from app.schemas.auth import TokenResponse, UserRead


router = APIRouter(prefix="/auth", tags=["Authentication"])

logger = logging.getLogger("routeforge")

# Generate one dummy Argon2 hash per application worker.
# Unknown accounts use this hash to avoid skipping password verification.
DUMMY_PASSWORD_HASH = get_password_hash(secrets.token_urlsafe(32))


def _utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def _hash_identifier(value: str, purpose: str) -> str:
    settings = get_settings()

    if len(settings.jwt_secret_key) < 32:
        raise RuntimeError("A valid JWT_SECRET_KEY is required.")

    message = f"routeforge-login:{purpose}:{value}".encode("utf-8")

    return hmac.new(
        settings.jwt_secret_key.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()


def _get_client_ip(request: Request) -> str:
    # Do not trust forwarded headers unless trusted proxy handling
    # is explicitly configured at the deployment layer.
    if request.client is None or not request.client.host:
        return "unknown"

    return request.client.host


def _get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unknown")


def _ensure_throttle_rows(
    db: Session,
    now: datetime,
    identifiers: list[tuple[str, str]],
) -> dict[str, LoginThrottle]:
    dialect = db.get_bind().dialect.name

    if dialect == "sqlite":
        insert_statement = sqlite_insert(LoginThrottle)
    elif dialect == "postgresql":
        insert_statement = postgresql_insert(LoginThrottle)
    else:
        raise RuntimeError(
            f"Login throttling does not support database dialect: {dialect}"
        )

    db.execute(
        delete(LoginThrottle).where(
            LoginThrottle.window_started_at
            < now - timedelta(days=1),
            or_(
                LoginThrottle.locked_until.is_(None),
                LoginThrottle.locked_until <= now,
            ),
        )
    )

    for scope, key_hash in sorted(identifiers):
        statement = (
            insert_statement.values(
                scope=scope,
                key_hash=key_hash,
                window_started_at=now,
                failure_count=0,
                locked_until=None,
            )
            .on_conflict_do_nothing(
                index_elements=["scope", "key_hash"]
            )
        )

        db.execute(statement)

    conditions = [
        and_(
            LoginThrottle.scope == scope,
            LoginThrottle.key_hash == key_hash,
        )
        for scope, key_hash in identifiers
    ]

    rows = db.scalars(
        select(LoginThrottle)
        .where(or_(*conditions))
        .order_by(LoginThrottle.scope, LoginThrottle.key_hash)
        .with_for_update()
    ).all()

    return {row.scope: row for row in rows}


def _reset_expired_counter(
    row: LoginThrottle,
    now: datetime,
    window: timedelta,
) -> None:
    if row.locked_until is not None:
        locked_until = _utc_datetime(row.locked_until)

        if locked_until > now:
            return

        row.window_started_at = now
        row.failure_count = 0
        row.locked_until = None
        return

    window_started_at = _utc_datetime(row.window_started_at)

    if now - window_started_at >= window:
        row.window_started_at = now
        row.failure_count = 0
        row.locked_until = None


def _get_active_lockout_seconds(
    rows: dict[str, LoginThrottle],
    now: datetime,
    window: timedelta,
) -> int | None:
    active_lockouts: list[datetime] = []

    for row in rows.values():
        _reset_expired_counter(row, now, window)

        if row.locked_until is not None:
            locked_until = _utc_datetime(row.locked_until)

            if locked_until > now:
                active_lockouts.append(locked_until)

    if not active_lockouts:
        return None

    latest_expiry = max(active_lockouts)

    return max(1, math.ceil((latest_expiry - now).total_seconds()))


def _record_failure(
    rows: dict[str, LoginThrottle],
    now: datetime,
    lockout_duration: timedelta,
    email_ip_limit: int,
    ip_limit: int,
) -> bool:
    limits = {
        "email_ip": email_ip_limit,
        "ip": ip_limit,
    }

    lockout_activated = False

    for scope, row in rows.items():
        row.failure_count += 1

        if row.failure_count >= limits[scope]:
            row.locked_until = now + lockout_duration
            lockout_activated = True

    return lockout_activated


def _clear_email_ip_counter(
    rows: dict[str, LoginThrottle],
    now: datetime,
) -> None:
    row = rows["email_ip"]
    row.window_started_at = now
    row.failure_count = 0
    row.locked_until = None


def _authentication_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Incorrect email or password.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _rate_limit_error(retry_after_seconds: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Too many login attempts. Try again later.",
        headers={
            "Retry-After": str(retry_after_seconds),
        },
    )


@router.post("/token", response_model=TokenResponse)
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> TokenResponse:
    settings = get_settings()

    request_id = _get_request_id(request)
    email = form_data.username.strip().lower()
    client_ip = _get_client_ip(request)

    email_ip_hash = _hash_identifier(
        f"{email}\0{client_ip}",
        "email_ip",
    )
    ip_hash = _hash_identifier(client_ip, "ip")

    identifiers = [
        ("email_ip", email_ip_hash),
        ("ip", ip_hash),
    ]

    now = datetime.now(timezone.utc)

    rows = _ensure_throttle_rows(
        db=db,
        now=now,
        identifiers=identifiers,
    )

    window = timedelta(
        minutes=settings.login_attempt_window_minutes
    )

    retry_after = _get_active_lockout_seconds(
        rows=rows,
        now=now,
        window=window,
    )

    if retry_after is not None:
        db.commit()

        logger.warning(
            "Login attempt rejected by rate limiter",
            extra={
                "event": "auth_login_rate_limited",
                "request_id": request_id,
            },
        )

        raise _rate_limit_error(retry_after)

    user = db.scalar(
        select(User).where(func.lower(User.email) == email)
    )

    # Always perform password verification, including for unknown and
    # inactive accounts, to reduce account-enumeration timing differences.
    password_hash = (
        user.password_hash
        if user is not None
        else DUMMY_PASSWORD_HASH
    )

    password_valid = verify_password(
        form_data.password,
        password_hash,
    )

    authenticated = (
        user is not None
        and user.is_active
        and password_valid
    )

    if not authenticated:
        lockout_activated = _record_failure(
            rows=rows,
            now=now,
            lockout_duration=timedelta(
                minutes=settings.login_lockout_minutes
            ),
            email_ip_limit=settings.login_email_ip_max_attempts,
            ip_limit=settings.login_ip_max_attempts,
        )

        db.commit()

        logger.warning(
            "Login failed",
            extra={
                "event": "auth_login_failed",
                "request_id": request_id,
            },
        )

        if lockout_activated:
            logger.warning(
                "Login lockout activated",
                extra={
                    "event": "auth_login_lockout",
                    "request_id": request_id,
                },
            )

        raise _authentication_error()

    _clear_email_ip_counter(rows, now)

    access_token = create_access_token(
        subject=user.id,
        token_version=user.token_version,
    )

    db.commit()

    logger.info(
        "Login succeeded",
        extra={
            "event": "auth_login_success",
            "request_id": request_id,
            "user_id": user.id,
            "role": user.role,
        },
    )

    return TokenResponse(access_token=access_token)


@router.get("/me", response_model=UserRead)
def read_current_user(
    current_user: User = Depends(get_current_user),
) -> User:
    return current_user
