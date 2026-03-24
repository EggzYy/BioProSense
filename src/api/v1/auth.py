"""Authentication endpoints — login / token issuance.

In development mode a set of built-in users is available so the API
can be exercised from Swagger UI without standing up a user database.
"""

from fastapi import APIRouter, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from fastapi import Depends
from pydantic import BaseModel

from src.core.auth import (
    Role,
    User,
    create_access_token,
    create_refresh_token,
    get_current_user,
    get_password_hash,
    verify_password,
)
from src.core.config import get_settings

router = APIRouter(prefix="/auth", tags=["auth"])
settings = get_settings()

# ------------------------------------------------------------------
# In-memory dev users (development only — production uses DB lookup)
# ------------------------------------------------------------------
_DEV_USERS: dict[str, dict] = {
    "admin": {
        "username": "admin",
        "hashed_password": get_password_hash("admin"),
        "roles": [Role.ADMIN],
        "full_name": "Dev Admin",
        "email": "admin@bioprosense.local",
    },
    "analyst": {
        "username": "analyst",
        "hashed_password": get_password_hash("analyst"),
        "roles": [Role.ANALYST],
        "full_name": "Dev Analyst",
        "email": "analyst@bioprosense.local",
    },
    "reader": {
        "username": "reader",
        "hashed_password": get_password_hash("reader"),
        "roles": [Role.READER],
        "full_name": "Dev Reader",
        "email": "reader@bioprosense.local",
    },
    "approver": {
        "username": "approver",
        "hashed_password": get_password_hash("approver"),
        "roles": [Role.APPROVER],
        "full_name": "Dev Approver",
        "email": "approver@bioprosense.local",
    },
}


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class UserInfoResponse(BaseModel):
    username: str
    roles: list[str]
    email: str | None = None
    full_name: str | None = None


class RefreshRequest(BaseModel):
    refresh_token: str


def _authenticate(username: str, password: str) -> dict:
    """Validate credentials and return the user dict, or raise 401."""
    user = _DEV_USERS.get(username)
    if not user or not verify_password(password, user["hashed_password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def _issue_tokens(user: dict) -> TokenResponse:
    """Create access + refresh token pair for *user*."""
    token_data = {"sub": user["username"], "roles": user["roles"]}
    return TokenResponse(
        access_token=create_access_token(token_data),
        refresh_token=create_refresh_token(token_data),
    )


# ------------------------------------------------------------------
# POST /api/v1/auth/login  — frontend login endpoint
# ------------------------------------------------------------------
@router.post("/login")
async def login(form_data: OAuth2PasswordRequestForm = Depends()) -> dict:
    """Issue a JWT access + refresh token pair.

    Accepts ``application/x-www-form-urlencoded`` with ``username`` and
    ``password`` fields (OAuth2 password flow).

    Dev credentials (username / password are the same):
    ``admin``, ``analyst``, ``reader``, ``approver``
    """
    user = _authenticate(form_data.username, form_data.password)
    tokens = _issue_tokens(user)
    return {
        "success": True,
        "data": tokens.model_dump(),
        "error": None,
    }


# ------------------------------------------------------------------
# POST /token  — OAuth2 tokenUrl for Swagger UI "Authorize" button
# Kept at /token (no /auth prefix) so OAuth2PasswordBearer works.
# This is mounted separately in main.py at root level.
# ------------------------------------------------------------------
token_router = APIRouter(tags=["auth"])


@token_router.post("/token", response_model=TokenResponse)
async def oauth2_token(form_data: OAuth2PasswordRequestForm = Depends()) -> TokenResponse:
    """OAuth2-compatible token endpoint used by Swagger UI."""
    user = _authenticate(form_data.username, form_data.password)
    return _issue_tokens(user)


# ------------------------------------------------------------------
# GET /api/v1/auth/me  — current user info
# ------------------------------------------------------------------
@router.get("/me")
async def get_me(current_user: User = Depends(get_current_user)) -> dict:
    """Return the authenticated user's profile."""
    dev_user = _DEV_USERS.get(current_user.username)
    info = UserInfoResponse(
        username=current_user.username,
        roles=current_user.roles,
        email=dev_user["email"] if dev_user else current_user.email,
        full_name=dev_user["full_name"] if dev_user else current_user.full_name,
    )
    return {
        "success": True,
        "data": info.model_dump(),
        "error": None,
    }


# ------------------------------------------------------------------
# POST /api/v1/auth/refresh  — token refresh
# ------------------------------------------------------------------
@router.post("/refresh")
async def refresh(body: RefreshRequest) -> dict:
    """Exchange a valid refresh token for a new token pair."""
    from jose import JWTError, jwt as jose_jwt

    try:
        payload = jose_jwt.decode(
            body.refresh_token, settings.secret_key, algorithms=[settings.algorithm]
        )
        if payload.get("type") != "refresh":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token type",
            )
        username: str | None = payload.get("sub")
        if username is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid refresh token",
            )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    user = _DEV_USERS.get(username)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    tokens = _issue_tokens(user)
    return {
        "success": True,
        "data": tokens.model_dump(),
        "error": None,
    }


# ------------------------------------------------------------------
# POST /api/v1/auth/logout  — logout (client-side token clearing)
# ------------------------------------------------------------------
@router.post("/logout")
async def logout() -> dict:
    """Logout endpoint. Token invalidation is client-side for JWT."""
    return {
        "success": True,
        "data": None,
        "error": None,
    }
