"""Global Search API router — searches movies & series across active libraries and merges duplicates."""

from __future__ import annotations

import json
import math
import re
from typing import Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel
from sqlalchemy import func, or_, select

from backend.database import (
    TMDB_IMAGE_BASE,
    build_movie_telegram_link,
    format_telegram_channel_url,
)
from database.models import Library, Movie, TMDBMovie, TelegramMessage
from database.tv_models import TVLibrary, TMDBTVSeries, TVSeries

router = APIRouter(prefix="/api", tags=["search"])


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------

class WatchSourceResponse(BaseModel):
    item_id: int
    library_id: int
    library_name: str
    library_name_en: str | None = None
    library_slug: str
    library_channel_url: str | None = None
    watch_url: str | None = None
    requires_stars: bool = False
    display_order: int = 0


class GlobalSearchItem(BaseModel):
    group_key: str
    media_type: Literal["movie", "series"]
    primary_id: int
    tmdb_id: int | None = None
    title: str
    original_title: str | None = None
    poster_url: str | None = None
    release_date: str | None = None
    vote_average: float | None = None
    runtime: int | None = None
    number_of_seasons: int | None = None
    number_of_episodes: int | None = None
    genres: list[str] = []
    source_count: int = 0
    sources: list[WatchSourceResponse] = []


class GlobalSearchCounts(BaseModel):
    all: int = 0
    movie: int = 0
    series: int = 0


class GlobalSearchResponse(BaseModel):
    query: str
    type: Literal["all", "movie", "series"]
    items: list[GlobalSearchItem]
    total: int
    page: int
    page_size: int
    total_pages: int
    counts: GlobalSearchCounts


# ---------------------------------------------------------------------------
# Normalization, ranking, and grouping helpers
# ---------------------------------------------------------------------------

def _normalize_title(title: str | None) -> str:
    return re.sub(r"\s+", " ", (title or "").strip().lower())


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _parse_genres(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str) and raw:
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, list) else []
        except (json.JSONDecodeError, TypeError):
            return []
    return []


def _poster_url(poster_path: str | None) -> str | None:
    if not poster_path:
        return None
    return f"{TMDB_IMAGE_BASE}/w500{poster_path}"


def _match_rank(norm_query: str, titles: list[str | None]) -> int:
    best = 3
    for t in titles:
        norm_t = _normalize_title(t)
        if not norm_t:
            continue
        if norm_t == norm_query:
            return 0
        if norm_t.startswith(norm_query):
            best = min(best, 1)
        elif norm_query in norm_t:
            best = min(best, 2)
    return best


def _group_key(media_type: Literal["movie", "series"], tmdb_id: int | None, title: str) -> str:
    if tmdb_id is not None:
        return f"{media_type}:tmdb:{tmdb_id}"
    return f"{media_type}:title:{_normalize_title(title)}"


def _source_sort_key(src: dict[str, Any]) -> tuple[int, int, int]:
    # Free libraries first (0), may-require-stars libraries last (1)
    return (1 if src["requires_stars"] else 0, src["display_order"], src["library_id"])


def _upsert_source(source_map: dict[int, dict[str, Any]], candidate: dict[str, Any]) -> None:
    lib_id = candidate["library_id"]
    existing = source_map.get(lib_id)
    if existing is None:
        source_map[lib_id] = candidate
        return
    # Prefer an entry that has a watch_url; otherwise keep the lower item_id
    cand_has_url = bool(candidate.get("watch_url"))
    exist_has_url = bool(existing.get("watch_url"))
    if cand_has_url and not exist_has_url:
        source_map[lib_id] = candidate
    elif cand_has_url == exist_has_url and candidate["item_id"] < existing["item_id"]:
        source_map[lib_id] = candidate


