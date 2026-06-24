"""
DOM parsing: article text, engagement counts, author, scroll-and-collect loops.
"""

from dataclasses import asdict
from typing import Optional

from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from ..models import POST_CONTAINER_SELECTOR, ThreadPost


async def extract_counts(article) -> dict:
    # Threads renders counts as plain text spans adjacent to SVG icon buttons.
    # The aria-label on a button says "Like"/"Reply" but never includes the
    # number — we find the count span that lives next to each button.
    return await article.evaluate("""el => {
        const counts = {likes: null, replies: null, reposts: null};
        const parseNum = t => {
            const n = parseInt((t || '').replace(/,/g, ''), 10);
            return isNaN(n) ? null : n;
        };

        for (const svg of el.querySelectorAll('svg[aria-label]')) {
            const label = (svg.getAttribute('aria-label') || '').toLowerCase();
            if (!label) continue;
            const btn = svg.closest('[role="button"]') || svg.parentElement;
            const wrapper = btn ? btn.parentElement : null;
            if (!wrapper) continue;
            let count = null;
            for (const span of wrapper.querySelectorAll('span')) {
                const t = span.innerText.trim();
                if (/^[\\d,]+$/.test(t)) { count = parseNum(t); break; }
            }
            if (label.includes('like'))                                       counts.likes   = count;
            else if (label.includes('repl') || label.includes('comment'))     counts.replies = count;
            else if (label.includes('repost') || label.includes('share'))     counts.reposts = count;
        }

        for (const btn of el.querySelectorAll('[role="button"]')) {
            const label = (btn.getAttribute('aria-label') || '').toLowerCase();
            const m = label.match(/([\\d,]+)/);
            const value = m ? parseInt(m[1].replace(/,/g, ''), 10) : null;
            if (value === null) continue;
            if (label.includes('like') && counts.likes === null)                              counts.likes   = value;
            if ((label.includes('repl') || label.includes('comment')) && counts.replies === null) counts.replies = value;
            if ((label.includes('repost') || label.includes('share')) && counts.reposts === null) counts.reposts = value;
        }

        return counts;
    }""")


async def extract_author(article) -> str:
    try:
        link = await article.query_selector('a[href^="/@"]')
        if link:
            href = await link.get_attribute("href") or ""
            return href.lstrip("/@").split("/")[0]
    except Exception:
        pass
    return ""


async def parse_article(article) -> Optional[dict]:
    try:
        # Threads renders post body in div[dir="auto"] on modern UI;
        # span[dir="auto"] often captures usernames/mentions — pick the longest.
        text = ""
        for sel in ['div[dir="auto"]', 'span[dir="auto"]']:
            for el in await article.query_selector_all(sel):
                t = (await el.inner_text()).strip()
                if t and not t.startswith("http") and len(t) > len(text):
                    text = t

        if not text:
            return None

        time_el = await article.query_selector("time")
        timestamp = await time_el.get_attribute("datetime") if time_el else None

        link_el = await article.query_selector('a[href*="/post/"]')
        href = await link_el.get_attribute("href") if link_el else None
        post_url = f"https://www.threads.net{href}" if href else None

        return {
            "text": text,
            "timestamp": timestamp,
            "post_url": post_url,
            "author": await extract_author(article),
            **await extract_counts(article),
        }
    except Exception:
        return None


async def scroll_and_collect(page: Page, max_posts: int) -> list[dict]:
    collected: list[dict] = []
    seen: set[str] = set()
    stall = 0

    while len(collected) < max_posts:
        prev = len(collected)
        for article in await page.query_selector_all(POST_CONTAINER_SELECTOR):
            if len(collected) >= max_posts:
                break
            data = await parse_article(article)
            if data and data["text"] not in seen:
                seen.add(data["text"])
                collected.append(data)

        stall = 0 if len(collected) > prev else stall + 1
        if stall >= 3:
            break

        await page.evaluate("window.scrollBy(0, window.innerHeight * 2)")
        await page.wait_for_timeout(2_200)

    return collected


async def scroll_and_collect_comments(
    page: Page, max_comments: int
) -> tuple[Optional[dict], list[dict]]:
    """
    Returns (original_post, [replies]).
    The first container on a post page is always the original post.
    Clicks 'View X replies' buttons while scrolling to expand nested threads.
    """
    original: Optional[dict] = None
    collected: list[dict] = []
    seen: set[str] = set()
    stall = 0

    while len(collected) < max_comments:
        prev = len(collected)

        for btn in await page.query_selector_all('div[role="button"]'):
            try:
                label = (await btn.inner_text()).strip().lower()
                if "view" in label and "repl" in label:
                    await btn.click()
                    await page.wait_for_timeout(800)
            except Exception:
                pass

        containers = await page.query_selector_all(POST_CONTAINER_SELECTOR)
        for i, container in enumerate(containers):
            data = await parse_article(container)
            if not data:
                continue
            if original is None and i == 0:
                original = data
                continue
            if data["text"] not in seen:
                seen.add(data["text"])
                collected.append(data)
                if len(collected) >= max_comments:
                    break

        stall = 0 if len(collected) > prev else stall + 1
        if stall >= 3:
            break

        await page.evaluate("window.scrollBy(0, window.innerHeight * 2)")
        await page.wait_for_timeout(2_000)

    return original, collected


def raw_to_post(raw: dict, source: str) -> ThreadPost:
    return ThreadPost(
        source=source,
        username=raw.get("author", ""),
        text=raw["text"],
        timestamp=raw.get("timestamp"),
        likes=raw.get("likes"),
        replies=raw.get("replies"),
        reposts=raw.get("reposts"),
        post_url=raw.get("post_url"),
    )


def comments_from_raw(raw_list: list[dict], post_url: str) -> list[dict]:
    from dataclasses import asdict
    return [asdict(raw_to_post(r, post_url)) for r in raw_list]
