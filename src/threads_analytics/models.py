import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# Credentials
# ---------------------------------------------------------------------------

THREADS_USERNAME: str = os.getenv("THREADS_USERNAME", "")
THREADS_PASSWORD: str = os.getenv("THREADS_PASSWORD", "")

# ---------------------------------------------------------------------------
# URLs
# ---------------------------------------------------------------------------

THREADS_LOGIN_URL   = "https://www.threads.net/login"
THREADS_HOME_URL    = "https://www.threads.net/"
THREADS_PROFILE_URL = "https://www.threads.net/@{username}"

# ---------------------------------------------------------------------------
# Browser / DOM constants
# ---------------------------------------------------------------------------

SESSION_FILE = Path("session.json")

POST_CONTAINER_SELECTOR = 'div[data-pressable-container="true"]'

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class ThreadPost:
    source: str            # "@username" or "#hashtag" or post URL
    username: str          # post author
    text: str
    timestamp: Optional[str]
    likes: Optional[int]
    replies: Optional[int]
    reposts: Optional[int]
    post_url: Optional[str]
