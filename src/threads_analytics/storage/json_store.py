"""
Storage layer: persist crawl results as JSON files.
"""

import json
from dataclasses import asdict
from datetime import datetime

from ..models import ThreadPost


def save_output(posts: list, output_path: str) -> None:
    rows = [asdict(p) if isinstance(p, ThreadPost) else p for p in posts]
    data = {
        "crawled_at": datetime.utcnow().isoformat() + "Z",
        "total": len(rows),
        "posts": rows,
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"Saved → {output_path}")


def save_post_detail(detail: dict, output_path: str) -> None:
    data = {
        "crawled_at": datetime.utcnow().isoformat() + "Z",
        **detail,
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"Saved → {output_path}")
