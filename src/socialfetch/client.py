"""Sync and async HTTP clients and resource helpers for the Social Fetch API."""

from __future__ import annotations

import asyncio
import email.utils
import os
import time
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx

from .errors import AuthenticationError, SocialFetchError, build_api_error
from .types import ApiResponse, JsonBody, QueryParams

SDK_VERSION = "0.1.0"
DEFAULT_BASE_URL = "https://api.socialfetch.dev"
DEFAULT_TIMEOUT = 60.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_BACKOFF_BASE = 0.5
DEFAULT_RETRY_BACKOFF_MAX = 30.0
API_KEY_ENV_VAR = "SOCIALFETCH_API_KEY"
USER_AGENT = f"socialfetch-python/{SDK_VERSION}"
RETRYABLE_STATUS_CODES = frozenset({429, 502, 503, 504})


def _resolve_api_key(api_key: str | None) -> str:
    resolved = (api_key if api_key is not None else os.environ.get(API_KEY_ENV_VAR, "")).strip()
    if not resolved:
        raise AuthenticationError(
            f"Missing Social Fetch API key. Pass api_key=... or set the {API_KEY_ENV_VAR} environment variable.",
            code="unauthorized",
        )
    return resolved


def _normalize_base_url(base_url: str | None) -> str:
    raw = (base_url or DEFAULT_BASE_URL).strip().rstrip("/")
    return raw or DEFAULT_BASE_URL


def _normalize_path(path: str) -> str:
    return path if path.startswith("/") else f"/{path}"


def _encode_segment(value: str) -> str:
    return quote(value, safe="")


def _strip_leading_at(handle: str) -> str:
    return handle[1:] if handle.startswith("@") else handle


def _clean_params(params: QueryParams | None) -> list[tuple[str, str]]:
    """Convert mapping of query params into httpx-ready (key, str) pairs.

    Drops ``None`` values, serializes booleans as ``"true"``/``"false"``, and
    preserves repeated query keys for list/tuple values.
    """
    if not params:
        return []
    pairs: list[tuple[str, str]] = []
    for key, value in params.items():
        if value is None:
            continue
        if isinstance(value, bool):
            pairs.append((key, "true" if value else "false"))
        elif isinstance(value, (str, int, float)):
            pairs.append((key, str(value)))
        elif isinstance(value, Sequence):
            for item in value:
                if item is None:
                    continue
                if isinstance(item, bool):
                    pairs.append((key, "true" if item else "false"))
                else:
                    pairs.append((key, str(item)))
        else:
            pairs.append((key, str(value)))
    return pairs


def _merge_params(
    base: Mapping[str, Any],
    extra: Mapping[str, Any],
) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for source in (base, extra):
        for key, value in source.items():
            if value is not None:
                merged[key] = value
    return merged


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    trimmed = header_value.strip()
    if not trimmed:
        return None
    try:
        seconds = float(trimmed)
    except ValueError:
        seconds = -1.0
    if seconds >= 0:
        return seconds
    try:
        target = email.utils.parsedate_to_datetime(trimmed)
    except (TypeError, ValueError):
        return None
    if target.tzinfo is None:
        target = target.replace(tzinfo=timezone.utc)
    delta = (target - datetime.now(timezone.utc)).total_seconds()
    return max(0.0, delta)


def _compute_retry_delay(
    attempt: int,
    retry_after: float | None,
    backoff_base: float,
    backoff_max: float,
) -> float:
    if retry_after is not None:
        return min(backoff_max, max(0.0, retry_after))
    if backoff_base <= 0:
        return 0.0
    return min(backoff_max, backoff_base * (2**attempt))


def _decode_response(response: httpx.Response) -> ApiResponse:
    retry_after = _parse_retry_after(response.headers.get("retry-after"))
    header_request_id = response.headers.get("x-request-id") or None

    body: Any = None
    if response.content:
        try:
            body = response.json()
        except ValueError as exc:
            if not response.is_success:
                raise build_api_error(
                    status_code=response.status_code,
                    body=None,
                    header_request_id=header_request_id,
                    retry_after=retry_after,
                ) from exc
            raise SocialFetchError(
                "API response body was not valid JSON.",
                status_code=response.status_code,
                request_id=header_request_id,
                code="invalid_response",
            ) from exc

    if not response.is_success:
        raise build_api_error(
            status_code=response.status_code,
            body=body,
            header_request_id=header_request_id,
            retry_after=retry_after,
        )

    return body if body is not None else {}


# ---------------------------------------------------------------------------
# Pure endpoint request builders (verified against Social Fetch OpenAPI spec)
# ---------------------------------------------------------------------------


