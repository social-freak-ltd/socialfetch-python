"""Official Python SDK for Social Fetch (https://www.socialfetch.dev)."""

from __future__ import annotations

from .client import AsyncSocialFetch, DEFAULT_BASE_URL, SDK_VERSION as __version__, SocialFetch
from .errors import (
    AuthenticationError,
    InsufficientCreditsError,
    NotFoundError,
    RateLimitError,
    SocialFetchError,
)
from .types import ApiResponse, ErrorPayload, JsonBody, QueryParams, ResponseMeta

__all__ = [
    "__version__",
    "DEFAULT_BASE_URL",
    "SocialFetch",
    "AsyncSocialFetch",
    "SocialFetchError",
    "AuthenticationError",
    "InsufficientCreditsError",
    "RateLimitError",
    "NotFoundError",
    "ApiResponse",
    "ResponseMeta",
    "ErrorPayload",
    "QueryParams",
    "JsonBody",
]
