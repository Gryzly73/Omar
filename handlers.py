import io
import logging
import re
import asyncio
from pathlib import Path
from services.tts import speech_to_text

from telegram import (
    ReplyKeyboardRemove,
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup
)
from telegram.ext import ContextTypes, ConversationHandler

from config import settings
from storage import load_user_points, save_user_points
from services.tts import text_to_speech
from services.image import generate_image
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_chroma import Chroma
from langchain.text_splitter import RecursiveCharacterTextSplitter

import csv
from datetime import datetime

LOG_FILE = "analytics.csv"

def log_event(chat_id: int, username: str, msg_type: str, content: str):
    with open(LOG_FILE, "a", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            datetime.utcnow().isoformat(),
            chat_id,
            username or "",
            msg_type,
            content.replace("\n", " ")
        ])

# Стоимости действий
COSTS = {'poem': 1, 'voice': 6, 'gpt': 8, 'image': 15}

# Conversation states
ASK_USER, ASK_AMOUNT = range(2)

# Regex для MarkdownV2
_escape_re = re.compile(r'([_\*\[\]\(\)~`>\#\+\-=\|{}\.!])')

def escape_markdown(text: str) -> str:
    return _escape_re.sub(r'\\\1', text)

# Векторная база
def init_vectordb() -> Chroma:
    db_path = Path(settings.DB_DIR)
    embedding = OpenAIEmbeddings(openai_api_key=settings.OPENAI_API_KEY)

    if not db_path.exists():
        text = Path(settings.TEXT_FILE).read_text(encoding='utf-8')
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=250,
            chunk_overlap=100,
            separators=["\n", "**"]
        )
        chunks = splitter.split_text(text)
        metadatas = [{"chunk_id": i} for i in range(len(chunks))]
        vectordb = Chroma.from_texts(
            texts=chunks,
            embedding=embedding,
            metadatas=metadatas,
            persist_directory=str(db_path)
        )
#        vectordb.persist()
    else:
        vectordb = Chroma(
            persist_directory=str(db_path),
            embedding_function=embedding
        )
    return vectordb

# Инициализация LLM и БД
_embedding = OpenAIEmbeddings(openai_api_key=settings.OPENAI_API_KEY)
_llm = ChatOpenAI(openai_api_key=settings.OPENAI_API_KEY, temperature=0.7)
_vectordb = init_vectordb()

# Системный промпт
with open(settings.PROMPT_FILE, encoding='utf-8') as f:
    SYSTEM_PROMPT = f.read()

# Хранилище
_user_storage: dict[int, dict] = {}
_used_chunks: dict[int, set[int]] = {}

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    points = await load_user_points()
    chat_id = update.effective_chat.id
    if chat_id not in points:
        points[chat_id] = 100
        await save_user_points(points)
    pts = '∞' if chat_id == settings.ADMIN_ID else points[chat_id]
    kb = ReplyKeyboardMarkup([['Получить стих']], resize_keyboard=True)
    await update.message.reply_text(f'Привет! У вас {pts} баллов.', reply_markup=kb)

# === Conversation handlers for /addpoints ===
async def addpoints_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != settings.ADMIN_ID:
        return ASK_USER  # или ConversationHandler.END
    await update.message.reply_text(
        'Кому начисляем баллы? Отправьте @username или ID.',
        reply_markup=ReplyKeyboardRemove()
    )
    return ASK_USER

async def addpoints_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['target'] = update.message.text.strip()
    await update.message.reply_text('Сколько баллов добавить?')
    return ASK_AMOUNT

async def addpoints_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    try:
        amount = int(text)
    except ValueError:
        await update.message.reply_text('Введите целое число.')
        return ASK_AMOUNT

    target = context.user_data['target']
    if target.startswith('@'):
        try:
            chat = await context.bot.get_chat(target)
            target_id = chat.id
        except:
            await update.message.reply_text('Пользователь не найден.')
            return ASK_USER
    else:
        try:
            target_id = int(target)
        except ValueError:
            await update.message.reply_text('Неверный ID. Повторите.')
            return ASK_USER

    points = await load_user_points()
    points[target_id] = points.get(target_id, 100) + amount
    await save_user_points(points)

    await update.message.reply_text(
        f'Пользователю {target} добавлено {amount} баллов. ' \
        f'Новый баланс: {points[target_id]}'
    )
    return ConversationHandler.END

async def addpoints_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('Операция отменена.', reply_markup=ReplyKeyboardRemove())
    return ConversationHandler.END

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    # логируем текстовый запрос
    user = update.effective_user
    log_event(
        chat_id=user.id,
        username=user.username,
        msg_type="text",
        content=update.message.text
    )
    text = update.message.text.strip()
    print("1")
    print(text)
    chat_id = update.effective_chat.id
    # Кнопка "Получить стих"
    if text == "Получить стих":
        await update.message.reply_text("Введите тему для стиха:")
        return
    print("2")
    print(text)
    points = await load_user_points()
    if chat_id not in points:
        points[chat_id] = 100
    if chat_id != settings.ADMIN_ID and points[chat_id] < COSTS['poem']:
        await update.message.reply_text("Недостаточно баллов для получения стиха.")
        return
    # Списываем баллы
    if chat_id != settings.ADMIN_ID:
        points[chat_id] -= COSTS['poem']
        await save_user_points(points)

    # Поиск в векторке
    raw = _vectordb.similarity_search(text, k=8)
    used = _used_chunks.setdefault(chat_id, set())
    new = [d for d in raw if d.metadata['chunk_id'] not in used]
    if not new:
        used.clear()
        new = raw
    first = new[0]
    used.add(first.metadata['chunk_id'])
    poem = first.page_content
    ctx = "\n\n".join(d.page_content for d in new[:3])
    _user_storage[chat_id] = {'poem': poem, 'ctx': ctx, 'question': text}

    pts = '∞' if chat_id == settings.ADMIN_ID else points[chat_id]
    buttons = [
        [InlineKeyboardButton(f"Добавить озвучку (–{COSTS['voice']})", callback_data="voice")],
        [InlineKeyboardButton(f"Добавить рассуждения (–{COSTS['gpt']})", callback_data="gpt")],
        [InlineKeyboardButton(f"Добавить иллюстрацию (–{COSTS['image']})", callback_data="image")]
    ]
    await update.message.reply_text(f"📄 Стих:\n{poem}\n\nОстаток: {pts}",
                                    reply_markup=InlineKeyboardMarkup(buttons))

