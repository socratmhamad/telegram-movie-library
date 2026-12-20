from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Iterable, List, Sequence
from urllib.parse import urlsplit

from telethon.tl.types import (
    KeyboardButtonUrl,
    KeyboardButtonUrlAuth,
    MessageEntityTextUrl,
)


TELEGRAM_LINK_PATTERN = re.compile(
    r"https?://(?:t|telegram)\.me/[^\s\"'<>]+",
    re.IGNORECASE,
)

TELEGRAM_HOSTS: frozenset[str] = frozenset({"t.me", "telegram.me"})
DEFAULT_EXCLUDED_HANDLES: frozenset[str] = frozenset({"xxqtv"})

NOISE_PATTERNS = (
    re.compile(r"\b(?:download|watch|series|season|episode|new link)\b", re.IGNORECASE),
    re.compile(r"https?://\S+", re.IGNORECASE),
    re.compile(r"@\w+"),
    re.compile(r"#[\w-]+"),
)


@dataclass(frozen=True)
class ParsedSeries:
    title: str
    telegram_link: str | None


def _build_exclusions(excluded_channels: Iterable[str] | None) -> tuple[set[str], set[str]]:
    """Build normalized general-channel handles and exact invite paths to ignore."""
    handles = set(DEFAULT_EXCLUDED_HANDLES)
    exact_paths: set[str] = set()

    for item in excluded_channels or ():
        raw = item.strip()
        if not raw:
            continue
        if raw.startswith("@"):
            handle = raw[1:].strip("/").lower()
            if handle:
                handles.add(handle)
            continue

        if "://" in raw or raw.lower().startswith(("t.me/", "telegram.me/")):
            candidate = raw if "://" in raw else f"https://{raw}"
            parts = urlsplit(candidate)
            if parts.netloc.lower() in TELEGRAM_HOSTS:
                path = parts.path.strip("/")
                if not path:
                    continue
                if path.startswith("+") or path.lower().startswith("joinchat/"):
                    exact_paths.add(path)
                else:
                    segments = [seg for seg in path.split("/") if seg]
                    if segments[0].lower() == "s" and len(segments) >= 2:
                        handles.add(segments[1].lower())
                    elif segments[0].lower() != "c":
                        handles.add(segments[0].lower())
            continue

        handles.add(raw.strip("/").lower())

    return handles, exact_paths


def _is_excluded_channel_link(url: str, handles: set[str], exact_paths: set[str]) -> bool:
    """Return True when *url* points to a general channel link rather than a series link."""
    parts = urlsplit(url)
    path = parts.path.strip("/")
    if not path:
        return True

    if path in exact_paths:
        return True

    path_lower = path.lower()
    if path_lower in handles:
        return True

    if path_lower.startswith("s/") and path_lower[2:].strip("/") in handles:
        return True

    return False


def _validate_telegram_url(
    raw_url: str,
    handles: set[str],
    exact_paths: set[str],
) -> str | None:
    """Return a clean Telegram URL if valid and not an excluded general channel link."""
    candidate = raw_url.strip().rstrip(".,;:!?)\"'")
    if not candidate or any(ch.isspace() for ch in candidate):
        return None

    parts = urlsplit(candidate)
    if parts.scheme.lower() not in {"http", "https"}:
        return None
    if parts.netloc.lower() not in TELEGRAM_HOSTS:
        return None
    if _is_excluded_channel_link(candidate, handles, exact_paths):
        return None

    return candidate