def _update_group_metadata(
    group: dict[str, Any],
    *,
    item_id: int,
    raw_title: str,
    tmdb_title: str | None,
    original_title: str | None,
    tmdb_id: int | None,
    poster_path: str | None,
    release_date: str | None,
    vote_average: float | None,
    runtime: int | None,
    number_of_seasons: int | None,
    number_of_episodes: int | None,
    genres_raw: Any,
    norm_query: str,
) -> None:
    group["titles_for_rank"].extend([raw_title, tmdb_title, original_title])
    group["match_rank"] = min(
        group["match_rank"],
        _match_rank(norm_query, [raw_title, tmdb_title, original_title]),
    )

    candidate_poster = _poster_url(poster_path)
    has_better_meta = (
        (candidate_poster and not group["poster_url"])
        or (
            bool(candidate_poster) == bool(group["poster_url"])
            and tmdb_id is not None
            and group["tmdb_id"] is None
        )
    )
    if has_better_meta:
        group["primary_id"] = item_id
        if tmdb_id is not None:
            group["tmdb_id"] = tmdb_id
        if tmdb_title:
            group["title"] = tmdb_title
        elif not group["title"]:
            group["title"] = raw_title
        if original_title:
            group["original_title"] = original_title
        if candidate_poster:
            group["poster_url"] = candidate_poster
        if release_date:
            group["release_date"] = release_date
        if vote_average is not None:
            group["vote_average"] = vote_average
        if runtime is not None:
            group["runtime"] = runtime
        if number_of_seasons is not None:
            group["number_of_seasons"] = number_of_seasons
        if number_of_episodes is not None:
            group["number_of_episodes"] = number_of_episodes
        parsed_genres = _parse_genres(genres_raw)
        if parsed_genres:
            group["genres"] = parsed_genres
    else:
        # Fill in any missing fields from sibling rows
        if not group["title"]:
            group["title"] = tmdb_title or raw_title
        if not group["original_title"] and original_title:
            group["original_title"] = original_title
        if not group["release_date"] and release_date:
            group["release_date"] = release_date
        if group["vote_average"] is None and vote_average is not None:
            group["vote_average"] = vote_average
        if group["runtime"] is None and runtime is not None:
            group["runtime"] = runtime
        if group["number_of_seasons"] is None and number_of_seasons is not None:
            group["number_of_seasons"] = number_of_seasons
        if group["number_of_episodes"] is None and number_of_episodes is not None:
            group["number_of_episodes"] = number_of_episodes
        if not group["genres"]:
            group["genres"] = _parse_genres(genres_raw)


def _new_group(
    *,
    key: str,
    media_type: Literal["movie", "series"],
    item_id: int,
    tmdb_id: int | None,
    title: str,
    original_title: str | None,
    poster_url: str | None,
    release_date: str | None,
    vote_average: float | None,
    runtime: int | None,
    number_of_seasons: int | None,
    number_of_episodes: int | None,
    genres: list[str],
    match_rank: int,
    titles_for_rank: list[str | None],
) -> dict[str, Any]:
    return {
        "group_key": key,
        "media_type": media_type,
        "primary_id": item_id,
        "tmdb_id": tmdb_id,
        "title": title,
        "original_title": original_title,
        "poster_url": poster_url,
        "release_date": release_date,
        "vote_average": vote_average,
        "runtime": runtime,
        "number_of_seasons": number_of_seasons,
        "number_of_episodes": number_of_episodes,
        "genres": genres,
        "match_rank": match_rank,
        "titles_for_rank": titles_for_rank,
        "lib_ids": set(),
        "raw_entries": [],
        "sources_map": {},
    }


def _group_sort_key(group: dict[str, Any]) -> tuple[int, int, int, float, str]:
    return (
        group["match_rank"],
        0 if group["poster_url"] else 1,
        -len(group["lib_ids"]),
        -(group["vote_average"] or 0.0),
        (group["title"] or "").lower(),
    )


