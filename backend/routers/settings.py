"""Site settings router — public support URL read and admin-protected update."""

from __future__ import annotations

from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from backend.auth import get_current_admin
from database.models import SiteSetting

SUPPORT_URL_KEY = "support_url"

router = APIRouter(tags=["settings"])


class PublicSettingsResponse(BaseModel):
    support_url: str = ""


class UpdateSettingsRequest(BaseModel):
    support_url: str | None = None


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


def _read_support_url(session) -> str:
    row = session.get(SiteSetting, SUPPORT_URL_KEY)
    return (row.value or "").strip() if row else ""


@router.get("/api/settings/public", response_model=PublicSettingsResponse)
def get_public_settings(request: Request) -> PublicSettingsResponse:
    """Return non-sensitive public site settings (support URL only)."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        return PublicSettingsResponse(support_url=_read_support_url(session))


@router.get(
    "/api/admin/settings",
    response_model=PublicSettingsResponse,
    dependencies=[Depends(get_current_admin)],
)
def admin_get_settings(request: Request) -> PublicSettingsResponse:
    """Admin: read editable site settings."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        return PublicSettingsResponse(support_url=_read_support_url(session))


@router.put(
    "/api/admin/settings",
    response_model=PublicSettingsResponse,
    dependencies=[Depends(get_current_admin)],
)
def admin_update_settings(
    body: UpdateSettingsRequest,
    request: Request,
) -> PublicSettingsResponse:
    """Admin: update the technical support URL (empty clears and hides button)."""
    cleaned = _validate_support_url(body.support_url)
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        row = session.get(SiteSetting, SUPPORT_URL_KEY)
        if row is None:
            row = SiteSetting(key=SUPPORT_URL_KEY, value=cleaned)
            session.add(row)
        else:
            row.value = cleaned
        session.commit()
    return PublicSettingsResponse(support_url=cleaned)