def extract_telegram_link(
    message_text: str | None = None,
    *,
    entities: Sequence[Any] | None = None,
    reply_markup: Any = None,
    excluded_channels: Iterable[str] | None = None,
) -> str | None:
    """Extract a series Telegram link in priority order:

    1. Visible links in the message text.
    2. Hidden hyperlinks in ``message.entities`` (``MessageEntityTextUrl``).
    3. Inline button URLs in ``message.reply_markup``.

    General channel links (such as ``https://t.me/xxqtv`` and any
    ``excluded_channels``) are skipped.
    """
    handles, exact_paths = _build_exclusions(excluded_channels)

    # 1. Visible text links
    if message_text:
        for match in TELEGRAM_LINK_PATTERN.finditer(message_text):
            valid = _validate_telegram_url(match.group(0), handles, exact_paths)
            if valid:
                return valid

    # 2. Hidden hyperlinks via MessageEntityTextUrl
    if entities:
        ordered_entities = sorted(
            entities,
            key=lambda entity: getattr(entity, "offset", 0),
        )
        for entity in ordered_entities:
            if isinstance(entity, MessageEntityTextUrl) or type(entity).__name__ == "MessageEntityTextUrl":
                raw_url = getattr(entity, "url", None)
                if isinstance(raw_url, str):
                    valid = _validate_telegram_url(raw_url, handles, exact_paths)
                    if valid:
                        return valid

    # 3. Inline buttons in reply_markup
    if reply_markup is not None:
        rows = getattr(reply_markup, "rows", None)
        if rows:
            for row in rows:
                for button in getattr(row, "buttons", ()):
                    if (
                        isinstance(button, (KeyboardButtonUrl, KeyboardButtonUrlAuth))
                        or type(button).__name__ in {"KeyboardButtonUrl", "KeyboardButtonUrlAuth"}
                    ):
                        raw_url = getattr(button, "url", None)
                        if isinstance(raw_url, str):
                            valid = _validate_telegram_url(raw_url, handles, exact_paths)
                            if valid:
                                return valid

    return None


def parse_series_message(
    message_text: str | None,
    *,
    entities: Sequence[Any] | None = None,
    reply_markup: Any = None,
    excluded_channels: Iterable[str] | None = None,
) -> ParsedSeries | None:
    """
    Extract a TV series title and Telegram channel link from a message.

    Expected message format:
    - Title on the first meaningful line
    - A t.me link in text, MessageEntityTextUrl hyperlink, or inline button
    """
    if not message_text:
        return None

    telegram_link = extract_telegram_link(
        message_text,
        entities=entities,
        reply_markup=reply_markup,
        excluded_channels=excluded_channels,
    )

    # Find the title from the first non-empty line
    candidates = [
        line.strip()
        for line in message_text.splitlines()
        if line.strip()
    ]

    for candidate in candidates:
        title = _clean_title(candidate)
        if _is_valid_title(title):
            return ParsedSeries(title=title, telegram_link=telegram_link)

    # Fallback: extract Arabic series title when no English title exists
    arabic_title = _extract_arabic_series_title(message_text)
    if arabic_title:
        return ParsedSeries(title=arabic_title, telegram_link=telegram_link)

    return None


# Match singular "مسلسل" / "لمسلسل" (never plural "مسلسلات" / "المسلسلات")
_ARABIC_SERIES_MARKER = re.compile(
    r"(?:^|[\s\u200e\u200f\u20e3\ufe0f:،,.\-–—()\[\]]|[^\w\u0600-\u06FF])ل?مسلسل(?:\s*[:\-–—]\s*|\s+)(.+)"
)

