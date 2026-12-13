"""Type definitions for the Social Fetch Python SDK."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, TypedDict, Union

QueryParamScalar = Union[str, int, float, bool]
QueryParamValue = Union[QueryParamScalar, Sequence[QueryParamScalar], None]
QueryParams = Mapping[str, QueryParamValue]
JsonBody = Union[Mapping[str, Any], Sequence[Any]]


class ResponseMeta(TypedDict, total=False):
    """Metadata returned alongside every Social Fetch API response."""

    requestId: str
    creditsCharged: int
    version: str


class ApiResponse(TypedDict, total=False):
    """Standard Social Fetch ``{ data, meta }`` JSON response envelope."""

    data: Any
    meta: ResponseMeta


class ErrorPayload(TypedDict, total=False):
    """Inner ``error`` object returned by Social Fetch API error responses."""

    code: str
    message: str
    requestId: str
    checkoutUrl: str
    upgradeUrl: str
    reason: str
