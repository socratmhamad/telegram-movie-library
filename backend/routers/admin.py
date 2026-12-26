"""Admin API router — library CRUD, task management, and background operations."""

from __future__ import annotations

import asyncio
import logging
import os
import uuid
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

import requests
from fastapi import APIRouter, Depends, HTTPException, Request, File, UploadFile
from sqlalchemy import select, func

from backend.auth import get_current_admin
from backend.config import (
    get_supabase_service_role_key,
    get_supabase_storage_bucket,
    get_supabase_url,
)
from backend.models import (
    LibraryCreateRequest,
    LibraryUpdateRequest,
    LibraryDetailResponse,
    LibraryReorderRequest,
    MigrationRequest,
    TaskListResponse,
    TaskLogsResponse,
    TaskResponse,
)
from backend.services.task_manager import TaskManager
from backend.tv_models import (
    TVLibraryCreateRequest,
    TVLibraryUpdateRequest,
    TVLibraryDetailResponse,
    TVLibraryReorderRequest,
    FeaturedTVCreateRequest,
    FeaturedTVUpdateRequest,
    FeaturedTVResponse,
    FeaturedTVListResponse,
)
from database.models import init_db, Library, Movie, TMDBMovie, TelegramMessage
from database.tv_models import TVLibrary, TVSeries, TMDBTVSeries

router = APIRouter(
    prefix="/api/admin",
    tags=["admin"],
    dependencies=[Depends(get_current_admin)],
)


# ------------------------------------------------------------------
# Dependency helpers
# ------------------------------------------------------------------

def _get_tasks(request: Request) -> TaskManager:
    return request.app.state.tasks  # type: ignore[return-value]


def _get_session_factory(request: Request):
    return request.app.state.queries.SessionLocal


# ------------------------------------------------------------------
# Library CRUD
# ------------------------------------------------------------------

@router.get("/libraries", response_model=list[LibraryDetailResponse])
def admin_list_libraries(request: Request):
    """List ALL libraries with detailed stats (including inactive)."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        libs = session.execute(
            select(Library).order_by(Library.display_order.asc(), Library.id.asc())
        ).scalars().all()

        result = []
        for lib in libs:
            movie_count = session.scalar(
                select(func.count(Movie.id)).where(Movie.library_id == lib.id)
            ) or 0
            movies_with_tmdb = session.scalar(
                select(func.count(Movie.id)).where(
                    Movie.library_id == lib.id,
                    Movie.tmdb_movie_id.isnot(None),
                )
            ) or 0
            total_messages = session.scalar(
                select(func.count(TelegramMessage.id))
                .join(Movie, TelegramMessage.movie_id == Movie.id)
                .where(Movie.library_id == lib.id)
            ) or 0

            result.append(LibraryDetailResponse(
                id=lib.id,
                name=lib.name,
                name_en=lib.name_en,
                slug=lib.slug,
                telegram_channel=lib.telegram_channel,
                telegram_channel_id=lib.telegram_channel_id,
                is_active=lib.is_active,
                requires_stars=bool(lib.requires_stars),
                movie_count=movie_count,
                movies_with_tmdb=movies_with_tmdb,
                movies_without_tmdb=movie_count - movies_with_tmdb,
                total_messages=total_messages,
                display_order=lib.display_order if lib.display_order is not None else 0,
            ))
        return result


@router.post("/libraries", response_model=LibraryDetailResponse, status_code=201)
def admin_create_library(body: LibraryCreateRequest, request: Request):
    """Create a new library."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        if body.display_order is not None:
            display_order = body.display_order
        else:
            max_order = session.scalar(select(func.max(Library.display_order))) or 0
            display_order = max_order + 1

        lib = Library(
            name=body.name,
            name_en=body.name_en,
            slug=body.slug,
            telegram_channel=body.telegram_channel,
            telegram_channel_id=body.telegram_channel_id,
            is_active=body.is_active,
            requires_stars=body.requires_stars,
            display_order=display_order,
        )
        session.add(lib)
        session.commit()
        session.refresh(lib)
        return LibraryDetailResponse(
            id=lib.id,
            name=lib.name,
            name_en=lib.name_en,
            slug=lib.slug,
            telegram_channel=lib.telegram_channel,
            telegram_channel_id=lib.telegram_channel_id,
            is_active=lib.is_active,
            requires_stars=bool(lib.requires_stars),
            display_order=lib.display_order if lib.display_order is not None else 0,
        )


