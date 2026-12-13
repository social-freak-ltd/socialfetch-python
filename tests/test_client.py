"""Unit tests for the Social Fetch Python SDK (zero external network calls)."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import httpx

# Allow running directly via `python -m unittest discover -s integrations/python-sdk/tests -v`
_SRC_DIR = str(Path(__file__).resolve().parents[1] / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from socialfetch import (  # noqa: E402
    AsyncSocialFetch,
    AuthenticationError,
    DEFAULT_BASE_URL,
    InsufficientCreditsError,
    NotFoundError,
    RateLimitError,
    SocialFetch,
    SocialFetchError,
    __version__,
)


def _ok_envelope(data: object, credits: int = 1) -> dict[str, object]:
    return {
        "data": data,
        "meta": {
            "requestId": "req_test_123",
            "creditsCharged": credits,
            "version": "1",
        },
    }


class TestSyncClient(unittest.TestCase):
    def test_auth_headers_and_default_base_url(self) -> None:
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(200, json=_ok_envelope({"ok": True}))

        with SocialFetch(
            api_key="sfk_test_key",
            transport=httpx.MockTransport(handler),
            retry_backoff_base=0.0,
        ) as client:
            self.assertEqual(client.base_url, DEFAULT_BASE_URL)
            res = client.account.whoami()

        self.assertEqual(res["data"], {"ok": True})
        self.assertEqual(len(captured), 1)
        req = captured[0]
        self.assertEqual(req.url.host, "api.socialfetch.dev")
        self.assertEqual(req.url.path, "/v1/whoami")
        self.assertEqual(req.headers["x-api-key"], "sfk_test_key")
        self.assertEqual(req.headers["user-agent"], f"socialfetch-python/{__version__}")
        self.assertEqual(req.headers["accept"], "application/json")

    def test_env_var_fallback_and_missing_key(self) -> None:
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(200, json=_ok_envelope({"credits": 100}))

        with mock.patch.dict(os.environ, {"SOCIALFETCH_API_KEY": "sfk_from_env"}, clear=False):
            with SocialFetch(transport=httpx.MockTransport(handler)) as client:
                client.account.balance()
        self.assertEqual(captured[0].headers["x-api-key"], "sfk_from_env")
        self.assertEqual(captured[0].url.path, "/v1/balance")

        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(AuthenticationError) as ctx:
                SocialFetch()
            self.assertEqual(ctx.exception.code, "unauthorized")

    def test_generic_get_and_post_helpers(self) -> None:
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(200, json=_ok_envelope({"method": request.method}))

        with SocialFetch(
            api_key="sfk_test",
            base_url="https://api.example.test///",
            transport=httpx.MockTransport(handler),
        ) as client:
            client.get(
                "v1/facebook/ad-library/companies/ads",
                params={
                    "companyName": "Nike",
                    "trim": True,
                    "ignored": None,
                    "tag": ["a", "b"],
                },
            )
            client.post("/v1/ask", json={"query": "Latest videos from @mkbhd"})

        get_req, post_req = captured
        self.assertEqual(get_req.method, "GET")
        self.assertEqual(str(get_req.url).split("?")[0], "https://api.example.test/v1/facebook/ad-library/companies/ads")
        self.assertEqual(get_req.url.params.get("companyName"), "Nike")
        self.assertEqual(get_req.url.params.get("trim"), "true")
        self.assertNotIn("ignored", get_req.url.params)
        self.assertEqual(get_req.url.params.get_list("tag"), ["a", "b"])

        self.assertEqual(post_req.method, "POST")
        self.assertEqual(post_req.url.path, "/v1/ask")
        self.assertEqual(json.loads(post_req.content), {"query": "Latest videos from @mkbhd"})

    def test_tiktok_resource_paths_and_params(self) -> None:
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(200, json=_ok_envelope({}))

        with SocialFetch(api_key="sfk_test", transport=httpx.MockTransport(handler)) as client:
            client.tiktok.profile("@mrbeast")
            client.tiktok.videos("@mrbeast", sort_by="popular", cursor="c1", trim=True)
            client.tiktok.transcript("https://www.tiktok.com/@a/video/123", language="en", use_ai_fallback=True)
            client.tiktok.comments("https://www.tiktok.com/@a/video/123", cursor="c2")
            client.tiktok.search("python tips", sort_by="relevance", region="US")

        self.assertEqual(captured[0].url.path, "/v1/tiktok/profiles/mrbeast")
        self.assertEqual(captured[1].url.path, "/v1/tiktok/profiles/mrbeast/videos")
        self.assertEqual(dict(captured[1].url.params), {"sortBy": "popular", "cursor": "c1", "trim": "true"})
        self.assertEqual(captured[2].url.path, "/v1/tiktok/videos/transcript")
        self.assertEqual(
            dict(captured[2].url.params),
            {"url": "https://www.tiktok.com/@a/video/123", "language": "en", "useAiFallback": "true"},
        )
        self.assertEqual(captured[3].url.path, "/v1/tiktok/videos/comments")
        self.assertEqual(
            dict(captured[3].url.params),
            {"url": "https://www.tiktok.com/@a/video/123", "cursor": "c2"},
        )
        self.assertEqual(captured[4].url.path, "/v1/tiktok/search")
        self.assertEqual(
            dict(captured[4].url.params),
            {"query": "python tips", "sortBy": "relevance", "region": "US"},
        )

    def test_instagram_resource_paths_and_params(self) -> None:
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(200, json=_ok_envelope({}))

        with SocialFetch(api_key="sfk_test", transport=httpx.MockTransport(handler)) as client:
            client.instagram.profile("instagram", include=["recentMedia", "about"])
            client.instagram.posts("instagram", cursor="p1")
            client.instagram.reels("instagram", cursor="r1")
            client.instagram.comments("CxYz123", sort="newest", cursor="c1")
            client.instagram.transcript("CxYz123", allow_long_transcription=False)

        self.assertEqual(captured[0].url.path, "/v2/instagram/profiles/instagram")
        self.assertEqual(dict(captured[0].url.params), {"include": "recentMedia,about"})
        self.assertEqual(captured[1].url.path, "/v2/instagram/profiles/instagram/media")
        self.assertEqual(dict(captured[1].url.params), {"tab": "posts", "cursor": "p1"})
        self.assertEqual(captured[2].url.path, "/v2/instagram/profiles/instagram/media")
        self.assertEqual(dict(captured[2].url.params), {"tab": "reels", "cursor": "r1"})
        self.assertEqual(captured[3].url.path, "/v2/instagram/media/CxYz123/comments")
        self.assertEqual(dict(captured[3].url.params), {"sort": "newest", "cursor": "c1"})
        self.assertEqual(captured[4].url.path, "/v2/instagram/media/CxYz123/transcript")
        self.assertEqual(dict(captured[4].url.params), {"allowLongTranscription": "false"})

    def test_youtube_twitter_reddit_linkedin_paths(self) -> None:
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(200, json=_ok_envelope({}))

        with SocialFetch(api_key="sfk_test", transport=httpx.MockTransport(handler)) as client:
            # YouTube
            client.youtube.channel("@mkbhd")
            client.youtube.video("https://www.youtube.com/watch?v=abc")
            client.youtube.transcript("https://www.youtube.com/watch?v=abc", language="en", original_audio=True)
            client.youtube.comments("https://www.youtube.com/watch?v=abc", order="top")
            client.youtube.search("social media api", sort_by="views")
            with self.assertRaises(ValueError):
                client.youtube.channel()

            # Twitter / X
            client.twitter.profile("@jack")
            client.twitter.profile("12", by="id")
            client.twitter.tweet("https://x.com/jack/status/20", trim=True)
            client.twitter.search("python", section="latest", limit=10)

            # Reddit
            client.reddit.subreddit("r/Python")
            client.reddit.post("https://www.reddit.com/r/Python/comments/abc/title/")
            client.reddit.comments("https://www.reddit.com/r/Python/comments/abc/title/", cursor="rc1")
            client.reddit.search("httpx", timeframe="week")
            with self.assertRaises(ValueError):
                client.reddit.subreddit()

            # LinkedIn
            client.linkedin.profile("https://www.linkedin.com/in/satyanadella")
            client.linkedin.profile(handle="satyanadella")
            client.linkedin.company("https://www.linkedin.com/company/openai")
            client.linkedin.company(slug="openai")
            client.linkedin.posts("https://www.linkedin.com/in/satyanadella", limit=5)
            client.linkedin.jobs("python engineer", count=20)
            client.linkedin.jobs("python engineer", location="London")

        expected = [
            ("/v1/youtube/channel", {"handle": "mkbhd"}),
            ("/v1/youtube/videos", {"url": "https://www.youtube.com/watch?v=abc"}),
            (
                "/v1/youtube/videos/transcript",
                {"url": "https://www.youtube.com/watch?v=abc", "language": "en", "originalAudio": "true"},
            ),
            ("/v1/youtube/videos/comments", {"url": "https://www.youtube.com/watch?v=abc", "order": "top"}),
            ("/v1/youtube/search", {"query": "social media api", "sortBy": "views"}),
            ("/v1/twitter/profiles/jack", {}),
            ("/v1/twitter/profiles/12", {"by": "id"}),
            ("/v1/twitter/tweets", {"url": "https://x.com/jack/status/20", "trim": "true"}),
            ("/v1/twitter/search", {"query": "python", "section": "latest", "limit": "10"}),
            ("/v1/reddit/subreddits", {"subreddit": "Python"}),
            ("/v1/reddit/posts", {"url": "https://www.reddit.com/r/Python/comments/abc/title/"}),
            (
                "/v1/reddit/posts/comments",
                {"url": "https://www.reddit.com/r/Python/comments/abc/title/", "cursor": "rc1"},
            ),
            ("/v1/reddit/search", {"query": "httpx", "timeframe": "week"}),
            ("/v1/linkedin/profiles", {"url": "https://www.linkedin.com/in/satyanadella"}),
            ("/v2/linkedin/profiles", {"handle": "satyanadella"}),
            ("/v1/linkedin/companies", {"url": "https://www.linkedin.com/company/openai"}),
            ("/v2/linkedin/organizations", {"slug": "openai"}),
            ("/v1/linkedin/profiles/posts", {"url": "https://www.linkedin.com/in/satyanadella", "limit": "5"}),
            ("/v2/linkedin/jobs/search", {"keyword": "python engineer", "count": "20"}),
            ("/v1/linkedin/jobs/search", {"keyword": "python engineer", "location": "London"}),
        ]

        self.assertEqual(len(captured), len(expected))
        for req, (exp_path, exp_params) in zip(captured, expected):
            self.assertEqual(req.url.path, exp_path)
            self.assertEqual(dict(req.url.params), exp_params)

    def test_retries_on_429_and_503_then_succeeds(self) -> None:
        attempts = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                return httpx.Response(
                    429,
                    headers={"Retry-After": "0"},
                    json={"error": {"code": "rate_limited", "message": "Slow down", "requestId": "req_1"}},
                )
            if attempts == 2:
                return httpx.Response(
                    503,
                    json={"error": {"code": "temporarily_unavailable", "message": "Try again", "requestId": "req_2"}},
                )
            return httpx.Response(200, json=_ok_envelope({"recovered": True}))

        with SocialFetch(
            api_key="sfk_test",
            max_retries=3,
            retry_backoff_base=0.0,
            transport=httpx.MockTransport(handler),
        ) as client:
            res = client.tiktok.profile("tiktok")

        self.assertEqual(attempts, 3)
        self.assertEqual(res["data"], {"recovered": True})

    def test_retries_exhausted_raises_rate_limit_error(self) -> None:
        attempts = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            return httpx.Response(
                429,
                headers={"Retry-After": "0"},
                json={"error": {"code": "rate_limited", "message": "Too many requests", "requestId": "req_rl"}},
            )

        with SocialFetch(
            api_key="sfk_test",
            max_retries=2,
            retry_backoff_base=0.0,
            transport=httpx.MockTransport(handler),
        ) as client:
            with self.assertRaises(RateLimitError) as ctx:
                client.twitter.search("test")

        self.assertEqual(attempts, 3)
        err = ctx.exception
        self.assertEqual(err.status_code, 429)
        self.assertEqual(err.code, "rate_limited")
        self.assertEqual(err.request_id, "req_rl")
        self.assertEqual(err.message, "Too many requests")
        self.assertEqual(err.retry_after, 0.0)

    def test_structured_error_classes_and_no_retry_on_4xx(self) -> None:
        cases = [
            (
                401,
                {"error": {"code": "unauthorized", "message": "Invalid API key.", "requestId": "req_401"}},
                AuthenticationError,
            ),
            (
                402,
                {
                    "error": {
                        "code": "insufficient_credits",
                        "message": "Not enough credits.",
                        "requestId": "req_402",
                        "checkoutUrl": "https://www.socialfetch.dev/pricing",
                    }
                },
                InsufficientCreditsError,
            ),
            (
                404,
                {"error": {"code": "not_found", "message": "Unknown route.", "requestId": "req_404"}},
                NotFoundError,
            ),
            (
                500,
                {"error": {"code": "internal_error", "message": "Server boom.", "requestId": "req_500"}},
                SocialFetchError,
            ),
        ]

        for status, payload, expected_cls in cases:
            attempts = 0

            def handler(request: httpx.Request, s: int = status, p: dict[str, object] = payload) -> httpx.Response:
                nonlocal attempts
                attempts += 1
                return httpx.Response(s, json=p)

            with SocialFetch(
                api_key="sfk_test",
                max_retries=2,
                retry_backoff_base=0.0,
                transport=httpx.MockTransport(handler),
            ) as client:
                with self.assertRaises(expected_cls) as ctx:
                    client.get("/v1/test")

            self.assertEqual(attempts, 1, f"HTTP {status} should not be retried")
            err = ctx.exception
            self.assertEqual(err.status_code, status)
            self.assertEqual(err.code, payload["error"]["code"])
            self.assertEqual(err.request_id, payload["error"]["requestId"])
            self.assertEqual(err.message, payload["error"]["message"])
            if status == 402:
                self.assertEqual(err.checkout_url, "https://www.socialfetch.dev/pricing")


class TestAsyncClient(unittest.IsolatedAsyncioTestCase):
    async def test_async_resources_headers_and_retry(self) -> None:
        calls: list[httpx.Request] = []
        flaky_attempts = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal flaky_attempts
            calls.append(request)
            if request.url.path == "/v1/youtube/videos/transcript":
                flaky_attempts += 1
                if flaky_attempts == 1:
                    return httpx.Response(
                        502,
                        json={"error": {"code": "temporarily_unavailable", "message": "Bad gateway", "requestId": "req_502"}},
                    )
            return httpx.Response(200, json=_ok_envelope({"path": request.url.path}))

        async with AsyncSocialFetch(
            api_key="sfk_async_key",
            max_retries=2,
            retry_backoff_base=0.0,
            transport=httpx.MockTransport(handler),
        ) as client:
            yt = await client.youtube.transcript("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
            ig = await client.instagram.profile("instagram")
            bal = await client.account.balance()

        self.assertEqual(flaky_attempts, 2)
        self.assertEqual(yt["data"], {"path": "/v1/youtube/videos/transcript"})
        self.assertEqual(ig["data"], {"path": "/v2/instagram/profiles/instagram"})
        self.assertEqual(bal["data"], {"path": "/v1/balance"})
        for req in calls:
            self.assertEqual(req.headers["x-api-key"], "sfk_async_key")
            self.assertEqual(req.headers["user-agent"], f"socialfetch-python/{__version__}")

    async def test_async_error_mapping(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                402,
                json={
                    "error": {
                        "code": "insufficient_credits",
                        "message": "Please top up.",
                        "requestId": "req_async_402",
                    }
                },
            )

        async with AsyncSocialFetch(
            api_key="sfk_async_key",
            retry_backoff_base=0.0,
            transport=httpx.MockTransport(handler),
        ) as client:
            with self.assertRaises(InsufficientCreditsError) as ctx:
                await client.linkedin.profile(handle="satyanadella")

        self.assertEqual(ctx.exception.status_code, 402)
        self.assertEqual(ctx.exception.request_id, "req_async_402")
        self.assertEqual(ctx.exception.code, "insufficient_credits")


if __name__ == "__main__":
    unittest.main()
