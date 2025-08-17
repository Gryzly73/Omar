import aiohttp
import logging

async def translate_to_english(text: str) -> str:
    """Перевод текста через MyMemory API"""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                "https://api.mymemory.translated.net/get",
                params={"q": text, "langpair": "ru|en"}
            ) as resp:
                resp.raise_for_status()
                data = await resp.json()
                return data["responseData"]["translatedText"]
    except Exception:
        logging.exception("Ошибка перевода")
        raise