@router.put("/libraries/reorder")
def admin_reorder_libraries(body: LibraryReorderRequest, request: Request):
    """Batch reorder movie libraries."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        if body.ids is not None:
            for idx, lib_id in enumerate(body.ids, start=1):
                session.query(Library).filter(Library.id == lib_id).update({"display_order": idx})
        elif body.items is not None:
            for item in body.items:
                lib_id = item.id if hasattr(item, "id") else item.get("id")
                order = item.display_order if hasattr(item, "display_order") else item.get("display_order", 0)
                if lib_id is not None:
                    session.query(Library).filter(Library.id == lib_id).update({"display_order": order})
        session.commit()
    return {"status": "ok"}


@router.put("/libraries/{library_id}", response_model=LibraryDetailResponse)
def admin_update_library(library_id: int, body: LibraryUpdateRequest, request: Request):
    """Update library details."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        lib = session.execute(
            select(Library).where(Library.id == library_id)
        ).scalar_one_or_none()
        if not lib:
            raise HTTPException(404, "Library not found")

        if body.name is not None:
            lib.name = body.name
        if body.name_en is not None:
            lib.name_en = body.name_en
        if body.slug is not None:
            lib.slug = body.slug
        if body.telegram_channel is not None:
            lib.telegram_channel = body.telegram_channel
        if body.telegram_channel_id is not None:
            lib.telegram_channel_id = body.telegram_channel_id
        if body.is_active is not None:
            lib.is_active = body.is_active
        if body.requires_stars is not None:
            lib.requires_stars = body.requires_stars
        if body.display_order is not None:
            lib.display_order = body.display_order

        session.commit()
        session.refresh(lib)

        movie_count = session.scalar(
            select(func.count(Movie.id)).where(Movie.library_id == lib.id)
        ) or 0
        movies_with_tmdb = session.scalar(
            select(func.count(Movie.id)).where(
                Movie.library_id == lib.id,
                Movie.tmdb_movie_id.isnot(None),
            )
        ) or 0
        total_messages = session.scalar(
            select(func.count(TelegramMessage.id))
            .join(Movie, TelegramMessage.movie_id == Movie.id)
            .where(Movie.library_id == lib.id)
        ) or 0

        return LibraryDetailResponse(
            id=lib.id,
            name=lib.name,
            name_en=lib.name_en,
            slug=lib.slug,
            telegram_channel=lib.telegram_channel,
            telegram_channel_id=lib.telegram_channel_id,
            is_active=lib.is_active,
            movie_count=movie_count,
            movies_with_tmdb=movies_with_tmdb,
            movies_without_tmdb=movie_count - movies_with_tmdb,
            total_messages=total_messages,
            display_order=lib.display_order if lib.display_order is not None else 0,
        )


@router.delete("/libraries/{library_id}", status_code=204)
def admin_delete_library(library_id: int, request: Request):
    """Delete a library and all associated movies/messages."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        lib = session.execute(
            select(Library).where(Library.id == library_id)
        ).scalar_one_or_none()
        if not lib:
            raise HTTPException(404, "Library not found")

        # Delete telegram messages for all movies in library
        movies = session.execute(
            select(Movie).where(Movie.library_id == library_id)
        ).scalars().all()
        for movie in movies:
            session.query(TelegramMessage).filter(
                TelegramMessage.movie_id == movie.id
            ).delete()
        # Delete movies
        session.query(Movie).filter(Movie.library_id == library_id).delete()
        # Delete library
        session.delete(lib)
        session.commit()
    return None


# ------------------------------------------------------------------
# Task operations
# ------------------------------------------------------------------

@router.post("/libraries/{library_id}/scan", response_model=TaskResponse)
def admin_scan_library(library_id: int, request: Request):
    """Launch scraper for a library's Telegram channel."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        lib = session.execute(
            select(Library).where(Library.id == library_id)
        ).scalar_one_or_none()
        if not lib:
            raise HTTPException(404, "Library not found")
        channel = lib.telegram_channel

    tasks = _get_tasks(request)
    task = tasks.launch_scan(library_id, channel, f"Scan: {channel}")
    return TaskResponse(**task.to_dict())


