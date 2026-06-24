"""
High-level crawlers: profile, hashtag, single post with comments.
All crawlers reuse a single browser context per run.
"""

import re
from dataclasses import asdict
from typing import Optional
from urllib.parse import quote, quote_plus

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

from ..models import POST_CONTAINER_SELECTOR, THREADS_PROFILE_URL, ThreadPost
from ..processing.parser import (
    comments_from_raw,
    raw_to_post,
    scroll_and_collect,
    scroll_and_collect_comments,
)
from .browser import apply_session, dismiss_modals, hit_login_wall, login, new_context


# ---------------------------------------------------------------------------
# Authenticated page opener
# ---------------------------------------------------------------------------

async def open_page(
    context: BrowserContext,
    browser: Browser,
    url: str,
    headless: bool,
) -> Optional[Page]:
    page = await context.new_page()
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
    except PlaywrightTimeoutError:
        await page.goto(url, wait_until="networkidle", timeout=45_000)

    await dismiss_modals(page)

    if hit_login_wall(page):
        print("[auth] Login wall detected — attempting login...")
        if not await login(context, headless=headless):
            await page.close()
            return None
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        await dismiss_modals(page)

    return page


# ---------------------------------------------------------------------------
# Comment fetcher (reuses existing browser context)
# ---------------------------------------------------------------------------

async def fetch_comments_for_post(
    context: BrowserContext,
    browser: Browser,
    post_url: str,
    max_comments: int,
    headless: bool,
) -> list[dict]:
    page = await open_page(context, browser, post_url, headless)
    if page is None:
        return []
    try:
        await page.wait_for_selector(POST_CONTAINER_SELECTOR, timeout=15_000)
        await page.wait_for_timeout(2_000)
        _, comments_raw = await scroll_and_collect_comments(page, max_comments)
    except PlaywrightTimeoutError:
        comments_raw = []
    finally:
        await page.close()

    return comments_from_raw(comments_raw, post_url)


# ---------------------------------------------------------------------------
# Profile crawl
# ---------------------------------------------------------------------------

async def crawl_profile(
    username: str, max_posts: int = 50, headless: bool = True
) -> list[ThreadPost]:
    url = THREADS_PROFILE_URL.format(username=username)
    print(f"[profile] {url}")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await new_context(browser)
        await apply_session(context)

        page = await open_page(context, browser, url, headless)
        if page is None:
            await browser.close()
            return []

        try:
            await page.wait_for_selector(POST_CONTAINER_SELECTOR, timeout=15_000)
        except PlaywrightTimeoutError:
            print("No posts found — profile may be private or username is incorrect.")
            await browser.close()
            return []

        raw = await scroll_and_collect(page, max_posts)
        await browser.close()

    posts = [raw_to_post(r, f"@{username}") for r in raw]
    print(f"Collected {len(posts)} posts from @{username}")
    return posts


# ---------------------------------------------------------------------------
# Hashtag crawl
# ---------------------------------------------------------------------------

async def crawl_hashtag(
    tag: str, max_posts: int = 50, max_comments: int = 50, headless: bool = True
) -> list[dict]:
    tag = tag.lstrip("#")

    # Multi-word tags are not valid hashtags — search as a phrase without #.
    # Single-word tags use the # prefix for proper hashtag search.
    if " " in tag:
        search_q = quote_plus(tag)
    else:
        search_q = "%23" + quote(tag, safe="")

    urls = [
        f"https://www.threads.net/search?q={search_q}&serp_type=default",
        f"https://www.threads.net/tag/{quote(tag, safe='')}",
    ]

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await new_context(browser)
        await apply_session(context)

        raw: list[dict] = []
        for url in urls:
            print(f"[hashtag] Trying: {url}")
            page = await open_page(context, browser, url, headless)
            if page is None:
                break

            try:
                await page.wait_for_selector(POST_CONTAINER_SELECTOR, timeout=12_000)
            except PlaywrightTimeoutError:
                print("  No posts at this URL, trying next...")
                await page.close()
                continue

            await page.wait_for_timeout(2_000)
            raw = await scroll_and_collect(page, max_posts)
            await page.close()
            if raw:
                break

        posts = [raw_to_post(r, f"#{tag}") for r in raw]

        results: list[dict] = []
        for i, post in enumerate(posts, 1):
            post_dict = asdict(post)
            if max_comments > 0 and post.post_url:
                print(f"  [{i}/{len(posts)}] Fetching comments: {post.post_url}")
                post_dict["comments"] = await fetch_comments_for_post(
                    context, browser, post.post_url, max_comments, headless
                )
            else:
                post_dict["comments"] = []
            results.append(post_dict)

        await browser.close()

    if not results:
        print(f"No posts found for: {tag}")
    else:
        print(f"Collected {len(results)} posts (with comments) for: {tag}")
    return results


# ---------------------------------------------------------------------------
# Single post + all comments
# ---------------------------------------------------------------------------

async def crawl_post_comments(
    post_url: str, max_comments: int = 100, headless: bool = True
) -> Optional[dict]:
    print(f"[post] {post_url}")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await new_context(browser)
        await apply_session(context)

        page = await open_page(context, browser, post_url, headless)
        if page is None:
            await browser.close()
            return None

        try:
            await page.wait_for_selector(POST_CONTAINER_SELECTOR, timeout=15_000)
        except PlaywrightTimeoutError:
            print("Post not found or failed to load.")
            await browser.close()
            return None

        await page.wait_for_timeout(2_000)
        original_raw, comments_raw = await scroll_and_collect_comments(page, max_comments)
        await browser.close()

    if not original_raw:
        print("Could not parse the original post.")
        return None

    m = re.search(r"/@([^/]+)/post/", post_url)
    author = m.group(1) if m else original_raw.get("author", "")

    original_post = ThreadPost(
        source=post_url,
        username=author,
        text=original_raw["text"],
        timestamp=original_raw.get("timestamp"),
        likes=original_raw.get("likes"),
        replies=original_raw.get("replies"),
        reposts=original_raw.get("reposts"),
        post_url=post_url,
    )

    print(f"Collected {len(comments_raw)} comments for post by @{author}")
    return {
        "post": asdict(original_post),
        "total_comments_scraped": len(comments_raw),
        "comments": comments_from_raw(comments_raw, post_url),
    }
