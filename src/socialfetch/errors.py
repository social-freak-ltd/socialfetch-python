"""Structured exception hierarchy for the Social Fetch Python SDK."""

from __future__ import annotations

from typing import Any


class SocialFetchError(Exception):
    """Base exception raised for all Social Fetch API and client errors."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        request_id: str | None = None,
        code: str | None = None,
        body: Any = None,
        checkout_url: str | None = None,
        upgrade_url: str | None = None,
        reason: str | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.request_id = request_id
        self.code = code
        self.body = body
        self.checkout_url = checkout_url
        self.upgrade_url = upgrade_url
        self.reason = reason
        self.retry_after = retry_after

    def __str__(self) -> str:
        parts: list[str] = []
        if self.status_code is not None:
            parts.append(f"HTTP {self.status_code}")
        if self.code:
            parts.append(self.code)
        prefix = f"[{' '.join(parts)}] " if parts else ""
        suffix = f" (request_id={self.request_id})" if self.request_id else ""
        return f"{prefix}{self.message}{suffix}"


class AuthenticationError(SocialFetchError):
    """Raised when the API key is missing, invalid, or lacks permission (HTTP 401/403)."""


class InsufficientCreditsError(SocialFetchError):
    """Raised when the account does not have enough credits for the request (HTTP 402)."""


class RateLimitError(SocialFetchError):
    """Raised when the request is rate-limited after exhausting retries (HTTP 429)."""


class NotFoundError(SocialFetchError):
    """Raised when the requested endpoint or resource cannot be found (HTTP 404)."""


def build_api_error(
    *,
    status_code: int,
    body: Any = None,
    header_request_id: str | None = None,
    retry_after: float | None = None,
) -> SocialFetchError:
    """Construct the most specific ``SocialFetchError`` subclass for an HTTP error."""
    code: str | None = None
    message: str | None = None
    request_id: str | None = header_request_id
    checkout_url: str | None = None
    upgrade_url: str | None = None
    reason: str | None = None

    if isinstance(body, dict):
        raw_error = body.get("error")
        if isinstance(raw_error, dict):
            if isinstance(raw_error.get("code"), str):
                code = raw_error["code"]
            if isinstance(raw_error.get("message"), str):
                message = raw_error["message"]
            if isinstance(raw_error.get("requestId"), str) and raw_error["requestId"]:
                request_id = raw_error["requestId"]
            if isinstance(raw_error.get("checkoutUrl"), str):
                checkout_url = raw_error["checkoutUrl"]
            if isinstance(raw_error.get("upgradeUrl"), str):
                upgrade_url = raw_error["upgradeUrl"]
            if isinstance(raw_error.get("reason"), str) and raw_error["reason"]:
                reason = raw_error["reason"]
        elif isinstance(body.get("message"), str):
            message = body["message"]

    if not message:
        message = f"Request failed with HTTP {status_code}."

    kwargs: dict[str, Any] = {
        "status_code": status_code,
        "request_id": request_id,
        "code": code,
        "body": body,
        "checkout_url": checkout_url,
        "upgrade_url": upgrade_url,
        "reason": reason,
        "retry_after": retry_after,
    }

    if status_code in (401, 403) or code in ("unauthorized", "forbidden"):
        return AuthenticationError(message, **kwargs)
    if status_code == 402 or code in ("insufficient_credits", "payment_required"):
        return InsufficientCreditsError(message, **kwargs)
    if status_code == 404 or code == "not_found":
        return NotFoundError(message, **kwargs)
    if status_code == 429 or code == "rate_limited":
        return RateLimitError(message, **kwargs)
    return SocialFetchError(message, **kwargs)
