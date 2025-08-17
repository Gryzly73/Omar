import json
import asyncio
from typing import Dict

from config import settings

_lock = asyncio.Lock()

async def load_user_points() -> Dict[int, int]:
    try:
        with open(settings.POINTS_FILE, 'r', encoding='utf-8') as f:
            raw = json.load(f)
            return {int(k): v for k, v in raw.items()}
    except FileNotFoundError:
        return {}

async def save_user_points(points: Dict[int, int]) -> None:
    async with _lock:
        with open(settings.POINTS_FILE, 'w', encoding='utf-8') as f:
            json.dump({str(k): v for k, v in points.items()}, f, ensure_ascii=False, indent=2)