_ARABIC_NOISE_PATTERNS = (
    re.compile(r"https?://\S+", re.IGNORECASE),
    re.compile(r"@\w+"),
    re.compile(r"#[\w-]+"),
    # Keep Arabic letters, digits, Latin letters, whitespace, and basic punctuation
    re.compile(r"[^\u0600-\u06FF\u0660-\u0669A-Za-z0-9\s:.\-'\"،]"),
    # Availability / broadcast announcements
    re.compile(r"(?:ستتوفر|سيتوفر|تتوفر|توفرت|متوفر(?:ة|ه)?)\s+(?:بعد\s+قليل|ال[اآأإ]ن|قريب[اًاً]*|هنا)?"),
    re.compile(r"بعد\s+قليل"),
    re.compile(r"(?:على|في|من)\s+القنا[ةه]\s+(?:الرسمي[ةه]|الجديد[ةه])"),
    re.compile(r"(?:على|في)\s+قنا[تة](?:نا|كم)?"),
    re.compile(r"(?:على|في)\s+واتساب"),
    re.compile(r"و?حصري[اًاً]*\s*(?:(?:على|في)\s+قناتنا|هنا)?"),
    re.compile(r"(?:تعرض|يعرض|عرض)\s+(?:بتاريخ\s+\d+(?:\s+\S+)?|الليل[ةه]|اليوم|غد[اًاً]*|قريب[اًاً]*|هنا)"),
    re.compile(r"موعدكم\s+(?:الليل[ةه]|اليوم|غد[اًاً]*)"),
    # Episode & season labels (e.g. "الحلقة 197", "الموسم الثاني", "الموسم 2", "الموسم الاول والثاني")
    re.compile(r"(?:ال)?حلق[ةه]\s+(?:\d+[\d\s\-–—]*|(?:ال)?[اأإآ]?ول[ىي]|الثاني[ةه]?|الثالث[ةه]?|الرابع[ةه]?|الخامس[ةه]?|[اأإ]خير[ةه])?"),
    re.compile(r"حلقات\s+(?:جديد[ةه]|كامل[ةه]|مدبلج[ةه]|مترجم[ةه])?"),
    re.compile(r"(?:ال)?موسم\s+(?:(?:ال)?[اأإآ]?ول|الثاني|الثالث|الرابع|الخامس|السادس|\d+)(?:\s*و\s*(?:ال)?(?:ثاني|ثالث|رابع|خامس|سادس|\d+))?"),
    re.compile(r"(?:ال)?موسم(?:\s|$)"),
    # Dub/sub and trailing status words (with optional leading "و")
    re.compile(r"(?:^|\s)و?(?:مدبلج[ةه]?|مترجم[ةه]?|كامل[ةه]?|جديد[ةه]?|قريب[اًاً]*|ال[اآأإ]ن|هنا|حصري[اًاً]*|الرسمي[ةه]|اخر|آخر|نهائي[ةه]?)(?=\s|$)"),
    re.compile(r"(?:ال)?جزء\s+(?:\d+|(?:ال)?[اأإآ]?ول|الثاني|الثالث|الرابع|الخامس)"),
    # Trailing standalone connectors/prepositions left after stripping broadcast clauses
    re.compile(r"(?:^|\s)(?:على|في|من|و)(?=\s*$)"),
)


def _clean_arabic_title(text: str) -> str:
    # Remove Arabic tatweel/kashida without splitting words (e.g. "الاســــيرة" -> "الاسيرة")
    text = re.sub(r"\u0640+", "", text)
    # Remove diacritics / tanwin except keeping words clean
    text = re.sub(r"[\u064B-\u065F\u0670]", "", text)
    text = text.replace("_", " ")

    for pattern in _ARABIC_NOISE_PATTERNS:
        text = pattern.sub(" ", text)

    # Normalize colons and collapse extra whitespace
    text = re.sub(r"\s*:\s*", " : ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" .,-:;|،\"'")


def _extract_arabic_series_title(message_text: str) -> str | None:
    """Extract and clean an Arabic series title following the word 'مسلسل'."""
    for raw_line in message_text.splitlines():
        line = re.sub(r"https?://\S+", " ", raw_line).strip()
        if not line:
            continue

        match = _ARABIC_SERIES_MARKER.search(line)
        if not match:
            continue

        cleaned = _clean_arabic_title(match.group(1))
        if _is_valid_arabic_title(cleaned):
            return cleaned

    return None


def _is_numeric_only(text: str) -> bool:
    """Return True when *text* has digits (and spaces/punctuation) but no letters."""
    return bool(re.search(r"\d", text)) and not bool(re.search(r"[A-Za-z\u0600-\u06FF]", text))