def _fetch_movie_groups(session, pattern: str, norm_query: str) -> dict[str, dict[str, Any]]:
    active_filter = or_(Library.is_active == True, Library.is_active.is_(None))  # noqa: E712
    stmt = (
        select(Movie, Library, TMDBMovie)
        .join(Library, Movie.library_id == Library.id)
        .outerjoin(TMDBMovie, Movie.tmdb_movie_id == TMDBMovie.id)
        .where(active_filter)
        .where(
            or_(
                Movie.title.ilike(pattern, escape="\\"),
                TMDBMovie.title.ilike(pattern, escape="\\"),
                TMDBMovie.original_title.ilike(pattern, escape="\\"),
            )
        )
    )

    groups: dict[str, dict[str, Any]] = {}
    for movie, lib, tmdb in session.execute(stmt).all():
        tmdb_id = tmdb.tmdb_id if tmdb else None
        tmdb_title = tmdb.title if tmdb else None
        original_title = tmdb.original_title if tmdb else None
        key = _group_key("movie", tmdb_id, tmdb_title or movie.title)
        rank = _match_rank(norm_query, [movie.title, tmdb_title, original_title])

        if key not in groups:
            groups[key] = _new_group(
                key=key,
                media_type="movie",
                item_id=movie.id,
                tmdb_id=tmdb_id,
                title=tmdb_title or movie.title,
                original_title=original_title,
                poster_url=_poster_url(tmdb.poster_path if tmdb else None),
                release_date=tmdb.release_date if tmdb else None,
                vote_average=tmdb.vote_average if tmdb else None,
                runtime=tmdb.runtime if tmdb else None,
                number_of_seasons=None,
                number_of_episodes=None,
                genres=_parse_genres(tmdb.genres if tmdb else None),
                match_rank=rank,
                titles_for_rank=[movie.title, tmdb_title, original_title],
            )
        else:
            _update_group_metadata(
                groups[key],
                item_id=movie.id,
                raw_title=movie.title,
                tmdb_title=tmdb_title,
                original_title=original_title,
                tmdb_id=tmdb_id,
                poster_path=tmdb.poster_path if tmdb else None,
                release_date=tmdb.release_date if tmdb else None,
                vote_average=tmdb.vote_average if tmdb else None,
                runtime=tmdb.runtime if tmdb else None,
                number_of_seasons=None,
                number_of_episodes=None,
                genres_raw=tmdb.genres if tmdb else None,
                norm_query=norm_query,
            )

        groups[key]["lib_ids"].add(lib.id)
        groups[key]["raw_entries"].append((movie, lib))
    return groups


def _fetch_series_groups(session, pattern: str, norm_query: str) -> dict[str, dict[str, Any]]:
    active_filter = or_(TVLibrary.is_active == True, TVLibrary.is_active.is_(None))  # noqa: E712
    stmt = (
        select(TVSeries, TVLibrary, TMDBTVSeries)
        .join(TVLibrary, TVSeries.library_id == TVLibrary.id)
        .outerjoin(TMDBTVSeries, TVSeries.tmdb_tv_id == TMDBTVSeries.id)
        .where(active_filter)
        .where(
            or_(
                TVSeries.title.ilike(pattern, escape="\\"),
                TMDBTVSeries.name.ilike(pattern, escape="\\"),
                TMDBTVSeries.original_name.ilike(pattern, escape="\\"),
            )
        )
    )

    groups: dict[str, dict[str, Any]] = {}
    for series, lib, tmdb in session.execute(stmt).all():
        tmdb_id = tmdb.tmdb_id if tmdb else None
        tmdb_name = tmdb.name if tmdb else None
        original_name = tmdb.original_name if tmdb else None
        key = _group_key("series", tmdb_id, tmdb_name or series.title)
        rank = _match_rank(norm_query, [series.title, tmdb_name, original_name])

        if key not in groups:
            groups[key] = _new_group(
                key=key,
                media_type="series",
                item_id=series.id,
                tmdb_id=tmdb_id,
                title=tmdb_name or series.title,
                original_title=original_name,
                poster_url=_poster_url(tmdb.poster_path if tmdb else None),
                release_date=tmdb.first_air_date if tmdb else None,
                vote_average=tmdb.vote_average if tmdb else None,
                runtime=None,
                number_of_seasons=tmdb.number_of_seasons if tmdb else None,
                number_of_episodes=tmdb.number_of_episodes if tmdb else None,
                genres=_parse_genres(tmdb.genres if tmdb else None),
                match_rank=rank,
                titles_for_rank=[series.title, tmdb_name, original_name],
            )
        else:
            _update_group_metadata(
                groups[key],
                item_id=series.id,
                raw_title=series.title,
                tmdb_title=tmdb_name,
                original_title=original_name,
                tmdb_id=tmdb_id,
                poster_path=tmdb.poster_path if tmdb else None,
                release_date=tmdb.first_air_date if tmdb else None,
                vote_average=tmdb.vote_average if tmdb else None,
                runtime=None,
                number_of_seasons=tmdb.number_of_seasons if tmdb else None,
                number_of_episodes=tmdb.number_of_episodes if tmdb else None,
                genres_raw=tmdb.genres if tmdb else None,
                norm_query=norm_query,
            )

        groups[key]["lib_ids"].add(lib.id)
        groups[key]["raw_entries"].append((series, lib))
    return groups


