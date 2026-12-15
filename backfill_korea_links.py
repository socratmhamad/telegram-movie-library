"""
backfill_korea_links.py — Dry-run (by default) backfill for Korea TV library links.

Reads TV series in the Korea library where ``telegram_channel_link IS NULL``,
scans ``https://t.me/xxqtv`` via Telethon using the updated link extractor
(visible text -> MessageEntityTextUrl -> inline reply_markup buttons, excluding
the general channel URL ``https://t.me/xxqtv``), matches posts to existing
rows, and prints a verification report.

By default, runs in ``--dry-run`` mode without modifying the database.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from dotenv import load_dotenv
from rapidfuzz import fuzz
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from config import BASE_DIR, settings
from database.models import get_db_url
from database.tv_models import TVLibrary, TVSeries
from scraper.telegram_client import get_telegram_client
from scraper.tv_scraper import SeriesRecord, TelegramSeriesScraper

DEFAULT_CHANNEL = "https://t.me/xxqtv"
REQUESTED_KOREA_LIBRARY_ID = 4
FUZZY_HINT_THRESHOLD = 80


def _create_session_factory(db_url: str) -> sessionmaker:
    """Create a SQLAlchemy sessionmaker without executing any schema DDL."""
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)

    engine_kwargs: dict[str, object] = {}
    if db_url.startswith("postgresql"):
        engine_kwargs["pool_pre_ping"] = True
        engine_kwargs["pool_recycle"] = 300

    engine = create_engine(db_url, **engine_kwargs)
    return sessionmaker(bind=engine)


def _normalize_title(title: str) -> str:
    return re.sub(r"\s+", " ", title.strip().lower())


def _normalize_channel_key(channel: str) -> str:
    raw = channel.strip()
    if raw.startswith("@"):
        return raw[1:].strip("/").lower()
    if "://" in raw or raw.lower().startswith(("t.me/", "telegram.me/")):
        parts = urlsplit(raw if "://" in raw else f"https://{raw}")
        return parts.path.strip("/").lower()
    return raw.strip("/").lower()


@dataclass(frozen=True)
class MatchedLink:
    series_id: int
    title: str
    message_id: int
    extracted_link: str


@dataclass(frozen=True)
class UnresolvedSeries:
    series_id: int
    title: str
    reason: str
    details: str = ""


@dataclass
class BackfillReport:
    library_id: int
    library_name: str
    channel: str
    total_in_library: int = 0
    already_with_link: int = 0
    target_null_links: int = 0
    messages_scanned: int = 0
    parsed_posts: int = 0
    matched: list[MatchedLink] = field(default_factory=list)
    unresolved: list[UnresolvedSeries] = field(default_factory=list)
    resolution_note: str | None = None


def _resolve_db_url(use_local: bool) -> str:
    load_dotenv(BASE_DIR / ".env")
    if use_local:
        return get_db_url(None, settings.database_path)
    db_url = os.getenv("DATABASE_URL") or settings.database_url
    return get_db_url(db_url, settings.database_path)


def _resolve_library(
    session,
    requested_library_id: int | None,
    channel: str,
    *,
    allow_channel_fallback: bool,
) -> tuple[TVLibrary | None, str | None]:
    """Find the target TVLibrary row, noting any ID mismatch with Korea channel."""
    lookup_id = (
        requested_library_id
        if requested_library_id is not None
        else REQUESTED_KOREA_LIBRARY_ID
    )
    lib = session.execute(
        select(TVLibrary).where(TVLibrary.id == lookup_id)
    ).scalar_one_or_none()
    if lib is not None:
        return lib, None

    if not allow_channel_fallback:
        return None, None

    target_key = _normalize_channel_key(channel)
    all_libs = session.execute(select(TVLibrary).order_by(TVLibrary.id)).scalars().all()
    for candidate in all_libs:
        if _normalize_channel_key(candidate.telegram_channel) == target_key:
            note = (
                f"library_id={lookup_id} does not exist in tv_libraries; "
                f"matched channel {channel} to library_id={candidate.id} ({candidate.name})."
            )
            return candidate, note

    return None, None


async def _scan_channel_records(channel: str) -> tuple[int, list[SeriesRecord]]:
    scanned = 0
    records: list[SeriesRecord] = []
    async with get_telegram_client() as client:
        scraper = TelegramSeriesScraper(client, channel)
        async for message in client.iter_messages(channel, limit=None):
            scanned += 1
            records.extend(scraper._parse_message_multi(message))
    return scanned, records


def _match_series(
    null_series: list[tuple[int, str]],
    records: list[SeriesRecord],
) -> tuple[list[MatchedLink], list[UnresolvedSeries]]:
    by_norm_title: dict[str, list[SeriesRecord]] = defaultdict(list)
    for rec in records:
        by_norm_title[_normalize_title(rec.title)].append(rec)

    matched: list[MatchedLink] = []
    unresolved: list[UnresolvedSeries] = []

    for series_id, db_title in null_series:
        key = _normalize_title(db_title)
        hits = by_norm_title.get(key, [])

        if hits:
            unique_links = {hit.telegram_link: hit for hit in hits if hit.telegram_link}
            if len(unique_links) == 1:
                chosen_link, chosen_rec = next(iter(unique_links.items()))
                matched.append(
                    MatchedLink(
                        series_id=series_id,
                        title=db_title,
                        message_id=chosen_rec.message_id,
                        extracted_link=chosen_link,
                    )
                )
            elif len(unique_links) > 1:
                candidates_summary = ", ".join(
                    f"msg#{hit.message_id}={hit.telegram_link}"
                    for hit in hits
                    if hit.telegram_link
                )
                unresolved.append(
                    UnresolvedSeries(
                        series_id=series_id,
                        title=db_title,
                        reason="uncertain_conflicting_links",
                        details=candidates_summary,
                    )
                )
            else:
                msg_ids = ", ".join(f"msg#{hit.message_id}" for hit in hits)
                unresolved.append(
                    UnresolvedSeries(
                        series_id=series_id,
                        title=db_title,
                        reason="no_link_in_post",
                        details=msg_ids,
                    )
                )
            continue

        # No exact title match: inspect best fuzzy title only for diagnostic reporting
        best_score = 0.0
        best_candidate = ""
        for cand_key, cand_hits in by_norm_title.items():
            score = fuzz.ratio(key, cand_key)
            if score > best_score:
                best_score = score
                best_candidate = cand_hits[0].title

        detail = (
            f"closest='{best_candidate}' ({best_score:.0f}%)"
            if best_score >= FUZZY_HINT_THRESHOLD
            else "no close title match"
        )
        unresolved.append(
            UnresolvedSeries(
                series_id=series_id,
                title=db_title,
                reason="not_found_in_channel",
                details=detail,
            )
        )

    return matched, unresolved


def _print_report(report: BackfillReport, *, dry_run: bool, examples_limit: int = 5) -> None:
    mode_label = "DRY RUN (read-only; zero DB writes)" if dry_run else "APPLY MODE"
    no_link_count = sum(1 for item in report.unresolved if item.reason == "no_link_in_post")
    uncertain_count = sum(1 for item in report.unresolved if item.reason == "uncertain_conflicting_links")
    not_found_count = sum(1 for item in report.unresolved if item.reason == "not_found_in_channel")

    print()
    print("=" * 70)
    print(f"  KOREA TV SERIES TELEGRAM LINK BACKFILL — {mode_label}")
    print("=" * 70)
    if report.resolution_note:
        print(f"  [NOTE] {report.resolution_note}")
    print(f"  Library ID                        : {report.library_id} ({report.library_name})")
    print(f"  Telegram Channel                  : {report.channel}")
    print(f"  Messages Scanned                  : {report.messages_scanned}")
    print(f"  Parsed Channel Posts              : {report.parsed_posts}")
    print("-" * 70)
    print(f"  Total series in library           : {report.total_in_library}")
    print(f"  Already had telegram_channel_link : {report.already_with_link}")
    print(f"  Series with NULL link (checked)   : {report.target_null_links}")
    print(f"  Matched & extracted valid link    : {len(report.matched)}")
    print(f"  Missing link or uncertain match   : {len(report.unresolved)}")
    print(f"    - Post found, no link present   : {no_link_count}")
    print(f"    - Uncertain (conflicting links) : {uncertain_count}")
    print(f"    - Not found in channel          : {not_found_count}")
    print("=" * 70)

    if report.matched:
        print(f"\nVerification examples (first {min(examples_limit, len(report.matched))} matched):")
        for idx, item in enumerate(report.matched[:examples_limit], start=1):
            print(
                f"  {idx}. [id={item.series_id}] {item.title} "
                f"(msg #{item.message_id}) -> {item.extracted_link}"
            )

    if report.unresolved:
        print("\nSeries without link or with uncertain match:")
        for item in report.unresolved:
            detail_part = f" | {item.details}" if item.details else ""
            print(f"  - [id={item.series_id}] {item.title} [{item.reason}{detail_part}]")

    print()
    if dry_run:
        print("DRY RUN COMPLETE: No database UPDATE/INSERT/DELETE statements were executed.")


async def run_backfill(
    *,
    requested_library_id: int | None,
    channel: str,
    dry_run: bool,
    use_local: bool,
    examples_limit: int,
) -> int:
    db_url = _resolve_db_url(use_local)
    SessionLocal = _create_session_factory(db_url)

    with SessionLocal() as session:
        # Strict safeguard: --apply requires an explicit existing library_id
        lib, note = _resolve_library(
            session,
            requested_library_id,
            channel,
            allow_channel_fallback=dry_run and requested_library_id is None,
        )

        if lib is None:
            effective_id = (
                requested_library_id
                if requested_library_id is not None
                else REQUESTED_KOREA_LIBRARY_ID
            )
            hint_lib, hint_note = _resolve_library(
                session, None, channel, allow_channel_fallback=True
            )
            print(
                f"ERROR: Target library_id={effective_id} not found in tv_libraries."
            )
            if hint_lib is not None:
                print(
                    f"HINT: Channel {channel} is registered as library_id={hint_lib.id} "
                    f"({hint_lib.name}). Pass --library-id {hint_lib.id} or omit --library-id for dry-run auto-detection."
                )
            elif hint_note:
                print(f"HINT: {hint_note}")
            return 1

        total_in_library = session.scalar(
            select(func.count(TVSeries.id)).where(TVSeries.library_id == lib.id)
        ) or 0
        already_with_link = session.scalar(
            select(func.count(TVSeries.id)).where(
                TVSeries.library_id == lib.id,
                TVSeries.telegram_channel_link.isnot(None),
            )
        ) or 0
        rows = session.execute(
            select(TVSeries.id, TVSeries.title)
            .where(
                TVSeries.library_id == lib.id,
                TVSeries.telegram_channel_link.is_(None),
            )
            .order_by(TVSeries.id)
        ).all()
        null_series = [(int(row.id), str(row.title)) for row in rows]
        lib_id = int(lib.id)
        lib_name = str(lib.name)

    messages_scanned, records = await _scan_channel_records(channel)
    matched, unresolved = _match_series(null_series, records)

    report = BackfillReport(
        library_id=lib_id,
        library_name=lib_name,
        channel=channel,
        total_in_library=total_in_library,
        already_with_link=already_with_link,
        target_null_links=len(null_series),
        messages_scanned=messages_scanned,
        parsed_posts=len(records),
        matched=matched,
        unresolved=unresolved,
        resolution_note=note,
    )
    _print_report(report, dry_run=dry_run, examples_limit=examples_limit)

    if dry_run:
        return 0

    if not matched:
        print("No certain links to update.")
        return 0

    with SessionLocal() as session:
        updated = 0
        for item in matched:
            series = session.execute(
                select(TVSeries).where(
                    TVSeries.id == item.series_id,
                    TVSeries.library_id == lib_id,
                    TVSeries.telegram_channel_link.is_(None),
                )
            ).scalar_one_or_none()
            if series is not None:
                series.telegram_channel_link = item.extracted_link
                updated += 1
        session.commit()
    print(f"Applied updates to {updated} tv_series rows (NULL links only).")
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="Backfill missing telegram_channel_link values for the Korea TV library (dry-run by default)."
    )
    parser.add_argument(
        "--library-id",
        type=int,
        default=None,
        help="Target tv_libraries.id (defaults to checking library_id=4 or resolving Korea channel https://t.me/xxqtv in dry-run).",
    )
    parser.add_argument(
        "--channel",
        default=DEFAULT_CHANNEL,
        help=f"Telegram channel URL to scan (default: {DEFAULT_CHANNEL}).",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview matches and print report without writing to database (default).",
    )
    mode_group.add_argument(
        "--apply",
        action="store_true",
        help="Persist extracted links to tv_series where telegram_channel_link IS NULL.",
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help="Use local SQLite DATABASE_PATH instead of DATABASE_URL.",
    )
    parser.add_argument(
        "--examples",
        type=int,
        default=5,
        help="Number of matched verification examples to display (default: 5).",
    )
    args = parser.parse_args()

    dry_run = not args.apply
    return asyncio.run(
        run_backfill(
            requested_library_id=args.library_id,
            channel=args.channel,
            dry_run=dry_run,
            use_local=args.local,
            examples_limit=args.examples,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
