"""Site settings router — public support URL read and admin-protected update."""

from __future__ import annotations

from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from backend.auth import get_current_admin
from database.models import SiteSetting

SUPPORT_URL_KEY = "support_url"
WINTER_THEME_KEY = "winter_theme_enabled"
GREETING_TEXT_KEY = "greeting_text"
MAX_GREETING_LENGTH = 300
DEFAULT_GREETING_TEXT = (
    "كل عام وأنتم بخير! إن شاء الله تكون سنة خير وسعادة وفرح عليكم جميعاً، "
    "واستمتعوا بسهولة البحث والمشاهدة معنا. مشاهدة ممتعة! ✨"
)

router = APIRouter(tags=["settings"])


class PublicSettingsResponse(BaseModel):
    support_url: str = ""
    winter_theme_enabled: bool = False
    greeting_text: str = DEFAULT_GREETING_TEXT


class UpdateSettingsRequest(BaseModel):
    support_url: str | None = None
    winter_theme_enabled: bool | None = None
    greeting_text: str | None = None


def _get_session_factory(request: Request):
    return request.app.state.queries.SessionLocal


def _validate_support_url(raw: str | None) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise HTTPException(
            status_code=400,
            detail="Support URL must start with http:// or https://",
        )
    return cleaned


def _validate_greeting_text(raw: str | None) -> str:
    cleaned = (raw or "").strip()
    if len(cleaned) > MAX_GREETING_LENGTH:
        raise HTTPException(
            status_code=400,
            detail=f"Greeting text must not exceed {MAX_GREETING_LENGTH} characters",
        )
    return cleaned


def _read_setting(session, key: str) -> str:
    row = session.get(SiteSetting, key)
    return (row.value or "").strip() if row else ""


def _read_greeting_text(session) -> str:
    row = session.get(SiteSetting, GREETING_TEXT_KEY)
    if row is None:
        return DEFAULT_GREETING_TEXT
    return (row.value or "").strip()


def _upsert_setting(session, key: str, value: str) -> None:
    row = session.get(SiteSetting, key)
    if row is None:
        session.add(SiteSetting(key=key, value=value))
    else:
        row.value = value


def _read_public_settings(session) -> PublicSettingsResponse:
    support_url = _read_setting(session, SUPPORT_URL_KEY)
    winter_raw = _read_setting(session, WINTER_THEME_KEY).lower()
    greeting_text = _read_greeting_text(session)
    return PublicSettingsResponse(
        support_url=support_url,
        winter_theme_enabled=(winter_raw == "true"),
        greeting_text=greeting_text,
    )


@router.get("/api/settings/public", response_model=PublicSettingsResponse)
def get_public_settings(request: Request) -> PublicSettingsResponse:
    """Return non-sensitive public site settings."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        return _read_public_settings(session)


@router.get(
    "/api/admin/settings",
    response_model=PublicSettingsResponse,
    dependencies=[Depends(get_current_admin)],
)
def admin_get_settings(request: Request) -> PublicSettingsResponse:
    """Admin: read editable site settings."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        return _read_public_settings(session)


@router.put(
    "/api/admin/settings",
    response_model=PublicSettingsResponse,
    dependencies=[Depends(get_current_admin)],
)
def admin_update_settings(
    body: UpdateSettingsRequest,
    request: Request,
) -> PublicSettingsResponse:
    """Admin: update editable site settings (only provided fields change)."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        if body.support_url is not None:
            cleaned = _validate_support_url(body.support_url)
            _upsert_setting(session, SUPPORT_URL_KEY, cleaned)
        if body.winter_theme_enabled is not None:
            _upsert_setting(
                session,
                WINTER_THEME_KEY,
                "true" if body.winter_theme_enabled else "false",
            )
        if body.greeting_text is not None:
            cleaned_greeting = _validate_greeting_text(body.greeting_text)
            _upsert_setting(session, GREETING_TEXT_KEY, cleaned_greeting)
        session.commit()
        return _read_public_settings(session)
