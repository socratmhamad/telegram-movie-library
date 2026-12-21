"""Analytics router — visitor tracking (public) + admin analytics endpoints."""

from __future__ import annotations

import math
from datetime import datetime, timezone, timedelta

import requests as http_requests
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select, func, distinct, desc, cast, case, literal, String as SAString
from user_agents import parse as parse_ua

from backend.auth import get_current_admin
from database.analytics_models import SiteVisit

router = APIRouter(tags=["analytics"])


# ------------------------------------------------------------------
# Pydantic models
# ------------------------------------------------------------------

class TrackRequest(BaseModel):
    visitor_id: str | None = None
    page: str = "/"
    referrer: str = ""
    screen_width: int | None = None


class AnalyticsSummary(BaseModel):
    total_visits: int
    unique_visitors: int
    active_today: int
    active_this_week: int
    active_this_month: int


class VisitorRecord(BaseModel):
    id: int
    visitor_id: str | None = None
    ip_address: str | None = None
    country: str | None = None
    city: str | None = None
    device_type: str | None = None
    os: str | None = None
    browser: str | None = None
    referrer: str | None = None
    page_path: str | None = None
    created_at: str | None = None


class VisitorListResponse(BaseModel):
    items: list[VisitorRecord]
    total: int
    page: int
    page_size: int
    total_pages: int


class BreakdownItem(BaseModel):
    label: str
    count: int


class BreakdownResponse(BaseModel):
    by_country: list[BreakdownItem]
    by_device: list[BreakdownItem]
    by_os: list[BreakdownItem]
    by_browser: list[BreakdownItem]
    top_pages: list[BreakdownItem]
    by_referrer: list[BreakdownItem]


class ChartPoint(BaseModel):
    label: str
    count: int


class ChartsResponse(BaseModel):
    daily: list[ChartPoint]
    monthly: list[ChartPoint]


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

_GEO_CACHE: dict[str, dict[str, str]] = {}


def _get_session_factory(request: Request):
    return request.app.state.queries.SessionLocal


def _classify_referrer(raw: str) -> str:
    if not raw or raw.strip() == "":
        return "Direct"
    r = raw.lower()
    if "google" in r:
        return "Google"
    if "t.me" in r or "telegram" in r:
        return "Telegram"
    if "facebook" in r or "fb.com" in r:
        return "Facebook"
    if "twitter" in r or "x.com" in r:
        return "Twitter/X"
    if "instagram" in r:
        return "Instagram"
    if "youtube" in r:
        return "YouTube"
    if "reddit" in r:
        return "Reddit"
    if "tiktok" in r:
        return "TikTok"
    return raw[:60]


def _get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else "unknown"


def _lookup_geo(ip: str) -> dict[str, str]:
    if ip in _GEO_CACHE:
        return _GEO_CACHE[ip]
    if ip in ("127.0.0.1", "::1", "localhost", "unknown"):
        result = {"country": "Local", "city": "Local"}
        _GEO_CACHE[ip] = result
        return result
    try:
        resp = http_requests.get(f"http://ip-api.com/json/{ip}?fields=country,city", timeout=3)
        if resp.status_code == 200:
            data = resp.json()
            result = {
                "country": data.get("country", "Unknown"),
                "city": data.get("city", ""),
            }
            _GEO_CACHE[ip] = result
            return result
    except Exception:
        pass
    result = {"country": "Unknown", "city": ""}
    _GEO_CACHE[ip] = result
    return result