def _build_tiktok_profile(handle: str, extra: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    clean = _strip_leading_at(handle)
    return f"/v1/tiktok/profiles/{_encode_segment(clean)}", _merge_params({}, extra)


def _build_tiktok_videos(
    handle: str,
    *,
    sort_by: str | None,
    cursor: str | None,
    region: str | None,
    trim: bool | None,
    include_pinned: bool | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    clean = _strip_leading_at(handle)
    params = _merge_params(
        {
            "sortBy": sort_by,
            "cursor": cursor,
            "region": region,
            "trim": trim,
            "includePinned": include_pinned,
        },
        extra,
    )
    return f"/v1/tiktok/profiles/{_encode_segment(clean)}/videos", params


def _build_tiktok_video(
    url: str,
    *,
    region: str | None,
    trim: bool | None,
    get_transcript: bool | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params(
        {
            "url": url,
            "region": region,
            "trim": trim,
            "getTranscript": get_transcript,
        },
        extra,
    )
    return "/v1/tiktok/videos", params


def _build_tiktok_transcript(
    url: str,
    *,
    language: str | None,
    use_ai_fallback: bool | None,
    allow_long_transcription: bool | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params(
        {
            "url": url,
            "language": language,
            "useAiFallback": use_ai_fallback,
            "allowLongTranscription": allow_long_transcription,
        },
        extra,
    )
    return "/v1/tiktok/videos/transcript", params


def _build_tiktok_comments(
    url: str,
    *,
    cursor: str | None,
    trim: bool | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params({"url": url, "cursor": cursor, "trim": trim}, extra)
    return "/v1/tiktok/videos/comments", params


def _build_tiktok_search(
    query: str,
    *,
    date_posted: str | None,
    sort_by: str | None,
    region: str | None,
    cursor: str | None,
    trim: bool | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params(
        {
            "query": query,
            "datePosted": date_posted,
            "sortBy": sort_by,
            "region": region,
            "cursor": cursor,
            "trim": trim,
        },
        extra,
    )
    return "/v1/tiktok/search", params


def _build_instagram_profile(
    profile: str,
    *,
    include: str | Sequence[str] | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    include_val: str | None = None
    if isinstance(include, str):
        include_val = include
    elif include is not None:
        include_val = ",".join(include)
    params = _merge_params({"include": include_val}, extra)
    return f"/v2/instagram/profiles/{_encode_segment(profile)}", params


def _build_instagram_media_tab(
    profile: str,
    *,
    tab: str,
    cursor: str | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params({"tab": tab, "cursor": cursor}, extra)
    return f"/v2/instagram/profiles/{_encode_segment(profile)}/media", params


def _build_instagram_comments(
    media: str,
    *,
    sort: str | None,
    cursor: str | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params({"sort": sort, "cursor": cursor}, extra)
    return f"/v2/instagram/media/{_encode_segment(media)}/comments", params


def _build_instagram_transcript(
    media: str,
    *,
    allow_long_transcription: bool | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params({"allowLongTranscription": allow_long_transcription}, extra)
    return f"/v2/instagram/media/{_encode_segment(media)}/transcript", params


def _build_youtube_channel(
    handle: str | None,
    *,
    channel_id: str | None,
    url: str | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    if not any((handle, channel_id, url)):
        raise ValueError("Provide at least one of handle, channel_id, or url.")
    clean_handle = _strip_leading_at(handle) if handle else None
    params = _merge_params(
        {"handle": clean_handle, "channelId": channel_id, "url": url},
        extra,
    )
    return "/v1/youtube/channel", params


def _build_youtube_video(
    url: str,
    *,
    language: str | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params({"url": url, "language": language}, extra)
    return "/v1/youtube/videos", params


def _build_youtube_transcript(
    url: str,
    *,
    language: str | None,
    original_audio: bool | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params(
        {"url": url, "language": language, "originalAudio": original_audio},
        extra,
    )
    return "/v1/youtube/videos/transcript", params


def _build_youtube_comments(
    url: str,
    *,
    cursor: str | None,
    order: str | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params({"url": url, "cursor": cursor, "order": order}, extra)
    return "/v1/youtube/videos/comments", params


def _build_youtube_search(
    query: str,
    *,
    upload_date: str | None,
    sort_by: str | None,
    type: str | None,
    duration: str | None,
    region: str | None,
    cursor: str | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params(
        {
            "query": query,
            "uploadDate": upload_date,
            "sortBy": sort_by,
            "type": type,
            "duration": duration,
            "region": region,
            "cursor": cursor,
        },
        extra,
    )
    return "/v1/youtube/search", params


def _build_twitter_profile(
    handle: str,
    *,
    by: str | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    clean = handle if by == "id" else _strip_leading_at(handle)
    params = _merge_params({"by": by}, extra)
    return f"/v1/twitter/profiles/{_encode_segment(clean)}", params


def _build_twitter_tweet(
    url: str,
    *,
    trim: bool | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params({"url": url, "trim": trim}, extra)
    return "/v1/twitter/tweets", params


def _build_twitter_search(
    query: str,
    *,
    section: str | None,
    limit: int | None,
    cursor: str | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params(
        {"query": query, "section": section, "limit": limit, "cursor": cursor},
        extra,
    )
    return "/v1/twitter/search", params


def _build_reddit_subreddit(
    subreddit: str | None,
    *,
    url: str | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    if not subreddit and not url:
        raise ValueError("Provide either subreddit or url.")
    clean_sub = subreddit[2:] if subreddit and subreddit.startswith("r/") else subreddit
    params = _merge_params({"subreddit": clean_sub, "url": url}, extra)
    return "/v1/reddit/subreddits", params


def _build_reddit_post(url: str, extra: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    return "/v1/reddit/posts", _merge_params({"url": url}, extra)


def _build_reddit_comments(
    url: str,
    *,
    cursor: str | None,
    trim: bool | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params({"url": url, "cursor": cursor, "trim": trim}, extra)
    return "/v1/reddit/posts/comments", params


def _build_reddit_search(
    query: str,
    *,
    type: str | None,
    sort_by: str | None,
    timeframe: str | None,
    cursor: str | None,
    trim: bool | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params(
        {
            "query": query,
            "type": type,
            "sortBy": sort_by,
            "timeframe": timeframe,
            "cursor": cursor,
            "trim": trim,
        },
        extra,
    )
    return "/v1/reddit/search", params


def _build_linkedin_profile(
    url: str | None,
    *,
    handle: str | None,
    entity_id: str | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    if url:
        return "/v1/linkedin/profiles", _merge_params({"url": url}, extra)
    if handle or entity_id:
        return "/v2/linkedin/profiles", _merge_params(
            {"handle": handle, "entityId": entity_id},
            extra,
        )
    raise ValueError("Provide url, handle, or entity_id.")


def _build_linkedin_company(
    url: str | None,
    *,
    slug: str | None,
    id: str | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    if url:
        return "/v1/linkedin/companies", _merge_params({"url": url}, extra)
    if slug or id:
        return "/v2/linkedin/organizations", _merge_params({"slug": slug, "id": id}, extra)
    raise ValueError("Provide url, slug, or id.")


def _build_linkedin_posts(
    url: str,
    *,
    start_date: str | None,
    end_date: str | None,
    only_authored_posts: bool | None,
    limit: int | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    params = _merge_params(
        {
            "url": url,
            "startDate": start_date,
            "endDate": end_date,
            "onlyAuthoredPosts": only_authored_posts,
            "limit": limit,
        },
        extra,
    )
    return "/v1/linkedin/profiles/posts", params


def _build_linkedin_jobs(
    keyword: str | None,
    *,
    location: str | None,
    locations: str | None,
    date_posted: str | None,
    sort_by: str | None,
    cursor: str | None,
    count: int | None,
    extra: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    if location is not None:
        if not keyword:
            raise ValueError("keyword is required when searching LinkedIn jobs with location.")
        params = _merge_params(
            {"keyword": keyword, "location": location, "limit": count},
            extra,
        )
        return "/v1/linkedin/jobs/search", params
    params = _merge_params(
        {
            "keyword": keyword,
            "locations": locations,
            "datePosted": date_posted,
            "sortBy": sort_by,
            "cursor": cursor,
            "count": count,
        },
        extra,
    )
    return "/v2/linkedin/jobs/search", params


# ---------------------------------------------------------------------------
# Synchronous resource namespaces
# ---------------------------------------------------------------------------


class _SyncResource:
    def __init__(self, client: SocialFetch) -> None:
        self._client = client


class TikTokResource(_SyncResource):
    """TikTok endpoints (``/v1/tiktok/...``)."""

    def profile(self, handle: str, **params: Any) -> ApiResponse:
        """Fetch a public TikTok profile by handle (``GET /v1/tiktok/profiles/{handle}``)."""
        path, query = _build_tiktok_profile(handle, params)
        return self._client.get(path, query)

    def videos(
        self,
        handle: str,
        *,
        sort_by: str | None = None,
        cursor: str | None = None,
        region: str | None = None,
        trim: bool | None = None,
        include_pinned: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        """List a TikTok profile's public videos (``GET /v1/tiktok/profiles/{handle}/videos``)."""
        path, query = _build_tiktok_videos(
            handle,
            sort_by=sort_by,
            cursor=cursor,
            region=region,
            trim=trim,
            include_pinned=include_pinned,
            extra=params,
        )
        return self._client.get(path, query)

    def video(
        self,
        url: str,
        *,
        region: str | None = None,
        trim: bool | None = None,
        get_transcript: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch a single TikTok video by URL (``GET /v1/tiktok/videos``)."""
        path, query = _build_tiktok_video(
            url,
            region=region,
            trim=trim,
            get_transcript=get_transcript,
            extra=params,
        )
        return self._client.get(path, query)

    def transcript(
        self,
        url: str,
        *,
        language: str | None = None,
        use_ai_fallback: bool | None = None,
        allow_long_transcription: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch the spoken transcript of a TikTok video (``GET /v1/tiktok/videos/transcript``)."""
        path, query = _build_tiktok_transcript(
            url,
            language=language,
            use_ai_fallback=use_ai_fallback,
            allow_long_transcription=allow_long_transcription,
            extra=params,
        )
        return self._client.get(path, query)

    def comments(
        self,
        url: str,
        *,
        cursor: str | None = None,
        trim: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch comments on a TikTok video (``GET /v1/tiktok/videos/comments``)."""
        path, query = _build_tiktok_comments(url, cursor=cursor, trim=trim, extra=params)
        return self._client.get(path, query)

    def search(
        self,
        query: str,
        *,
        date_posted: str | None = None,
        sort_by: str | None = None,
        region: str | None = None,
        cursor: str | None = None,
        trim: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Search public TikTok videos by keyword (``GET /v1/tiktok/search``)."""
        path, req_params = _build_tiktok_search(
            query,
            date_posted=date_posted,
            sort_by=sort_by,
            region=region,
            cursor=cursor,
            trim=trim,
            extra=params,
        )
        return self._client.get(path, req_params)


class InstagramResource(_SyncResource):
    """Instagram endpoints (``/v2/instagram/...``)."""

    def profile(
        self,
        profile: str,
        *,
        include: str | Sequence[str] | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch a public Instagram profile by handle, URL, or user ID (``GET /v2/instagram/profiles/{profile}``)."""
        path, query = _build_instagram_profile(profile, include=include, extra=params)
        return self._client.get(path, query)

    def posts(
        self,
        profile: str,
        *,
        cursor: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        """List a profile's public posts (``GET /v2/instagram/profiles/{profile}/media?tab=posts``)."""
        path, query = _build_instagram_media_tab(profile, tab="posts", cursor=cursor, extra=params)
        return self._client.get(path, query)

    def reels(
        self,
        profile: str,
        *,
        cursor: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        """List a profile's public Reels (``GET /v2/instagram/profiles/{profile}/media?tab=reels``)."""
        path, query = _build_instagram_media_tab(profile, tab="reels", cursor=cursor, extra=params)
        return self._client.get(path, query)

    def comments(
        self,
        media: str,
        *,
        sort: str | None = None,
        cursor: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        """List top-level comments on a post or Reel (``GET /v2/instagram/media/{media}/comments``)."""
        path, query = _build_instagram_comments(media, sort=sort, cursor=cursor, extra=params)
        return self._client.get(path, query)

    def transcript(
        self,
        media: str,
        *,
        allow_long_transcription: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch the spoken transcript of an Instagram post or Reel (``GET /v2/instagram/media/{media}/transcript``)."""
        path, query = _build_instagram_transcript(
            media,
            allow_long_transcription=allow_long_transcription,
            extra=params,
        )
        return self._client.get(path, query)


class YouTubeResource(_SyncResource):
    """YouTube endpoints (``/v1/youtube/...``)."""

    def channel(
        self,
        handle: str | None = None,
        *,
        channel_id: str | None = None,
        url: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch a YouTube channel by handle, channel ID, or URL (``GET /v1/youtube/channel``)."""
        path, query = _build_youtube_channel(handle, channel_id=channel_id, url=url, extra=params)
        return self._client.get(path, query)

    def video(
        self,
        url: str,
        *,
        language: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch YouTube video metadata by URL (``GET /v1/youtube/videos``)."""
        path, query = _build_youtube_video(url, language=language, extra=params)
        return self._client.get(path, query)

    def transcript(
        self,
        url: str,
        *,
        language: str | None = None,
        original_audio: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch a YouTube video transcript with timestamps (``GET /v1/youtube/videos/transcript``)."""
        path, query = _build_youtube_transcript(
            url,
            language=language,
            original_audio=original_audio,
            extra=params,
        )
        return self._client.get(path, query)

    def comments(
        self,
        url: str,
        *,
        cursor: str | None = None,
        order: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch comments on a YouTube video (``GET /v1/youtube/videos/comments``)."""
        path, query = _build_youtube_comments(url, cursor=cursor, order=order, extra=params)
        return self._client.get(path, query)

    def search(
        self,
        query: str,
        *,
        upload_date: str | None = None,
        sort_by: str | None = None,
        type: str | None = None,
        duration: str | None = None,
        region: str | None = None,
        cursor: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Search YouTube videos, channels, and playlists (``GET /v1/youtube/search``)."""
        path, req_params = _build_youtube_search(
            query,
            upload_date=upload_date,
            sort_by=sort_by,
            type=type,
            duration=duration,
            region=region,
            cursor=cursor,
            extra=params,
        )
        return self._client.get(path, req_params)


class TwitterResource(_SyncResource):
    """X / Twitter endpoints (``/v1/twitter/...``)."""

    def profile(
        self,
        handle: str,
        *,
        by: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch a public X / Twitter profile (``GET /v1/twitter/profiles/{handle}``)."""
        path, query = _build_twitter_profile(handle, by=by, extra=params)
        return self._client.get(path, query)

    def tweet(
        self,
        url: str,
        *,
        trim: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch a single X / Twitter post by URL (``GET /v1/twitter/tweets``)."""
        path, query = _build_twitter_tweet(url, trim=trim, extra=params)
        return self._client.get(path, query)

    def search(
        self,
        query: str,
        *,
        section: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Search public posts on X / Twitter (``GET /v1/twitter/search``)."""
        path, req_params = _build_twitter_search(
            query,
            section=section,
            limit=limit,
            cursor=cursor,
            extra=params,
        )
        return self._client.get(path, req_params)


class RedditResource(_SyncResource):
    """Reddit endpoints (``/v1/reddit/...``)."""

    def subreddit(
        self,
        subreddit: str | None = None,
        *,
        url: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch metadata for a public subreddit (``GET /v1/reddit/subreddits``)."""
        path, query = _build_reddit_subreddit(subreddit, url=url, extra=params)
        return self._client.get(path, query)

    def post(self, url: str, **params: Any) -> ApiResponse:
        """Fetch a Reddit thread by URL (``GET /v1/reddit/posts``)."""
        path, query = _build_reddit_post(url, params)
        return self._client.get(path, query)

    def comments(
        self,
        url: str,
        *,
        cursor: str | None = None,
        trim: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch comments on a Reddit post (``GET /v1/reddit/posts/comments``)."""
        path, query = _build_reddit_comments(url, cursor=cursor, trim=trim, extra=params)
        return self._client.get(path, query)

    def search(
        self,
        query: str,
        *,
        type: str | None = None,
        sort_by: str | None = None,
        timeframe: str | None = None,
        cursor: str | None = None,
        trim: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Search Reddit posts, comments, or communities (``GET /v1/reddit/search``)."""
        path, req_params = _build_reddit_search(
            query,
            type=type,
            sort_by=sort_by,
            timeframe=timeframe,
            cursor=cursor,
            trim=trim,
            extra=params,
        )
        return self._client.get(path, req_params)


class LinkedInResource(_SyncResource):
    """LinkedIn endpoints (``/v1/linkedin/...`` and ``/v2/linkedin/...``)."""

    def profile(
        self,
        url: str | None = None,
        *,
        handle: str | None = None,
        entity_id: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch a public LinkedIn profile by URL (v1) or handle/entity_id (v2)."""
        path, query = _build_linkedin_profile(url, handle=handle, entity_id=entity_id, extra=params)
        return self._client.get(path, query)

    def company(
        self,
        url: str | None = None,
        *,
        slug: str | None = None,
        id: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Fetch a public LinkedIn company page by URL (v1) or slug/id (v2)."""
        path, query = _build_linkedin_company(url, slug=slug, id=id, extra=params)
        return self._client.get(path, query)

    def posts(
        self,
        url: str,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        only_authored_posts: bool | None = None,
        limit: int | None = None,
        **params: Any,
    ) -> ApiResponse:
        """List recent posts for a LinkedIn profile URL (``GET /v1/linkedin/profiles/posts``)."""
        path, query = _build_linkedin_posts(
            url,
            start_date=start_date,
            end_date=end_date,
            only_authored_posts=only_authored_posts,
            limit=limit,
            extra=params,
        )
        return self._client.get(path, query)

    def jobs(
        self,
        keyword: str | None = None,
        *,
        location: str | None = None,
        locations: str | None = None,
        date_posted: str | None = None,
        sort_by: str | None = None,
        cursor: str | None = None,
        count: int | None = None,
        **params: Any,
    ) -> ApiResponse:
        """Search LinkedIn job listings (``/v2/linkedin/jobs/search``, or ``/v1/linkedin/jobs/search`` with ``location``)."""
        path, query = _build_linkedin_jobs(
            keyword,
            location=location,
            locations=locations,
            date_posted=date_posted,
            sort_by=sort_by,
            cursor=cursor,
            count=count,
            extra=params,
        )
        return self._client.get(path, query)


class AccountResource(_SyncResource):
    """Account and billing endpoints (``/v1/whoami``, ``/v1/balance``)."""

    def whoami(self) -> ApiResponse:
        """Return metadata for the authenticated API key (``GET /v1/whoami``)."""
        return self._client.get("/v1/whoami")

    def balance(self) -> ApiResponse:
        """Return the current credit balance and plan info (``GET /v1/balance``)."""
        return self._client.get("/v1/balance")


# ---------------------------------------------------------------------------
# Asynchronous resource namespaces
# ---------------------------------------------------------------------------


class _AsyncResource:
    def __init__(self, client: AsyncSocialFetch) -> None:
        self._client = client


class AsyncTikTokResource(_AsyncResource):
    """Async TikTok endpoints (``/v1/tiktok/...``)."""

    async def profile(self, handle: str, **params: Any) -> ApiResponse:
        path, query = _build_tiktok_profile(handle, params)
        return await self._client.get(path, query)

    async def videos(
        self,
        handle: str,
        *,
        sort_by: str | None = None,
        cursor: str | None = None,
        region: str | None = None,
        trim: bool | None = None,
        include_pinned: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_tiktok_videos(
            handle,
            sort_by=sort_by,
            cursor=cursor,
            region=region,
            trim=trim,
            include_pinned=include_pinned,
            extra=params,
        )
        return await self._client.get(path, query)

    async def video(
        self,
        url: str,
        *,
        region: str | None = None,
        trim: bool | None = None,
        get_transcript: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_tiktok_video(
            url,
            region=region,
            trim=trim,
            get_transcript=get_transcript,
            extra=params,
        )
        return await self._client.get(path, query)

    async def transcript(
        self,
        url: str,
        *,
        language: str | None = None,
        use_ai_fallback: bool | None = None,
        allow_long_transcription: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_tiktok_transcript(
            url,
            language=language,
            use_ai_fallback=use_ai_fallback,
            allow_long_transcription=allow_long_transcription,
            extra=params,
        )
        return await self._client.get(path, query)

    async def comments(
        self,
        url: str,
        *,
        cursor: str | None = None,
        trim: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_tiktok_comments(url, cursor=cursor, trim=trim, extra=params)
        return await self._client.get(path, query)

    async def search(
        self,
        query: str,
        *,
        date_posted: str | None = None,
        sort_by: str | None = None,
        region: str | None = None,
        cursor: str | None = None,
        trim: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, req_params = _build_tiktok_search(
            query,
            date_posted=date_posted,
            sort_by=sort_by,
            region=region,
            cursor=cursor,
            trim=trim,
            extra=params,
        )
        return await self._client.get(path, req_params)


class AsyncInstagramResource(_AsyncResource):
    """Async Instagram endpoints (``/v2/instagram/...``)."""

    async def profile(
        self,
        profile: str,
        *,
        include: str | Sequence[str] | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_instagram_profile(profile, include=include, extra=params)
        return await self._client.get(path, query)

    async def posts(
        self,
        profile: str,
        *,
        cursor: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_instagram_media_tab(profile, tab="posts", cursor=cursor, extra=params)
        return await self._client.get(path, query)

    async def reels(
        self,
        profile: str,
        *,
        cursor: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_instagram_media_tab(profile, tab="reels", cursor=cursor, extra=params)
        return await self._client.get(path, query)

    async def comments(
        self,
        media: str,
        *,
        sort: str | None = None,
        cursor: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_instagram_comments(media, sort=sort, cursor=cursor, extra=params)
        return await self._client.get(path, query)

    async def transcript(
        self,
        media: str,
        *,
        allow_long_transcription: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_instagram_transcript(
            media,
            allow_long_transcription=allow_long_transcription,
            extra=params,
        )
        return await self._client.get(path, query)


class AsyncYouTubeResource(_AsyncResource):
    """Async YouTube endpoints (``/v1/youtube/...``)."""

    async def channel(
        self,
        handle: str | None = None,
        *,
        channel_id: str | None = None,
        url: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_youtube_channel(handle, channel_id=channel_id, url=url, extra=params)
        return await self._client.get(path, query)

    async def video(
        self,
        url: str,
        *,
        language: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_youtube_video(url, language=language, extra=params)
        return await self._client.get(path, query)

    async def transcript(
        self,
        url: str,
        *,
        language: str | None = None,
        original_audio: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_youtube_transcript(
            url,
            language=language,
            original_audio=original_audio,
            extra=params,
        )
        return await self._client.get(path, query)

    async def comments(
        self,
        url: str,
        *,
        cursor: str | None = None,
        order: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_youtube_comments(url, cursor=cursor, order=order, extra=params)
        return await self._client.get(path, query)

    async def search(
        self,
        query: str,
        *,
        upload_date: str | None = None,
        sort_by: str | None = None,
        type: str | None = None,
        duration: str | None = None,
        region: str | None = None,
        cursor: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, req_params = _build_youtube_search(
            query,
            upload_date=upload_date,
            sort_by=sort_by,
            type=type,
            duration=duration,
            region=region,
            cursor=cursor,
            extra=params,
        )
        return await self._client.get(path, req_params)


class AsyncTwitterResource(_AsyncResource):
    """Async X / Twitter endpoints (``/v1/twitter/...``)."""

    async def profile(
        self,
        handle: str,
        *,
        by: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_twitter_profile(handle, by=by, extra=params)
        return await self._client.get(path, query)

    async def tweet(
        self,
        url: str,
        *,
        trim: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_twitter_tweet(url, trim=trim, extra=params)
        return await self._client.get(path, query)

    async def search(
        self,
        query: str,
        *,
        section: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, req_params = _build_twitter_search(
            query,
            section=section,
            limit=limit,
            cursor=cursor,
            extra=params,
        )
        return await self._client.get(path, req_params)


class AsyncRedditResource(_AsyncResource):
    """Async Reddit endpoints (``/v1/reddit/...``)."""

    async def subreddit(
        self,
        subreddit: str | None = None,
        *,
        url: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_reddit_subreddit(subreddit, url=url, extra=params)
        return await self._client.get(path, query)

    async def post(self, url: str, **params: Any) -> ApiResponse:
        path, query = _build_reddit_post(url, params)
        return await self._client.get(path, query)

    async def comments(
        self,
        url: str,
        *,
        cursor: str | None = None,
        trim: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_reddit_comments(url, cursor=cursor, trim=trim, extra=params)
        return await self._client.get(path, query)

    async def search(
        self,
        query: str,
        *,
        type: str | None = None,
        sort_by: str | None = None,
        timeframe: str | None = None,
        cursor: str | None = None,
        trim: bool | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, req_params = _build_reddit_search(
            query,
            type=type,
            sort_by=sort_by,
            timeframe=timeframe,
            cursor=cursor,
            trim=trim,
            extra=params,
        )
        return await self._client.get(path, req_params)


class AsyncLinkedInResource(_AsyncResource):
    """Async LinkedIn endpoints (``/v1/linkedin/...`` and ``/v2/linkedin/...``)."""

    async def profile(
        self,
        url: str | None = None,
        *,
        handle: str | None = None,
        entity_id: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_linkedin_profile(url, handle=handle, entity_id=entity_id, extra=params)
        return await self._client.get(path, query)

    async def company(
        self,
        url: str | None = None,
        *,
        slug: str | None = None,
        id: str | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_linkedin_company(url, slug=slug, id=id, extra=params)
        return await self._client.get(path, query)

    async def posts(
        self,
        url: str,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        only_authored_posts: bool | None = None,
        limit: int | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_linkedin_posts(
            url,
            start_date=start_date,
            end_date=end_date,
            only_authored_posts=only_authored_posts,
            limit=limit,
            extra=params,
        )
        return await self._client.get(path, query)

    async def jobs(
        self,
        keyword: str | None = None,
        *,
        location: str | None = None,
        locations: str | None = None,
        date_posted: str | None = None,
        sort_by: str | None = None,
        cursor: str | None = None,
        count: int | None = None,
        **params: Any,
    ) -> ApiResponse:
        path, query = _build_linkedin_jobs(
            keyword,
            location=location,
            locations=locations,
            date_posted=date_posted,
            sort_by=sort_by,
            cursor=cursor,
            count=count,
            extra=params,
        )
        return await self._client.get(path, query)


class AsyncAccountResource(_AsyncResource):
    """Async account and billing endpoints (``/v1/whoami``, ``/v1/balance``)."""

    async def whoami(self) -> ApiResponse:
        return await self._client.get("/v1/whoami")

    async def balance(self) -> ApiResponse:
        return await self._client.get("/v1/balance")


# ---------------------------------------------------------------------------
# Clients
# ---------------------------------------------------------------------------


class SocialFetch:
    """Synchronous client for the Social Fetch unified social media API.

    Args:
        api_key: Your Social Fetch API key (``sfk_...``). Falls back to the
            ``SOCIALFETCH_API_KEY`` environment variable when omitted.
        base_url: API origin. Defaults to ``https://api.socialfetch.dev``.
        timeout: Request timeout in seconds (or an ``httpx.Timeout``).
        max_retries: Maximum automatic retries on HTTP 429, 502, 503, and 504.
        retry_backoff_base: Base delay in seconds for exponential backoff.
        retry_backoff_max: Maximum delay in seconds for any single retry wait.
        headers: Optional default headers merged into every request.
        transport: Optional custom ``httpx.BaseTransport`` (e.g. ``httpx.MockTransport``).
        http_client: Optional pre-configured ``httpx.Client`` (caller manages lifecycle).
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float | httpx.Timeout = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_base: float = DEFAULT_RETRY_BACKOFF_BASE,
        retry_backoff_max: float = DEFAULT_RETRY_BACKOFF_MAX,
        headers: Mapping[str, str] | None = None,
        transport: httpx.BaseTransport | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.api_key = _resolve_api_key(api_key)
        self.base_url = _normalize_base_url(base_url)
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff_base = max(0.0, float(retry_backoff_base))
        self.retry_backoff_max = max(0.0, float(retry_backoff_max))
        self._default_headers: dict[str, str] = {
            "Accept": "application/json",
            "x-api-key": self.api_key,
            "User-Agent": USER_AGENT,
        }
        if headers:
            self._default_headers.update(headers)

        self._owns_client = http_client is None
        self._client = (
            http_client
            if http_client is not None
            else httpx.Client(
                base_url=self.base_url,
                timeout=timeout,
                transport=transport,
            )
        )

        self.tiktok = TikTokResource(self)
        self.instagram = InstagramResource(self)
        self.youtube = YouTubeResource(self)
        self.twitter = TwitterResource(self)
        self.reddit = RedditResource(self)
        self.linkedin = LinkedInResource(self)
        self.account = AccountResource(self)

    def __enter__(self) -> SocialFetch:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying ``httpx.Client`` if owned by this instance."""
        if self._owns_client:
            self._client.close()

    def request(
        self,
        method: str,
        path: str,
        *,
        params: QueryParams | None = None,
        json: JsonBody | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> ApiResponse:
        """Send an authenticated request to any of Social Fetch's 1,114 operations."""
        url = f"{self.base_url}{_normalize_path(path)}"
        req_headers = dict(self._default_headers)
        if headers:
            req_headers.update(headers)
        query_pairs = _clean_params(params)

        response: httpx.Response | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = self._client.request(
                    method=method.upper(),
                    url=url,
                    params=query_pairs or None,
                    json=json,
                    headers=req_headers,
                )
            except httpx.HTTPError as exc:
                raise SocialFetchError(str(exc), code="network_error") from exc

            if response.status_code not in RETRYABLE_STATUS_CODES or attempt >= self.max_retries:
                break

            retry_after = _parse_retry_after(response.headers.get("retry-after"))
            delay = _compute_retry_delay(
                attempt,
                retry_after,
                self.retry_backoff_base,
                self.retry_backoff_max,
            )
            if delay > 0:
                time.sleep(delay)

        assert response is not None
        return _decode_response(response)

    def get(
        self,
        path: str,
        params: QueryParams | None = None,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> ApiResponse:
        """Perform an authenticated ``GET`` request to any Social Fetch endpoint."""
        return self.request("GET", path, params=params, headers=headers)

    def post(
        self,
        path: str,
        json: JsonBody | None = None,
        *,
        params: QueryParams | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> ApiResponse:
        """Perform an authenticated ``POST`` request to any Social Fetch endpoint."""
        return self.request("POST", path, params=params, json=json, headers=headers)

    def put(
        self,
        path: str,
        json: JsonBody | None = None,
        *,
        params: QueryParams | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> ApiResponse:
        """Perform an authenticated ``PUT`` request to any Social Fetch endpoint."""
        return self.request("PUT", path, params=params, json=json, headers=headers)

    def patch(
        self,
        path: str,
        json: JsonBody | None = None,
        *,
        params: QueryParams | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> ApiResponse:
        """Perform an authenticated ``PATCH`` request to any Social Fetch endpoint."""
        return self.request("PATCH", path, params=params, json=json, headers=headers)

    def delete(
        self,
        path: str,
        *,
        params: QueryParams | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> ApiResponse:
        """Perform an authenticated ``DELETE`` request to any Social Fetch endpoint."""
        return self.request("DELETE", path, params=params, headers=headers)


class AsyncSocialFetch:
    """Asynchronous client for the Social Fetch unified social media API.

    Args:
        api_key: Your Social Fetch API key (``sfk_...``). Falls back to the
            ``SOCIALFETCH_API_KEY`` environment variable when omitted.
        base_url: API origin. Defaults to ``https://api.socialfetch.dev``.
        timeout: Request timeout in seconds (or an ``httpx.Timeout``).
        max_retries: Maximum automatic retries on HTTP 429, 502, 503, and 504.
        retry_backoff_base: Base delay in seconds for exponential backoff.
        retry_backoff_max: Maximum delay in seconds for any single retry wait.
        headers: Optional default headers merged into every request.
        transport: Optional custom ``httpx.AsyncBaseTransport`` (e.g. ``httpx.MockTransport``).
        http_client: Optional pre-configured ``httpx.AsyncClient`` (caller manages lifecycle).
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float | httpx.Timeout = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_base: float = DEFAULT_RETRY_BACKOFF_BASE,
        retry_backoff_max: float = DEFAULT_RETRY_BACKOFF_MAX,
        headers: Mapping[str, str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_key = _resolve_api_key(api_key)
        self.base_url = _normalize_base_url(base_url)
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff_base = max(0.0, float(retry_backoff_base))
        self.retry_backoff_max = max(0.0, float(retry_backoff_max))
        self._default_headers: dict[str, str] = {
            "Accept": "application/json",
            "x-api-key": self.api_key,
            "User-Agent": USER_AGENT,
        }
        if headers:
            self._default_headers.update(headers)

        self._owns_client = http_client is None
        self._client = (
            http_client
            if http_client is not None
            else httpx.AsyncClient(
                base_url=self.base_url,
                timeout=timeout,
                transport=transport,
            )
        )

        self.tiktok = AsyncTikTokResource(self)
        self.instagram = AsyncInstagramResource(self)
        self.youtube = AsyncYouTubeResource(self)
        self.twitter = AsyncTwitterResource(self)
        self.reddit = AsyncRedditResource(self)
        self.linkedin = AsyncLinkedInResource(self)
        self.account = AsyncAccountResource(self)

    async def __aenter__(self) -> AsyncSocialFetch:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close the underlying ``httpx.AsyncClient`` if owned by this instance."""
        if self._owns_client:
            await self._client.aclose()

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: QueryParams | None = None,
        json: JsonBody | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> ApiResponse:
        """Send an authenticated async request to any of Social Fetch's 1,114 operations."""
        url = f"{self.base_url}{_normalize_path(path)}"
        req_headers = dict(self._default_headers)
        if headers:
            req_headers.update(headers)
        query_pairs = _clean_params(params)

        response: httpx.Response | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = await self._client.request(
                    method=method.upper(),
                    url=url,
                    params=query_pairs or None,
                    json=json,
                    headers=req_headers,
                )
            except httpx.HTTPError as exc:
                raise SocialFetchError(str(exc), code="network_error") from exc

            if response.status_code not in RETRYABLE_STATUS_CODES or attempt >= self.max_retries:
                break

            retry_after = _parse_retry_after(response.headers.get("retry-after"))
            delay = _compute_retry_delay(
                attempt,
                retry_after,
                self.retry_backoff_base,
                self.retry_backoff_max,
            )
            if delay > 0:
                await asyncio.sleep(delay)

        assert response is not None
        return _decode_response(response)

    async def get(
        self,
        path: str,
        params: QueryParams | None = None,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> ApiResponse:
        """Perform an authenticated async ``GET`` request to any Social Fetch endpoint."""
        return await self.request("GET", path, params=params, headers=headers)

    async def post(
        self,
        path: str,
        json: JsonBody | None = None,
        *,
        params: QueryParams | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> ApiResponse:
        """Perform an authenticated async ``POST`` request to any Social Fetch endpoint."""
        return await self.request("POST", path, params=params, json=json, headers=headers)

    async def put(
        self,
        path: str,
        json: JsonBody | None = None,
        *,
        params: QueryParams | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> ApiResponse:
        """Perform an authenticated async ``PUT`` request to any Social Fetch endpoint."""
        return await self.request("PUT", path, params=params, json=json, headers=headers)

    async def patch(
        self,
        path: str,
        json: JsonBody | None = None,
        *,
        params: QueryParams | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> ApiResponse:
        """Perform an authenticated async ``PATCH`` request to any Social Fetch endpoint."""
        return await self.request("PATCH", path, params=params, json=json, headers=headers)

    async def delete(
        self,
        path: str,
        *,
        params: QueryParams | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> ApiResponse:
        """Perform an authenticated async ``DELETE`` request to any Social Fetch endpoint."""
        return await self.request("DELETE", path, params=params, headers=headers)
