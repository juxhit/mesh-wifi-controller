import secrets

from fastapi import HTTPException, Request, status

from mesh.config import get_settings

SESSION_USER_KEY = "mesh_user"


class LoginRequired(Exception):
    """Raised when an unauthenticated user accesses a protected web page."""


def auth_enabled() -> bool:
    settings = get_settings()
    return bool(settings.mesh_panel_password or settings.mesh_api_token)


def is_authenticated(request: Request) -> bool:
    if not auth_enabled():
        return True
    return bool(request.session.get(SESSION_USER_KEY))


def verify_credentials(username: str, password: str) -> bool:
    settings = get_settings()
    if not settings.mesh_panel_password:
        return True
    user_ok = secrets.compare_digest(username, settings.mesh_panel_username)
    pass_ok = secrets.compare_digest(password, settings.mesh_panel_password)
    return user_ok and pass_ok


def login_user(request: Request, username: str, password: str) -> bool:
    if verify_credentials(username, password):
        request.session[SESSION_USER_KEY] = username
        return True
    return False


def logout_user(request: Request) -> None:
    request.session.clear()


def verify_bearer_token(request: Request) -> bool:
    settings = get_settings()
    if not settings.mesh_api_token:
        return False
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return False
    token = auth_header[7:].strip()
    return secrets.compare_digest(token, settings.mesh_api_token)


async def require_auth(request: Request) -> None:
    if not auth_enabled():
        return

    if verify_bearer_token(request):
        return

    if is_authenticated(request):
        return

    if request.url.path.startswith("/api"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    raise LoginRequired()
