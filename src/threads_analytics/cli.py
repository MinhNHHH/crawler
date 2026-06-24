"""
CLI entry point — parses arguments and dispatches to the correct crawler.
"""

import argparse
import asyncio
import sys

from playwright.async_api import async_playwright

from .collection.browser import login, new_context
from .collection.crawler import crawl_hashtag, crawl_post_comments, crawl_profile
from .storage.json_store import save_output, save_post_detail


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Crawl public posts from a Threads profile, hashtag, or single post."
    )
    sub = parser.add_subparsers(dest="mode", required=True)

    p_profile = sub.add_parser("profile", help="Crawl a user profile")
    p_profile.add_argument("username", help="Threads username (without @)")
    p_profile.add_argument("--max-posts", type=int, default=50)
    p_profile.add_argument("--output", default="threads_output.json")
    p_profile.add_argument("--show-browser", action="store_true")

    p_tag = sub.add_parser("hashtag", help="Crawl posts by hashtag or keyword phrase")
    p_tag.add_argument("tag", help="Hashtag or phrase (quote multi-word terms)")
    p_tag.add_argument("--max-posts", type=int, default=50)
    p_tag.add_argument("--max-comments", type=int, default=50,
                       help="Max comments per post (0 = skip)")
    p_tag.add_argument("--output", default="threads_output.json")
    p_tag.add_argument("--show-browser", action="store_true")

    p_post = sub.add_parser("post", help="Fetch all comments from a single post URL")
    p_post.add_argument("url", help="Full Threads post URL")
    p_post.add_argument("--max-comments", type=int, default=100)
    p_post.add_argument("--output", default="threads_post.json")
    p_post.add_argument("--show-browser", action="store_true")

    p_login = sub.add_parser("login", help="Test login and save session cookies")
    p_login.add_argument("--show-browser", action="store_true")

    return parser.parse_args()


async def main() -> None:
    args = parse_args()
    headless = not getattr(args, "show_browser", False)

    if args.mode == "login":
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=headless)
            context = await new_context(browser)
            ok = await login(context, headless=headless)
            await browser.close()
        sys.exit(0 if ok else 1)

    if args.mode == "post":
        result = await crawl_post_comments(args.url, args.max_comments, headless)
        if result:
            save_post_detail(result, args.output)
        else:
            sys.exit(1)
        return

    if args.mode == "profile":
        posts = await crawl_profile(args.username, args.max_posts, headless)
    else:
        posts = await crawl_hashtag(args.tag, args.max_posts, args.max_comments, headless)

    if posts:
        save_output(posts, args.output)
    else:
        sys.exit(1)
