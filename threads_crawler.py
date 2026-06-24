import asyncio
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])

from src.threads_analytics.cli import main

if __name__ == "__main__":
    asyncio.run(main())
