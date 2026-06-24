"""
Browser management: context creation, session persistence, login flow, modal helpers.
"""

import json
import re

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    TimeoutError as PlaywrightTimeoutError,
)

from ..models import (
    SESSION_FILE,
    THREADS_HOME_URL,
    THREADS_LOGIN_URL,
    THREADS_PASSWORD,
    THREADS_USERNAME,
    USER_AGENT,
)

# ---------------------------------------------------------------------------
# Session persistence
# ---------------------------------------------------------------------------

def load_session() -> list[dict]:
    if SESSION_FILE.exists():
        try:
            return json.loads(SESSION_FILE.read_text())
        except Exception:
            pass
    return []


def save_session(cookies: list[dict]) -> None:
    SESSION_FILE.write_text(json.dumps(cookies, indent=2))
    print(f"Session saved → {SESSION_FILE}")


async def apply_session(context: BrowserContext) -> bool:
    cookies = load_session()
    if cookies:
        await context.add_cookies(cookies)
        return True
    return False


# ---------------------------------------------------------------------------
# Browser context factory
# ---------------------------------------------------------------------------

async def new_context(browser: Browser) -> BrowserContext:
    return await browser.new_context(
        user_agent=USER_AGENT,
        locale="en-US",
        viewport={"width": 1280, "height": 900},
    )


# ---------------------------------------------------------------------------
# DOM helpers
# ---------------------------------------------------------------------------

async def dismiss_modals(page: Page) -> None:
    for sel in [
        'div[role="button"]:has-text("Decline")',
        'div[role="button"]:has-text("Not now")',
        'div[role="button"]:has-text("Close")',
        'div[role="button"]:has-text("Accept all")',
    ]:
        try:
            btn = await page.query_selector(sel)
            if btn:
                await btn.click()
                await page.wait_for_timeout(400)
        except Exception:
            pass


def hit_login_wall(page: Page) -> bool:
    return "login" in page.url


async def is_logged_in(page: Page) -> bool:
    try:
        await page.wait_for_selector(
            'a[href="/"][role="link"], svg[aria-label="Home"]',
            timeout=5_000,
        )
        return True
    except PlaywrightTimeoutError:
        return False


# ---------------------------------------------------------------------------
# Login flow
# ---------------------------------------------------------------------------

async def login(context: BrowserContext, headless: bool = True) -> bool:
    if not THREADS_USERNAME or not THREADS_PASSWORD:
        print("No credentials found. Set THREADS_USERNAME and THREADS_PASSWORD in .env")
        return False

    page = await context.new_page()
    print(f"[login] Navigating to {THREADS_LOGIN_URL} ...")
    await page.goto(THREADS_LOGIN_URL, wait_until="domcontentloaded", timeout=30_000)
    await page.wait_for_timeout(2_000)
    await dismiss_modals(page)

    USERNAME_SELECTORS = [
        'input[name="username"]',
        'input[placeholder="Username, phone or email"]',
        'input[aria-label="Username, phone or email"]',
    ]
    PASSWORD_SELECTORS = [
        'input[name="password"]',
        'input[placeholder="Password"]',
        'input[type="password"]',
    ]
    SUBMIT_SELECTORS = [
        'button[type="submit"]',
        'div[role="button"]:has-text("Log in")',
        'div[role="button"]:has-text("Log In")',
        'button:has-text("Log in")',
        'button:has-text("Log In")',
    ]

    username_sel = None
    for sel in USERNAME_SELECTORS:
        try:
            await page.wait_for_selector(sel, timeout=8_000)
            username_sel = sel
            break
        except PlaywrightTimeoutError:
            continue

    if not username_sel:
        print(f"[login] Could not find login form on {page.url}")
        await page.close()
        return False

    password_sel = None
    for sel in PASSWORD_SELECTORS:
        try:
            if await page.query_selector(sel):
                password_sel = sel
                break
        except Exception:
            continue

    if not password_sel:
        print("[login] Could not find password field.")
        await page.close()
        return False

    await page.fill(username_sel, THREADS_USERNAME)
    await page.wait_for_timeout(600)
    await page.fill(password_sel, THREADS_PASSWORD)
    await page.wait_for_timeout(600)

    submitted = False
    for sel in SUBMIT_SELECTORS:
        try:
            btn = await page.query_selector(sel)
            if btn:
                await btn.click()
                submitted = True
                break
        except Exception:
            continue

    if not submitted:
        print("[login] Could not find submit button.")
        await page.close()
        return False

    print("[login] Credentials submitted, waiting for redirect...")

    try:
        await page.wait_for_url(
            re.compile(r"(threads\.net(?!/login)|instagram\.com(?!/accounts/login))"),
            timeout=30_000,
        )
    except PlaywrightTimeoutError:
        pass

    await page.wait_for_timeout(2_000)
    await dismiss_modals(page)

    for sel in [
        'div[role="button"]:has-text("Not now")',
        'div[role="button"]:has-text("Save info")',
        'button:has-text("Not now")',
        'button:has-text("Save info")',
    ]:
        try:
            btn = await page.query_selector(sel)
            if btn:
                await btn.click()
                await page.wait_for_timeout(600)
        except Exception:
            pass

    if "instagram.com" in page.url:
        print("[login] Redirected to Instagram — navigating back to Threads...")
        await page.goto(THREADS_HOME_URL, wait_until="domcontentloaded", timeout=30_000)
        await page.wait_for_timeout(2_000)

    success = await is_logged_in(page)
    if success:
        cookies = await context.cookies()
        save_session(cookies)
        print(f"[login] Logged in as {THREADS_USERNAME}")
    else:
        print(f"[login] Login may have failed — current URL: {page.url}")
        print("[login] Check credentials or 2FA/checkpoint requirements.")

    await page.close()
    return success