def _is_valid_arabic_title(title: str) -> bool:
    if len(title) < 2:
        return False

    if len(title.split()) > 10:
        return False

    if _is_numeric_only(title):
        return False

    if not re.search(r"[\u0600-\u06FF]", title):
        return False

    return True


def _clean_title(text: str) -> str:
    text = text.replace("_", " ")

    # Remove Arabic characters
    text = re.sub(r"[\u0600-\u06FF]+", " ", text)

    # Remove emojis and non-standard symbols (keep words, spaces, and basic punctuation)
    text = re.sub(r"[^\w\s\.,!\?:\-\'\"()\[\]&]", " ", text)

    text = re.sub(r"[\[\]{}]", " ", text)

    for pattern in NOISE_PATTERNS:
        text = pattern.sub(" ", text)

    text = re.sub(r"[-|:]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" .,-:;|")


def _is_valid_title(title: str) -> bool:
    if len(title) < 2:
        return False

    if len(title.split()) > 15:
        return False

    # Reject numeric-only or punctuation+digits titles (e.g. "197", "200", "20 20", '1 " "')
    if _is_numeric_only(title):
        return False

    if not re.search(r"[A-Za-z\u0600-\u06FF]", title):
        return False

    # Skip lines that look like just a URL
    if title.startswith("http"):
        return False

    return True


# ---------------------------------------------------------------------------
# Bulk-message parser: handles messages with many series in one message
# Format: "1028- Title (Year) 👇\nhttps://t.me/...\n\n1029- Title ..."
# ---------------------------------------------------------------------------

# Matches a numbered entry header like "1028- Shining Vale (2022) 👇"
_BULK_ENTRY_HEADER = re.compile(
    r"^\d+\s*[-–—.)\]]\s*(.+)",
    re.MULTILINE,
)


def parse_bulk_series_message(
    message_text: str | None,
    *,
    entities: Sequence[Any] | None = None,
    excluded_channels: Iterable[str] | None = None,
) -> List[ParsedSeries] | None:
    """Parse a message containing multiple series entries.

    Returns a list of ParsedSeries if the message matches the bulk format
    (3+ numbered entries detected), otherwise returns None so the caller
    can fall back to the single-entry parser.
    """
    if not message_text:
        return None

    # Quick check: need at least 3 numbered-entry headers to treat as bulk
    header_matches = list(_BULK_ENTRY_HEADER.finditer(message_text))
    if len(header_matches) < 3:
        return None

    # Precompute UTF-16 code unit boundary offsets only when entities exist
    u16_positions: dict[int, int] = {}
    if entities:
        running_u16 = 0
        prev_idx = 0
        for idx in sorted({m.start() for m in header_matches} | {len(message_text)}):
            running_u16 += len(message_text[prev_idx:idx].encode("utf-16-le")) // 2
            u16_positions[idx] = running_u16
            prev_idx = idx

    results: List[ParsedSeries] = []
    for i, header_match in enumerate(header_matches):
        block_start = header_match.start()
        block_end = header_matches[i + 1].start() if i + 1 < len(header_matches) else len(message_text)
        block = message_text[block_start:block_end].strip()
        if not block:
            continue

        block_entities = None
        if entities:
            u16_start = u16_positions[block_start]
            u16_end = u16_positions[block_end]
            block_entities = [
                entity
                for entity in entities
                if u16_start <= getattr(entity, "offset", -1) < u16_end
            ]

        telegram_link = extract_telegram_link(
            block,
            entities=block_entities,
            excluded_channels=excluded_channels,
        )

        # Title is the first line after stripping the number prefix
        raw_title = header_match.group(1).strip()
        title = _clean_title(raw_title)

        if _is_valid_title(title):
            results.append(ParsedSeries(title=title, telegram_link=telegram_link))

    return results if results else None