def _hydrate_movie_page_sources(session, movie_groups: list[dict[str, Any]]) -> None:
    if not movie_groups:
        return

    active_filter = or_(Library.is_active == True, Library.is_active.is_(None))  # noqa: E712
    by_key = {g["group_key"]: g for g in movie_groups}
    tmdb_ids = [g["tmdb_id"] for g in movie_groups if g["tmdb_id"] is not None]
    title_only_norms = {
        _normalize_title(g["title"])
        for g in movie_groups
        if g["tmdb_id"] is None and g["title"]
    }

    # Include siblings in active libraries sharing the same tmdb_id even if local title differs
    if tmdb_ids:
        sibling_stmt = (
            select(Movie, Library, TMDBMovie.tmdb_id)
            .join(Library, Movie.library_id == Library.id)
            .join(TMDBMovie, Movie.tmdb_movie_id == TMDBMovie.id)
            .where(active_filter)
            .where(TMDBMovie.tmdb_id.in_(tmdb_ids))
        )
        for movie, lib, tmdb_id in session.execute(sibling_stmt).all():
            key = f"movie:tmdb:{tmdb_id}"
            if key in by_key:
                by_key[key]["raw_entries"].append((movie, lib))
                by_key[key]["lib_ids"].add(lib.id)

    # Also catch case/whitespace-only sibling matches for items without tmdb_id
    if title_only_norms:
        lower_norms = list(title_only_norms)
        sibling_title_stmt = (
            select(Movie, Library)
            .join(Library, Movie.library_id == Library.id)
            .where(active_filter)
            .where(Movie.tmdb_movie_id.is_(None))
            .where(func.lower(func.trim(Movie.title)).in_(lower_norms))
        )
        for movie, lib in session.execute(sibling_title_stmt).all():
            key = _group_key("movie", None, movie.title)
            if key in by_key:
                by_key[key]["raw_entries"].append((movie, lib))
                by_key[key]["lib_ids"].add(lib.id)

    # Deduplicate raw movie IDs before fetching MIN(message_id) in one query
    all_movie_ids = {movie.id for g in movie_groups for movie, _ in g["raw_entries"]}
    first_msg_map: dict[int, int] = {}
    if all_movie_ids:
        msg_stmt = (
            select(TelegramMessage.movie_id, func.min(TelegramMessage.message_id))
            .where(TelegramMessage.movie_id.in_(all_movie_ids))
            .group_by(TelegramMessage.movie_id)
        )
        for movie_id, first_msg_id in session.execute(msg_stmt).all():
            if first_msg_id is not None:
                first_msg_map[movie_id] = int(first_msg_id)

    for g in movie_groups:
        seen_movie_ids: set[int] = set()
        for movie, lib in g["raw_entries"]:
            if movie.id in seen_movie_ids:
                continue
            seen_movie_ids.add(movie.id)
            watch_url = build_movie_telegram_link(lib, first_msg_map.get(movie.id))
            _upsert_source(
                g["sources_map"],
                {
                    "item_id": movie.id,
                    "library_id": lib.id,
                    "library_name": lib.name,
                    "library_name_en": lib.name_en,
                    "library_slug": lib.slug,
                    "library_channel_url": format_telegram_channel_url(lib.telegram_channel),
                    "watch_url": watch_url,
                    "requires_stars": bool(lib.requires_stars),
                    "display_order": lib.display_order if lib.display_order is not None else 0,
                },
            )