@router.post("/libraries/{library_id}/update-tmdb", response_model=TaskResponse)
def admin_update_tmdb(library_id: int, request: Request):
    """Launch TMDB updater for a library."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        lib = session.execute(
            select(Library).where(Library.id == library_id)
        ).scalar_one_or_none()
        if not lib:
            raise HTTPException(404, "Library not found")

    tasks = _get_tasks(request)
    task = tasks.launch_tmdb_update(library_id, f"TMDB update: library {library_id}")
    return TaskResponse(**task.to_dict())


@router.post("/libraries/{library_id}/migrate", response_model=TaskResponse)
def admin_migrate_library(library_id: int, body: MigrationRequest, request: Request):
    """Launch channel migration for a library."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        lib = session.execute(
            select(Library).where(Library.id == library_id)
        ).scalar_one_or_none()
        if not lib:
            raise HTTPException(404, "Library not found")

    tasks = _get_tasks(request)
    task = tasks.launch_migration(
        library_id,
        body.new_channel,
        body.new_channel_id,
        body.dry_run,
        f"Migration: library {library_id}" + (" (dry-run)" if body.dry_run else ""),
    )
    return TaskResponse(**task.to_dict())


@router.post("/tv-libraries/{library_id}/migrate", response_model=TaskResponse)
def admin_migrate_tv_library(library_id: int, body: MigrationRequest, request: Request):
    """Launch channel migration for a TV library."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        lib = session.execute(
            select(TVLibrary).where(TVLibrary.id == library_id)
        ).scalar_one_or_none()
        if not lib:
            raise HTTPException(404, "TV Library not found")

    tasks = _get_tasks(request)
    task = tasks.launch_tv_migration(
        library_id,
        body.new_channel,
        body.new_channel_id,
        body.dry_run,
        f"TV Migration: library {library_id}" + (" (dry-run)" if body.dry_run else ""),
    )
    return TaskResponse(**task.to_dict())


# ------------------------------------------------------------------
# Task status & logs
# ------------------------------------------------------------------

@router.get("/tasks", response_model=TaskListResponse)
def admin_list_tasks(request: Request):
    """List all background tasks."""
    tasks = _get_tasks(request)
    return TaskListResponse(
        tasks=[TaskResponse(**t.to_dict()) for t in tasks.get_all_tasks()]
    )


@router.get("/tasks/{task_id}", response_model=TaskResponse)
def admin_get_task(task_id: str, request: Request):
    """Get status of a specific task."""
    tasks = _get_tasks(request)
    task = tasks.get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    return TaskResponse(**task.to_dict())


@router.get("/tasks/{task_id}/logs", response_model=TaskLogsResponse)
def admin_get_task_logs(task_id: str, request: Request):
    """Get log output for a task."""
    tasks = _get_tasks(request)
    task = tasks.get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    logs = tasks.get_task_logs(task_id)
    return TaskLogsResponse(task_id=task_id, logs=logs)


@router.post("/tasks/{task_id}/cancel", response_model=TaskResponse)
def admin_cancel_task(task_id: str, request: Request):
    """Cancel a running task."""
    tasks = _get_tasks(request)
    task = tasks.get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    tasks.cancel_task(task_id)
    return TaskResponse(**task.to_dict())


# ------------------------------------------------------------------
# TV Series admin endpoints
# ------------------------------------------------------------------

# ------------------------------------------------------------------
# TV Library CRUD & Tasks
# ------------------------------------------------------------------

@router.get("/tv-libraries", response_model=list[TVLibraryDetailResponse])
def admin_list_tv_libraries(request: Request):
    """List ALL TV libraries with detailed stats."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        libs = session.execute(
            select(TVLibrary).order_by(TVLibrary.display_order.asc(), TVLibrary.id.asc())
        ).scalars().all()

        result = []
        for lib in libs:
            series_count = session.scalar(
                select(func.count(TVSeries.id)).where(TVSeries.library_id == lib.id)
            ) or 0
            series_with_tmdb = session.scalar(
                select(func.count(TVSeries.id)).where(
                    TVSeries.library_id == lib.id,
                    TVSeries.tmdb_tv_id.isnot(None),
                )
            ) or 0

            result.append(TVLibraryDetailResponse(
                id=lib.id,
                name=lib.name,
                name_en=lib.name_en,
                slug=lib.slug,
                telegram_channel=lib.telegram_channel,
                telegram_channel_id=lib.telegram_channel_id,
                is_active=lib.is_active,
                requires_stars=bool(lib.requires_stars),
                series_count=series_count,
                series_with_tmdb=series_with_tmdb,
                series_without_tmdb=series_count - series_with_tmdb,
                display_order=lib.display_order if lib.display_order is not None else 0,
            ))
        return result