def _normalize_visitor_id(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    return cleaned[:128]


def _unique_visitor_key():
    """Prefer persistent visitor_id (survives VPN/IP changes); fall back to IP for legacy/empty rows."""
    clean_vid = func.nullif(func.trim(SiteVisit.visitor_id), "")
    clean_ip = func.nullif(func.trim(SiteVisit.ip_address), "")
    return case(
        (clean_vid.isnot(None), literal("vid:").concat(clean_vid)),
        (clean_ip.isnot(None), literal("ip:").concat(clean_ip)),
        else_=None,
    )


def _normalize_device_label(raw: str | None) -> str:
    value = (raw or "").strip().lower()
    if value == "mobile":
        return "Mobile"
    if value == "tablet":
        return "Tablet"
    if value == "desktop":
        return "Desktop"
    return (raw or "Unknown").strip() or "Unknown"


def _parse_device(ua_string: str, screen_width: int | None) -> dict[str, str]:
    ua_raw = ua_string or ""
    ua_lower = ua_raw.lower()
    ua = parse_ua(ua_raw) if ua_raw else None

    is_telegram = (
        "telegram" in ua_lower
        or "tgdesktop" in ua_lower
        or "org.telegram" in ua_lower
    )

    # Device type (Tablet / Mobile / Desktop)
    if ua and ua.is_tablet:
        device = "Tablet"
    elif "ipad" in ua_lower or "tablet" in ua_lower or "playbook" in ua_lower or "kindle" in ua_lower:
        device = "Tablet"
    elif ua and ua.is_mobile:
        device = "Mobile"
    elif is_telegram and ("android" in ua_lower or "iphone" in ua_lower or "ipod" in ua_lower or "mobile" in ua_lower):
        device = "Mobile"
    elif ua and ua.is_pc:
        device = "Desktop"
    elif screen_width and screen_width < 768:
        device = "Mobile"
    elif screen_width and 768 <= screen_width <= 1024:
        device = "Tablet"
    else:
        device = "Desktop"

    # OS family
    os_family = ua.os.family if (ua and ua.os and ua.os.family) else ""
    if not os_family or os_family == "Other":
        if "android" in ua_lower:
            os_family = "Android"
        elif "iphone" in ua_lower or "ipad" in ua_lower or "ipod" in ua_lower or "ios" in ua_lower:
            os_family = "iOS"
        elif "windows" in ua_lower:
            os_family = "Windows"
        elif "mac os x" in ua_lower or "macintosh" in ua_lower:
            os_family = "Mac OS X"
        elif "cros" in ua_lower:
            os_family = "Chrome OS"
        elif "linux" in ua_lower:
            os_family = "Linux"
        else:
            os_family = "Unknown"

    # Browser family (explicitly identify Telegram in-app browser)
    if is_telegram:
        browser_family = "Telegram"
    else:
        browser_family = ua.browser.family if (ua and ua.browser and ua.browser.family) else ""
        if not browser_family or browser_family == "Other":
            if "edga/" in ua_lower or "edgios/" in ua_lower or "edg/" in ua_lower:
                browser_family = "Edge"
            elif "opr/" in ua_lower or "opera" in ua_lower:
                browser_family = "Opera"
            elif "samsungbrowser" in ua_lower:
                browser_family = "Samsung Internet"
            elif "fxios/" in ua_lower or "firefox/" in ua_lower:
                browser_family = "Firefox"
            elif "crios/" in ua_lower or "chrome/" in ua_lower:
                browser_family = "Chrome"
            elif "safari/" in ua_lower:
                browser_family = "Safari"
            else:
                browser_family = "Unknown"

    return {"device_type": device, "os": os_family, "browser": browser_family}


# ------------------------------------------------------------------
# Public tracking endpoint
# ------------------------------------------------------------------

@router.post("/api/track", status_code=200)
def track_visit(body: TrackRequest, request: Request):
    """Record a page visit. Public, no auth."""
    ip = _get_client_ip(request)
    geo = _lookup_geo(ip)
    ua_string = request.headers.get("user-agent", "")
    device_info = _parse_device(ua_string, body.screen_width)
    referrer = _classify_referrer(body.referrer)

    # Prefer body visitor_id, then X-Visitor-ID header; store "" (not NULL) so legacy NOT NULL schemas stay safe.
    visitor_id = _normalize_visitor_id(body.visitor_id) or _normalize_visitor_id(
        request.headers.get("x-visitor-id")
    )

    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        visit = SiteVisit(
            visitor_id=visitor_id or "",
            ip_address=ip,
            country=geo["country"],
            city=geo["city"],
            device_type=device_info["device_type"],
            os=device_info["os"],
            browser=device_info["browser"],
            referrer=referrer,
            page_path=body.page,
        )
        session.add(visit)
        session.commit()

    return {"status": "ok"}


# ------------------------------------------------------------------
# Admin analytics endpoints
# ------------------------------------------------------------------

@router.get("/api/admin/analytics/summary", response_model=AnalyticsSummary,
            dependencies=[Depends(get_current_admin)])
def analytics_summary(request: Request):
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=today_start.weekday())
    month_start = today_start.replace(day=1)
    visitor_key = _unique_visitor_key()

    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        total_visits = session.scalar(select(func.count(SiteVisit.id))) or 0
        unique_visitors = session.scalar(
            select(func.count(distinct(visitor_key)))
        ) or 0
        active_today = session.scalar(
            select(func.count(distinct(visitor_key)))
            .where(SiteVisit.created_at >= today_start)
        ) or 0
        active_week = session.scalar(
            select(func.count(distinct(visitor_key)))
            .where(SiteVisit.created_at >= week_start)
        ) or 0
        active_month = session.scalar(
            select(func.count(distinct(visitor_key)))
            .where(SiteVisit.created_at >= month_start)
        ) or 0

    return AnalyticsSummary(
        total_visits=total_visits,
        unique_visitors=unique_visitors,
        active_today=active_today,
        active_this_week=active_week,
        active_this_month=active_month,
    )