def _hydrate_series_page_sources(session, series_groups: list[dict[str, Any]]) -> None:
    if not series_groups:
        return

    active_filter = or_(TVLibrary.is_active == True, TVLibrary.is_active.is_(None))  # noqa: E712
    by_key = {g["group_key"]: g for g in series_groups}
    tmdb_ids = [g["tmdb_id"] for g in series_groups if g["tmdb_id"] is not None]
    title_only_norms = {
        _normalize_title(g["title"])
        for g in series_groups
        if g["tmdb_id"] is None and g["title"]
    }

    if tmdb_ids:
        sibling_stmt = (
            select(TVSeries, TVLibrary, TMDBTVSeries.tmdb_id)
            .join(TVLibrary, TVSeries.library_id == TVLibrary.id)
            .join(TMDBTVSeries, TVSeries.tmdb_tv_id == TMDBTVSeries.id)
            .where(active_filter)
            .where(TMDBTVSeries.tmdb_id.in_(tmdb_ids))
        )
        for series, lib, tmdb_id in session.execute(sibling_stmt).all():
            key = f"series:tmdb:{tmdb_id}"
            if key in by_key:
                by_key[key]["raw_entries"].append((series, lib))
                by_key[key]["lib_ids"].add(lib.id)

    if title_only_norms:
        lower_norms = list(title_only_norms)
        sibling_title_stmt = (
            select(TVSeries, TVLibrary)
            .join(TVLibrary, TVSeries.library_id == TVLibrary.id)
            .where(active_filter)
            .where(TVSeries.tmdb_tv_id.is_(None))
            .where(func.lower(func.trim(TVSeries.title)).in_(lower_norms))
        )
        for series, lib in session.execute(sibling_title_stmt).all():
            key = _group_key("series", None, series.title)
            if key in by_key:
                by_key[key]["raw_entries"].append((series, lib))
                by_key[key]["lib_ids"].add(lib.id)

    for g in series_groups:
        seen_series_ids: set[int] = set()
        for series, lib in g["raw_entries"]:
            if series.id in seen_series_ids:
                continue
            seen_series_ids.add(series.id)
            watch_url = format_telegram_channel_url(series.telegram_channel_link)
            _upsert_source(
                g["sources_map"],
                {
                    "item_id": series.id,
                    "library_id": lib.id,
                    "library_name": lib.name,
                    "library_name_en": lib.name_en,
                    "library_slug": lib.slug,
                    "library_channel_url": format_telegram_channel_url(lib.telegram_channel),
                    "watch_url": watch_url,
                    "requires_stars": bool(lib.requires_stars),
                    "display_order": lib.display_order if lib.display_order is not None else 0,
                },
            )


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@router.get("/search", response_model=GlobalSearchResponse)
def global_search(
    request: Request,
    q: str = Query("", description="Search query across movies and TV series"),
    type: Literal["all", "movie", "series"] = Query("all", description="Filter by media type"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(24, ge=1, le=60, description="Items per page"),
) -> GlobalSearchResponse:
    """Search movies & TV series across all active libraries, merging duplicates into one card."""
    cleaned_q = q.strip()
    if not cleaned_q:
        return GlobalSearchResponse(
            query="",
            type=type,
            items=[],
            total=0,
            page=page,
            page_size=page_size,
            total_pages=0,
            counts=GlobalSearchCounts(),
        )

    pattern = f"%{_escape_like(cleaned_q)}%"
    norm_query = _normalize_title(cleaned_q)
    SessionLocal = request.app.state.queries.SessionLocal

    with SessionLocal() as session:
        movie_groups = _fetch_movie_groups(session, pattern, norm_query)
        series_groups = _fetch_series_groups(session, pattern, norm_query)

        counts = GlobalSearchCounts(
            all=len(movie_groups) + len(series_groups),
            movie=len(movie_groups),
            series=len(series_groups),
        )

        if type == "movie":
            combined = list(movie_groups.values())
        elif type == "series":
            combined = list(series_groups.values())
        else:
            combined = list(movie_groups.values()) + list(series_groups.values())

        combined.sort(key=_group_sort_key)

        total = len(combined)
        total_pages = math.ceil(total / page_size) if page_size > 0 else 0
        offset = (page - 1) * page_size
        page_groups = combined[offset : offset + page_size]

        page_movies = [g for g in page_groups if g["media_type"] == "movie"]
        page_series = [g for g in page_groups if g["media_type"] == "series"]

        _hydrate_movie_page_sources(session, page_movies)
        _hydrate_series_page_sources(session, page_series)

        items: list[GlobalSearchItem] = []
        for g in page_groups:
            sorted_sources = sorted(g["sources_map"].values(), key=_source_sort_key)
            items.append(
                GlobalSearchItem(
                    group_key=g["group_key"],
                    media_type=g["media_type"],
                    primary_id=g["primary_id"],
                    tmdb_id=g["tmdb_id"],
                    title=g["title"],
                    original_title=g["original_title"],
                    poster_url=g["poster_url"],
                    release_date=g["release_date"],
                    vote_average=g["vote_average"],
                    runtime=g["runtime"],
                    number_of_seasons=g["number_of_seasons"],
                    number_of_episodes=g["number_of_episodes"],
                    genres=g["genres"],
                    source_count=len(sorted_sources),
                    sources=[WatchSourceResponse(**src) for src in sorted_sources],
                )
            )

        return GlobalSearchResponse(
            query=cleaned_q,
            type=type,
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
            counts=counts,
        )