@router.post("/tv-libraries", response_model=TVLibraryDetailResponse, status_code=201)
def admin_create_tv_library(body: TVLibraryCreateRequest, request: Request):
    """Create a new TV series library."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        if body.display_order is not None:
            display_order = body.display_order
        else:
            max_order = session.scalar(select(func.max(TVLibrary.display_order))) or 0
            display_order = max_order + 1

        lib = TVLibrary(
            name=body.name,
            name_en=body.name_en,
            slug=body.slug,
            telegram_channel=body.telegram_channel,
            telegram_channel_id=body.telegram_channel_id,
            is_active=body.is_active,
            requires_stars=body.requires_stars,
            display_order=display_order,
        )
        session.add(lib)
        session.commit()
        session.refresh(lib)
        return TVLibraryDetailResponse(
            id=lib.id,
            name=lib.name,
            name_en=lib.name_en,
            slug=lib.slug,
            telegram_channel=lib.telegram_channel,
            telegram_channel_id=lib.telegram_channel_id,
            is_active=lib.is_active,
            requires_stars=bool(lib.requires_stars),
            display_order=lib.display_order if lib.display_order is not None else 0,
        )


@router.put("/tv-libraries/reorder")
def admin_reorder_tv_libraries(body: TVLibraryReorderRequest, request: Request):
    """Batch reorder TV libraries."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        if body.ids is not None:
            for idx, lib_id in enumerate(body.ids, start=1):
                session.query(TVLibrary).filter(TVLibrary.id == lib_id).update({"display_order": idx})
        elif body.items is not None:
            for item in body.items:
                lib_id = item.id if hasattr(item, "id") else item.get("id")
                order = item.display_order if hasattr(item, "display_order") else item.get("display_order", 0)
                if lib_id is not None:
                    session.query(TVLibrary).filter(TVLibrary.id == lib_id).update({"display_order": order})
        session.commit()
    return {"status": "ok"}