async def voice_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # 1) Скачиваем файл из Telegram
    f = await context.bot.get_file(update.message.voice.file_id)
    audio_bytes = await f.download_as_bytearray()

    # 2) Распознаём
    text = await speech_to_text(audio_bytes)
    if not text:
        return await update.message.reply_text("Не расслышал, повторите, пожалуйста.")

    # 3) «Логика как для текстового»: similarity_search, списание баллов и т.п.
    # Например:
   # chunks = _vectordb.similarity_search(text, k=3)
   # answer = chunks[0].page_content
   # await update.message.reply_text(f"Вы сказали: «{text}»\n\nСтих:\n{answer}")
    # 3) Сообщаем пользователю, что он сказал (можно убрать)
    await update.message.reply_text(f"Вы сказали: «{text}»")

    chat_id = update.effective_chat.id

    # Проверяем и списываем баллы
    points = await load_user_points()
    if chat_id not in points:
        points[chat_id] = 100
    if chat_id != settings.ADMIN_ID and points[chat_id] < COSTS['poem']:
        return await update.message.reply_text("Недостаточно баллов для получения стиха.")
    if chat_id != settings.ADMIN_ID:
        points[chat_id] -= COSTS['poem']
        await save_user_points(points)

    # Поиск по векторной БД
    raw = _vectordb.similarity_search(text, k=8)
    used = _used_chunks.setdefault(chat_id, set())
    new = [d for d in raw if d.metadata['chunk_id'] not in used]
    if not new:
        used.clear()
        new = raw
    first = new[0]
    used.add(first.metadata['chunk_id'])
    poem = first.page_content
    ctx = "\n\n".join(d.page_content for d in new[:3])
    _user_storage[chat_id] = {'poem': poem, 'ctx': ctx, 'question': text}

    # Собираем кнопки
    pts = '∞' if chat_id == settings.ADMIN_ID else points[chat_id]
    buttons = [
        [InlineKeyboardButton(f"Добавить озвучку (–{COSTS['voice']})", callback_data="voice")],
        [InlineKeyboardButton(f"Добавить рассуждения (–{COSTS['gpt']})", callback_data="gpt")],
        [InlineKeyboardButton(f"Добавить иллюстрацию (–{COSTS['image']})", callback_data="image")],
    ]
    keyboard = InlineKeyboardMarkup(buttons)

    # Отправляем стих и меню
    await update.message.reply_text(f"📄 Стих:\n{poem}\n\nОстаток: {pts}", reply_markup=keyboard)

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:

    # логируем событие callback
    user = update.effective_user
    if update.callback_query:
        content = update.callback_query.data
        msg_type = "callback"
    else:
        # на всякий случай, если всё же будет message
        content = update.message.text
        msg_type = "text"

    log_event(
        chat_id=user.id,
        username=user.username,
        msg_type=msg_type,
        content=content
    )

    query = update.callback_query
    await query.answer()
    chat_id = query.message.chat_id
    key = query.data
    cost = COSTS.get(key, 0)

    points = await load_user_points()
    if chat_id != settings.ADMIN_ID and points.get(chat_id, 0) < cost:
        await query.message.reply_text("Недостаточно баллов для этой опции.")
        return

    data = _user_storage.get(chat_id, {})

    # Озвучка
    if key == 'voice':
        if 'voice' not in data:
            cleaned = data['poem'].replace('*', '')
            media = await text_to_speech(cleaned)
            data['voice'] = media
            if chat_id != settings.ADMIN_ID:
                points[chat_id] -= cost
                await save_user_points(points)
        await query.message.reply_voice(voice=io.BytesIO(data['voice']))

    # Рассуждения GPT
    elif key == 'gpt':
        if 'gpt' not in data:
            prompt = SYSTEM_PROMPT.format(context=data['ctx'], question=data['question'])
            # Выполняем LLM в пуле
            result = await asyncio.get_event_loop().run_in_executor(
                None, lambda: _llm.invoke(prompt).text()
            )
            data['gpt'] = result
            if chat_id != settings.ADMIN_ID:
                points[chat_id] -= cost
                await save_user_points(points)
        text_out = escape_markdown(data['gpt'])
        await query.message.reply_text(text_out, parse_mode='MarkdownV2')

    # Иллюстрация
    elif key == 'image':
        if 'image' not in data:
            media = await generate_image(data['poem'])
            data['image'] = media
            if chat_id != settings.ADMIN_ID:
                points[chat_id] -= cost
                await save_user_points(points)
        await query.message.reply_photo(photo=io.BytesIO(data['image']))

    # Отображение баланса
    pts = '∞' if chat_id == settings.ADMIN_ID else points.get(chat_id, 0)
    await query.message.reply_text(f"Остаток: {pts}")
