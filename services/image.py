import aiohttp
import logging
from config import settings
from services.translate import translate_to_english

async def generate_image(prompt: str) -> bytes:
    """Генерация изображения через StabilityAI"""
    try:
        en_prompt = await translate_to_english(prompt)
        enhanced = f"{en_prompt}, persian miniature style, golden ornaments, 4k"
        async with aiohttp.ClientSession() as session:
            async with session.post(
                "https://api.stability.ai/v2beta/stable-image/generate/sd3",
                headers={"Authorization": f"Bearer {settings.STABILITY_API_KEY}", "Accept": "image/*"},
                data={"prompt": enhanced, "output_format": "jpeg", "aspect_ratio": "9:16", "model": "sd3"}
            ) as resp:
                resp.raise_for_status()
                return await resp.read()
    except Exception:
        logging.exception("Ошибка генерации изображения")
        raise