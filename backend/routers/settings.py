"""Site settings router — public support URL read and admin-protected update."""

from __future__ import annotations

from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from backend.auth import get_current_admin
from database.models import SiteSetting

SUPPORT_URL_KEY = "support_url"
WINTER_THEME_KEY = "winter_theme_enabled"

router = APIRouter(tags=["settings"])


class PublicSettingsResponse(BaseModel):
    support_url: str = ""
    winter_theme_enabled: bool = False


class UpdateSettingsRequest(BaseModel):
    support_url: str | None = None
    winter_theme_enabled: bool | None = None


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


def _read_setting(session, key: str) -> str:
    row = session.get(SiteSetting, key)
    return (row.value or "").strip() if row else ""


def _upsert_setting(session, key: str, value: str) -> None:
    row = session.get(SiteSetting, key)
    if row is None:
        session.add(SiteSetting(key=key, value=value))
    else:
        row.value = value


def _read_public_settings(session) -> PublicSettingsResponse:
    support_url = _read_setting(session, SUPPORT_URL_KEY)
    winter_raw = _read_setting(session, WINTER_THEME_KEY).lower()
    return PublicSettingsResponse(
        support_url=support_url,
        winter_theme_enabled=(winter_raw == "true"),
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
        session.commit()
        return _read_public_settings(session)