@router.put("/tv-libraries/{library_id}", response_model=TVLibraryDetailResponse)
def admin_update_tv_library(library_id: int, body: TVLibraryUpdateRequest, request: Request):
    """Update TV series library details."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        lib = session.execute(
            select(TVLibrary).where(TVLibrary.id == library_id)
        ).scalar_one_or_none()
        if not lib:
            raise HTTPException(404, "TV Library not found")

        if body.name is not None:
            lib.name = body.name
        if body.name_en is not None:
            lib.name_en = body.name_en
        if body.slug is not None:
            lib.slug = body.slug
        if body.telegram_channel is not None:
            lib.telegram_channel = body.telegram_channel
        if body.telegram_channel_id is not None:
            lib.telegram_channel_id = body.telegram_channel_id
        if body.is_active is not None:
            lib.is_active = body.is_active
        if body.requires_stars is not None:
            lib.requires_stars = body.requires_stars
        if body.display_order is not None:
            lib.display_order = body.display_order

        session.commit()
        session.refresh(lib)

        series_count = session.scalar(
            select(func.count(TVSeries.id)).where(TVSeries.library_id == lib.id)
        ) or 0
        series_with_tmdb = session.scalar(
            select(func.count(TVSeries.id)).where(
                TVSeries.library_id == lib.id,
                TVSeries.tmdb_tv_id.isnot(None),
            )
        ) or 0

        return TVLibraryDetailResponse(
            id=lib.id,
            name=lib.name,
            name_en=lib.name_en,
            slug=lib.slug,
            telegram_channel=lib.telegram_channel,
            telegram_channel_id=lib.telegram_channel_id,
            is_active=lib.is_active,
            requires_stars=bool(lib.requires_stars),
            series_count=series_count,
            series_with_tmdb=series_with_tmdb,
            series_without_tmdb=series_count - series_with_tmdb,
            display_order=lib.display_order if lib.display_order is not None else 0,
        )


@router.delete("/tv-libraries/{library_id}", status_code=204)
def admin_delete_tv_library(library_id: int, request: Request):
    """Delete a TV library and all its associated series."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        lib = session.execute(
            select(TVLibrary).where(TVLibrary.id == library_id)
        ).scalar_one_or_none()
        if not lib:
            raise HTTPException(404, "TV Library not found")

        session.query(TVSeries).filter(TVSeries.library_id == library_id).delete()
        session.delete(lib)
        session.commit()
    return None