@router.get("/api/admin/analytics/visitors", response_model=VisitorListResponse,
            dependencies=[Depends(get_current_admin)])
def analytics_visitors(
    request: Request,
    page: int = 1,
    page_size: int = 50,
):
    page = max(1, page)
    page_size = min(max(1, page_size), 200)

    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        total = session.scalar(select(func.count(SiteVisit.id))) or 0
        offset = (page - 1) * page_size
        rows = session.execute(
            select(SiteVisit)
            .order_by(desc(SiteVisit.created_at))
            .limit(page_size)
            .offset(offset)
        ).scalars().all()

        items = [
            VisitorRecord(
                id=v.id,
                visitor_id=(
                    f"{v.visitor_id[:12]}…"
                    if v.visitor_id and v.visitor_id.strip()
                    else (f"ip:{v.ip_address}" if v.ip_address else None)
                ),
                ip_address=v.ip_address,
                country=v.country,
                city=v.city,
                device_type=_normalize_device_label(v.device_type) if v.device_type else None,
                os=v.os,
                browser=v.browser,
                referrer=v.referrer,
                page_path=v.page_path,
                created_at=v.created_at.isoformat() if v.created_at else None,
            )
            for v in rows
        ]

    total_pages = math.ceil(total / page_size) if page_size > 0 else 0
    return VisitorListResponse(
        items=items, total=total, page=page,
        page_size=page_size, total_pages=total_pages,
    )


@router.get("/api/admin/analytics/breakdown", response_model=BreakdownResponse,
            dependencies=[Depends(get_current_admin)])
def analytics_breakdown(request: Request):
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        def _top(col, limit=10):
            rows = session.execute(
                select(col, func.count(SiteVisit.id).label("cnt"))
                .where(col.isnot(None))
                .where(col != "")
                .group_by(col)
                .order_by(desc("cnt"))
                .limit(limit)
            ).all()
            return [BreakdownItem(label=r[0] or "Unknown", count=r[1]) for r in rows]

        # Merge legacy case variants for device_type (e.g. "mobile" + "Mobile")
        device_rows = session.execute(
            select(SiteVisit.device_type, func.count(SiteVisit.id).label("cnt"))
            .where(SiteVisit.device_type.isnot(None))
            .where(SiteVisit.device_type != "")
            .group_by(SiteVisit.device_type)
        ).all()
        device_counts: dict[str, int] = {}
        for raw_label, cnt in device_rows:
            label = _normalize_device_label(raw_label)
            device_counts[label] = device_counts.get(label, 0) + cnt
        by_device = [
            BreakdownItem(label=label, count=cnt)
            for label, cnt in sorted(device_counts.items(), key=lambda kv: kv[1], reverse=True)
        ]

        return BreakdownResponse(
            by_country=_top(SiteVisit.country),
            by_device=by_device,
            by_os=_top(SiteVisit.os),
            by_browser=_top(SiteVisit.browser),
            top_pages=_top(SiteVisit.page_path, 15),
            by_referrer=_top(SiteVisit.referrer),
        )


@router.get("/api/admin/analytics/charts", response_model=ChartsResponse,
            dependencies=[Depends(get_current_admin)])
def analytics_charts(request: Request):
    SessionLocal = _get_session_factory(request)
    now = datetime.now(timezone.utc)

    with SessionLocal() as session:
        # Daily visits — last 30 days
        thirty_days_ago = now - timedelta(days=30)
        daily_rows = session.execute(
            select(
                func.date(SiteVisit.created_at).label("day"),
                func.count(SiteVisit.id).label("cnt"),
            )
            .where(SiteVisit.created_at >= thirty_days_ago)
            .group_by("day")
            .order_by("day")
        ).all()
        daily = [ChartPoint(label=str(r[0]), count=r[1]) for r in daily_rows]

        # Monthly visits — last 12 months
        twelve_months_ago = now - timedelta(days=365)
        # Use substr for cross-DB compatibility (SQLite + PostgreSQL)
        month_expr = func.substr(cast(SiteVisit.created_at, SAString), 1, 7)
        monthly_rows = session.execute(
            select(
                month_expr.label("month"),
                func.count(SiteVisit.id).label("cnt"),
            )
            .where(SiteVisit.created_at >= twelve_months_ago)
            .group_by("month")
            .order_by("month")
        ).all()
        monthly = [ChartPoint(label=str(r[0]), count=r[1]) for r in monthly_rows]

    return ChartsResponse(daily=daily, monthly=monthly)
