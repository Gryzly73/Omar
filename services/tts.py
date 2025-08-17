import time
import jwt
import json
import logging
import aiohttp
from config import settings

_iam_token: str = ''
_token_expires_at: float = 0
_session: aiohttp.ClientSession = None

async def get_session() -> aiohttp.ClientSession:
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession()
    return _session

async def _refresh_iam_token() -> str:
    global _iam_token, _token_expires_at
    now = time.time()
    if _iam_token and now < _token_expires_at - 60:
        return _iam_token

    data = json.load(open(settings.API_KEY_FILE, encoding='utf-8'))
    api_key = {
        "service_account_id": data["service_account_id"],
        "key_id": data["id"],
        "private_key": data["private_key"].replace("\\n", "\n")
    }
    payload = {
        "aud": "https://iam.api.cloud.yandex.net/iam/v1/tokens",
        "iss": api_key["service_account_id"],
        "iat": int(now),
        "exp": int(now) + 3600
    }
    token_jwt = jwt.encode(
        payload,
        api_key["private_key"],
        algorithm="PS256",
        headers={"kid": api_key["key_id"]}
    )
    session = await get_session()
    async with session.post(
        "https://iam.api.cloud.yandex.net/iam/v1/tokens",
        json={"jwt": token_jwt}
    ) as resp:
        resp.raise_for_status()
        body = await resp.json()
    _iam_token = body["iamToken"]
    _token_expires_at = now + 3600
    return _iam_token

async def text_to_speech(text: str, voice: str = "alena") -> bytes:
    """Генерация аудио через Яндекс TTS"""
    try:
        token = await _refresh_iam_token()
        session = await get_session()
        async with session.post(
            "https://tts.api.cloud.yandex.net/speech/v1/tts:synthesize",
            headers={"Authorization": f"Bearer {token}"},
            data={"text": text, "voice": voice, "folderId": settings.FOLDER_ID, "format": "oggopus"}
        ) as resp:
            resp.raise_for_status()
            return await resp.read()
    except Exception:
        logging.exception("Ошибка при генерации TTS")
        raise

# --- Новая функция распознавания ---
async def speech_to_text(audio_bytes: bytes, lang: str = "ru-RU") -> str:
    """Распознать речь из raw-байтов ogg/opus через Яндекс SpeechKit."""
    token = await _refresh_iam_token()
    session = await get_session()
    params = {
        "folderId": settings.FOLDER_ID,
        "lang": lang,
        "format": "oggopus"
    }
    async with session.post(
        "https://stt.api.cloud.yandex.net/speech/v1/stt:recognize",
        params=params,
        headers={"Authorization": f"Bearer {token}"},
        data=audio_bytes
    ) as resp:
        resp.raise_for_status()
        result = await resp.json()
    # result = {"result": "распознанный текст", ...}
    return result.get("result", "").strip()