# socialfetch — Official Python SDK for Social Fetch

**Social Fetch** is one unified Python API for **87 platforms** and **1,114 live operations**—including TikTok, Instagram, YouTube, X (Twitter), Reddit, and LinkedIn—returning normalized `{ data, meta }` JSON with no proxies or OAuth app reviews. Start with **100 free credits** (no card) plus **250 bonus credits** with a saved card, PAYG from **$14**, and hosted MCP at `https://api.socialfetch.dev/mcp`.

[![PyPI](https://img.shields.io/pypi/v/socialfetch)](https://pypi.org/project/socialfetch/)
[![Python Versions](https://img.shields.io/pypi/pyversions/socialfetch)](https://pypi.org/project/socialfetch/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://github.com/social-freak-ltd/socialfetch-python/blob/main/LICENSE)

---

## Installation

```bash
pip install socialfetch
```

Requires Python 3.9+. Get your API key (`sfk_...`) with **100 free credits** at [socialfetch.dev](https://www.socialfetch.dev) and set it as an environment variable:

```bash
export SOCIALFETCH_API_KEY="sfk_your_api_key"
```

---

## Quickstart (3-Line Examples)

Every method returns the unified `{ "data": ..., "meta": { "requestId", "creditsCharged", "version" } }` JSON envelope.

### TikTok Transcript

```python
from socialfetch import SocialFetch

client = SocialFetch()  # reads SOCIALFETCH_API_KEY
res = client.tiktok.transcript("https://www.tiktok.com/@tiktok/video/7106594312292453675")
print(res["data"])
```

### Instagram Profile (No Meta App Review or Graph API)

```python
from socialfetch import SocialFetch

client = SocialFetch()
res = client.instagram.profile("instagram", include=["recentMedia"])
print(res["data"])
```

### YouTube Transcript (No YouTube Data API Quota Limits)

```python
from socialfetch import SocialFetch

client = SocialFetch()
res = client.youtube.transcript("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
print(res["data"])
```

### X / Twitter Search

```python
from socialfetch import SocialFetch

client = SocialFetch()
res = client.twitter.search("python ai agents", limit=20)
print(res["data"])
```

### Reddit Thread & Comments

```python
from socialfetch import SocialFetch

client = SocialFetch()
res = client.reddit.post("https://www.reddit.com/r/Python/comments/1example/title/")
print(res["data"])
```

### LinkedIn Profile (No Partner Program or Session Cookies)

```python
from socialfetch import SocialFetch

client = SocialFetch()
res = client.linkedin.profile("https://www.linkedin.com/in/satyanadella")
print(res["data"])
```

---

## Supported Platforms & Transparent Credit Pricing

Every response reports the exact credit cost in `response["meta"]["creditsCharged"]`. Failed infrastructure requests are never charged.

### Key Platforms & Capabilities

| Platform | Capabilities | Python SDK Helpers | Typical Credit Cost |
| --- | --- | --- | --- |
| **TikTok** | Profiles, videos, spoken transcripts, comments, keyword & hashtag search, TikTok Shop, Ad Library | `client.tiktok.profile`, `.videos`, `.transcript`, `.comments`, `.search` | 1 credit (5 for transcripts) |
| **Instagram** | Public profiles (no Graph API), posts, Reels, comments, spoken transcripts, stories, highlights, followers | `client.instagram.profile`, `.posts`, `.reels`, `.comments`, `.transcript` | 1 credit (3 comments, 5 transcripts) |
| **YouTube** | Channels, video metadata, transcripts with no daily quota caps, comments, search, Shorts, playlists | `client.youtube.channel`, `.video`, `.transcript`, `.comments`, `.search` | 1 credit (5 for transcripts) |
| **X / Twitter** | Public profiles, tweets, threads, replies, quotes, search, hashtags, communities, Spaces | `client.twitter.profile`, `.tweet`, `.search` | 1 credit |
| **Reddit** | Subreddits, threads, comment trees, video transcripts, global & subreddit search | `client.reddit.subreddit`, `.post`, `.comments`, `.search` | 1 credit (3 for comments) |
| **LinkedIn** | Live profiles, company pages, posts, job search, hiring teams, Ad Library (no partner review) | `client.linkedin.profile`, `.company`, `.posts`, `.jobs` | 1–6 credits (5 per profile, 1 per v1 company) |
| **+81 More Platforms** | Facebook & Meta Ad Library, Threads, Bluesky, Google Ad Library, Pinterest, Spotify, GitHub, Twitch, Telegram, Snapchat, Web Markdown/Extract | `client.get("/v1/...")` / `client.post("/v1/...")` | From 1 credit per lookup |

### Pay-As-You-Go Packs & Monthly Plans

New accounts receive **100 free credits** with no credit card required, plus **250 bonus credits** when saving a card. Pay-as-you-go credits never expire.

| Option | Price (USD) | Included Credits | Rate / 1,000 Credits | Notes |
| --- | --- | --- | --- | --- |
| **Free Tier** | $0 | 100 (+250 card bonus) | Free | No credit card required for the first 100 credits |
| **PAYG Starter** | $14 | 1,000 | $14.00 | Credits never expire |
| **PAYG Project** | $29 | 5,000 | $5.80 | One-off pack; never enables auto top-up |
| **PAYG Growth** | $59 | 25,000 | $2.36 | Credits never expire |
| **PAYG Scale** | $379 | 230,000 (200k + 30k bonus) | $1.65 | Best non-expiring PAYG rate |
| **Starter Plan** | $29 / mo | 18,000 / mo | $1.61 | Up to 25 active monitors |
| **Growth Plan** | $79 / mo | 50,000 / mo | $1.58 | Up to 100 active monitors, 5 seats |
| **Scale Plan** | $225 / mo | 150,000 / mo | $1.50 | Up to 250 active monitors, 25 seats |

See full pricing details and per-endpoint credit rates at [socialfetch.dev/pricing](https://www.socialfetch.dev/pricing).

---

## Accessing All 1,114 Operations Across 87 Platforms

Beyond the flagship resource helpers (`tiktok`, `instagram`, `youtube`, `twitter`, `reddit`, `linkedin`, `account`), use `.get()` and `.post()` to call any endpoint in the [Social Fetch OpenAPI catalog](https://www.socialfetch.dev/docs):

```python
from socialfetch import SocialFetch

with SocialFetch() as client:
    # Check your key and credit balance
    me = client.account.whoami()
    balance = client.account.balance()

    # Call any of the 1,114 operations across 87 platforms
    meta_ads = client.get(
        "/v1/facebook/ad-library/companies/ads",
        params={"companyName": "Nike", "country": "US"},
    )
    bluesky = client.get("/v1/bluesky/profiles/bsky.app")
    ask = client.post("/v1/ask", json={"query": "Latest YouTube videos from @mkbhd"})
```

---

## Async Usage

Use `AsyncSocialFetch` for concurrent workloads with `asyncio`:

```python
import asyncio
from socialfetch import AsyncSocialFetch


async def main() -> None:
    async with AsyncSocialFetch(max_retries=3) as client:
        tt, ig, yt = await asyncio.gather(
            client.tiktok.profile("tiktok"),
            client.instagram.profile("instagram"),
            client.youtube.channel("mkbhd"),
        )
        print(tt["data"], ig["data"], yt["data"])


asyncio.run(main())
```

---

## Error Handling & Automatic Retries

The SDK automatically retries transient HTTP `429`, `502`, `503`, and `504` responses with exponential backoff (respecting `Retry-After` headers when present). Configure `max_retries` when initializing the client.

```python
from socialfetch import (
    AuthenticationError,
    InsufficientCreditsError,
    NotFoundError,
    RateLimitError,
    SocialFetch,
    SocialFetchError,
)

client = SocialFetch(api_key="sfk_your_api_key", max_retries=3)

try:
    profile = client.tiktok.profile("tiktok")
except AuthenticationError as err:
    print("Check your API key:", err.status_code, err.request_id)
except InsufficientCreditsError as err:
    print("Top up credits:", err.checkout_url or "https://www.socialfetch.dev/pricing")
except RateLimitError as err:
    print("Rate limited; retry after:", err.retry_after)
except NotFoundError as err:
    print("Resource not found:", err.code, err.message)
except SocialFetchError as err:
    print("API error:", err.status_code, err.code, err.request_id, err.message)
```

---

## Hosted MCP Server for AI Agents

Need Claude, Cursor, ChatGPT, or an autonomous agent to query live social data directly? Connect to Social Fetch's hosted Streamable HTTP MCP server:

- **MCP Endpoint:** `https://api.socialfetch.dev/mcp`
- **Authentication:** OAuth 2.1, `x-api-key`, or x402
- **Setup Guide:** [socialfetch.dev/mcp](https://www.socialfetch.dev/mcp)

---

## Links & Documentation

- **Website & Free API Key:** <https://www.socialfetch.dev>
- **API Documentation & 1,114-Endpoint Reference:** <https://www.socialfetch.dev/docs>
- **Pricing & Credit Packs:** <https://www.socialfetch.dev/pricing>
- **Hosted MCP Server Docs:** <https://www.socialfetch.dev/mcp>
- **Source Repository:** <https://github.com/social-freak-ltd/socialfetch-python>
- **License:** MIT