@router.post("/tv-libraries/{library_id}/scan", response_model=TaskResponse)
def admin_scan_tv_library(library_id: int, request: Request):
    """Launch scraper for a TV library's Telegram channel."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        lib = session.execute(
            select(TVLibrary).where(TVLibrary.id == library_id)
        ).scalar_one_or_none()
        if not lib:
            raise HTTPException(404, "TV Library not found")
        channel = lib.telegram_channel

    tasks = _get_tasks(request)
    task = tasks.launch_tv_scan(library_id, channel, f"TV Scan: {channel}")
    return TaskResponse(**task.to_dict())


@router.post("/tv-libraries/{library_id}/update-tmdb", response_model=TaskResponse)
def admin_update_tv_tmdb_library(library_id: int, request: Request):
    """Launch TMDB updater for a TV library."""
    SessionLocal = _get_session_factory(request)
    with SessionLocal() as session:
        lib = session.execute(
            select(TVLibrary).where(TVLibrary.id == library_id)
        ).scalar_one_or_none()
        if not lib:
            raise HTTPException(404, "TV Library not found")

    tasks = _get_tasks(request)
    task = tasks.launch_tv_tmdb_update(library_id, f"TV TMDB update: library {library_id}")
    return TaskResponse(**task.to_dict())


# ------------------------------------------------------------------
# File Upload & Supabase Storage Helpers
# ------------------------------------------------------------------

logger = logging.getLogger("backend.admin")

MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_IMAGE_CONTENT_TYPES = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
ALLOWED_IMAGE_EXTENSIONS = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
CANONICAL_MIME_BY_EXT = {
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
SUPABASE_PUBLIC_PATH_PREFIX = "/storage/v1/object/public/"


def _detect_image_extension(content: bytes) -> str | None:
    """Inspect magic bytes and return canonical extension for JPG, PNG, or WEBP."""
    if content.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return ".webp"
    return None


def _get_supabase_storage_config() -> tuple[str, str, str] | None:
    """Return ``(url, service_role_key, bucket)`` if Supabase Storage is configured."""
    supabase_url = get_supabase_url()
    service_key = get_supabase_service_role_key()
    if not supabase_url or not service_key:
        return None
    return supabase_url, service_key, get_supabase_storage_bucket()


def _upload_to_supabase_storage(
    supabase_url: str,
    service_key: str,
    bucket: str,
    filename: str,
    content: bytes,
    mime_type: str,
) -> str:
    """Upload image bytes to Supabase Storage REST API and return its public URL."""
    encoded_bucket = quote(bucket, safe="")
    encoded_filename = quote(filename, safe="")
    upload_endpoint = f"{supabase_url}/storage/v1/object/{encoded_bucket}/{encoded_filename}"
    headers = {
        "Authorization": f"Bearer {service_key}",
        "apikey": service_key,
        "Content-Type": mime_type,
        "x-upsert": "false",
    }
    response = requests.post(upload_endpoint, headers=headers, data=content, timeout=30)
    if not (200 <= response.status_code < 300):
        logger.error(
            "Supabase Storage upload failed: status=%s body=%s",
            response.status_code,
            response.text[:300],
        )
        raise RuntimeError(f"Supabase Storage returned HTTP {response.status_code}")

    return f"{supabase_url}{SUPABASE_PUBLIC_PATH_PREFIX}{encoded_bucket}/{encoded_filename}"


def _extract_supabase_object(image_url: str, supabase_url: str, expected_bucket: str) -> tuple[str, str] | None:
    """Extract ``(bucket, object_path)`` if ``image_url`` points to our Supabase bucket."""
    try:
        target = urlparse(image_url)
        configured = urlparse(supabase_url)
    except ValueError:
        return None

    if (
        target.scheme.lower() != configured.scheme.lower()
        or target.netloc.lower() != configured.netloc.lower()
    ):
        return None

    if not target.path.startswith(SUPABASE_PUBLIC_PATH_PREFIX):
        return None

    remainder = target.path[len(SUPABASE_PUBLIC_PATH_PREFIX):]
    if "/" not in remainder:
        return None

    raw_bucket, raw_object = remainder.split("/", 1)
    bucket = unquote(raw_bucket).strip("/")
    object_path = unquote(raw_object).lstrip("/")

    if bucket != expected_bucket or not object_path:
        return None
    if ".." in Path(object_path).parts:
        return None

    return bucket, object_path


def _delete_old_image_safely(image_url: str | None) -> None:
    """Best-effort deletion of a replaced/removed featured image from storage."""
    if not image_url:
        return

    config = _get_supabase_storage_config()
    if config is not None:
        supabase_url, service_key, bucket = config
        parsed = _extract_supabase_object(image_url, supabase_url, bucket)
        if parsed is not None:
            obj_bucket, obj_path = parsed
            delete_endpoint = (
                f"{supabase_url}/storage/v1/object/"
                f"{quote(obj_bucket, safe='')}/{quote(obj_path, safe='/')}"
            )
            headers = {
                "Authorization": f"Bearer {service_key}",
                "apikey": service_key,
            }
            try:
                response = requests.delete(delete_endpoint, headers=headers, timeout=15)
                if not (200 <= response.status_code < 300):
                    logger.warning(
                        "Failed to delete old image from Supabase Storage (%s): status=%s body=%s",
                        obj_path,
                        response.status_code,
                        response.text[:300],
                    )
            except requests.RequestException as exc:
                logger.warning(
                    "Error deleting old image from Supabase Storage (%s): %s",
                    obj_path,
                    exc,
                )
            return

    # Local fallback cleanup when an image was saved under /uploads/<filename>
    if image_url.startswith("/uploads/"):
        filename = image_url[len("/uploads/"):]
        if filename and Path(filename).name == filename:
            local_path = Path("uploads") / filename
            try:
                if local_path.is_file():
                    local_path.unlink()
            except OSError as exc:
                logger.warning("Failed to delete local upload (%s): %s", local_path, exc)


def _is_poster_still_referenced(series_queries, poster_url: str) -> bool:
    return any(
        item.get("poster_url") == poster_url
        for item in series_queries.get_featured_tv_series()
    )


@router.post("/upload-image")
async def admin_upload_image(file: UploadFile = File(...)):
    """Upload a JPG/PNG/WEBP image (max 5 MB) to Supabase Storage (with local dev fallback)."""
    content_type = (file.content_type or "").split(";", 1)[0].strip().lower()
    if content_type not in ALLOWED_IMAGE_CONTENT_TYPES:
        raise HTTPException(400, "Only JPG, PNG, and WEBP images are allowed.")

    declared_ext = Path(file.filename or "").suffix.lower()
    if declared_ext and declared_ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(400, "Only JPG, PNG, and WEBP images are allowed.")

    content = await file.read(MAX_IMAGE_SIZE_BYTES + 1)
    if not content:
        raise HTTPException(400, "Uploaded file is empty.")
    if len(content) > MAX_IMAGE_SIZE_BYTES:
        raise HTTPException(413, "Image size must not exceed 5 MB.")

    canonical_ext = _detect_image_extension(content)
    if canonical_ext is None:
        raise HTTPException(400, "Invalid image content. Only JPG, PNG, and WEBP images are allowed.")

    mime_type = CANONICAL_MIME_BY_EXT[canonical_ext]
    filename = f"{uuid.uuid4().hex}{canonical_ext}"

    supabase_config = _get_supabase_storage_config()
    if supabase_config is not None:
        supabase_url, service_key, bucket = supabase_config
        try:
            public_url = await asyncio.to_thread(
                _upload_to_supabase_storage,
                supabase_url,
                service_key,
                bucket,
                filename,
                content,
                mime_type,
            )
        except (requests.RequestException, RuntimeError) as exc:
            logger.error("Upload to Supabase Storage failed: %s", exc)
            raise HTTPException(502, "Failed to upload image to Supabase Storage.") from exc
        return {"url": public_url}

    logger.warning(
        "SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY is not configured; falling back to local uploads/ storage."
    )
    upload_dir = Path("uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)
    target_path = upload_dir / filename
    with open(target_path, "wb") as f:
        f.write(content)

    return {"url": f"/uploads/{filename}"}


# ------------------------------------------------------------------
# Featured TV Series CRUD Endpoints
# ------------------------------------------------------------------

@router.get("/featured-tv", response_model=FeaturedTVListResponse)
def admin_list_featured_tv(request: Request) -> FeaturedTVListResponse:
    """Return all manually managed featured TV series entries."""
    series_queries = request.app.state.series_queries
    return FeaturedTVListResponse(items=series_queries.get_featured_tv_series())


@router.post("/featured-tv", response_model=FeaturedTVResponse)
def admin_create_featured_tv(body: FeaturedTVCreateRequest, request: Request) -> FeaturedTVResponse:
    """Create a new manually managed featured TV series entry."""
    series_queries = request.app.state.series_queries
    created = series_queries.create_featured_tv_series(body.model_dump())
    return FeaturedTVResponse(**created)


@router.put("/featured-tv/{item_id}", response_model=FeaturedTVResponse)
def admin_update_featured_tv(item_id: int, body: FeaturedTVUpdateRequest, request: Request) -> FeaturedTVResponse:
    """Update an existing featured TV series entry and clean up replaced image."""
    series_queries = request.app.state.series_queries
    existing = series_queries.get_featured_tv_series_by_id(item_id)
    if existing is None:
        raise HTTPException(404, "Featured TV Series entry not found")

    old_poster_url = existing.get("poster_url")
    payload = body.model_dump(exclude_unset=True)
    updated = series_queries.update_featured_tv_series(item_id, payload)
    if updated is None:
        raise HTTPException(404, "Featured TV Series entry not found")

    if (
        old_poster_url
        and updated.get("poster_url") != old_poster_url
        and not _is_poster_still_referenced(series_queries, old_poster_url)
    ):
        _delete_old_image_safely(old_poster_url)

    return FeaturedTVResponse(**updated)


@router.delete("/featured-tv/{item_id}")
def admin_delete_featured_tv(item_id: int, request: Request):
    """Delete a featured TV series entry and clean up its image."""
    series_queries = request.app.state.series_queries
    existing = series_queries.get_featured_tv_series_by_id(item_id)
    if existing is None:
        raise HTTPException(404, "Featured TV Series entry not found")

    old_poster_url = existing.get("poster_url")
    success = series_queries.delete_featured_tv_series(item_id)
    if not success:
        raise HTTPException(404, "Featured TV Series entry not found")

    if old_poster_url and not _is_poster_still_referenced(series_queries, old_poster_url):
        _delete_old_image_safely(old_poster_url)

    return {"status": "success", "message": f"Deleted featured TV series {item_id}"}

