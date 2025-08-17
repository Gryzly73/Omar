# bot.py
# bot.py
import logging
from telegram import BotCommand, BotCommandScopeDefault, BotCommandScopeChat, ReplyKeyboardRemove

from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ConversationHandler,
    filters
)
from config import settings
from handlers import (
    start,
    handle_message,
    button_handler,
    addpoints_start,
    addpoints_user,
    addpoints_amount,
    addpoints_cancel
)
from handlers import voice_message
ASK_USER, ASK_AMOUNT = range(2)

# Состояния для ConversationHandler\ nASK_USER, ASK_AMOUNT = range(2)

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

async def setup_commands(app):
    # Команды для всех пользователей
    await app.bot.set_my_commands(
        [BotCommand("start", "Запустить бота")],
        scope=BotCommandScopeDefault()
    )
    # Команды для администратора
    await app.bot.set_my_commands(
        [
            BotCommand("start", "Запустить бота"),
            BotCommand("addpoints", "Начислить баллы пользователю"),
        ],
        scope=BotCommandScopeChat(chat_id=settings.ADMIN_ID)
    )


def main() -> None:
    # Создание приложения с пост-инициализацией команд
    app = (
        ApplicationBuilder()
        .token(settings.TELEGRAM_TOKEN)
        .post_init(setup_commands)
        .build()
    )

    # ConversationHandler для /addpoints
    conv_addpoints = ConversationHandler(
        entry_points=[CommandHandler("addpoints", addpoints_start)],
        states={
            ASK_USER: [MessageHandler(filters.TEXT & ~filters.COMMAND, addpoints_user)],
            ASK_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, addpoints_amount)],
        },
        fallbacks=[CommandHandler("cancel", addpoints_cancel)],
    )

    # Регистрируем хендлеры
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.VOICE, voice_message))
    app.add_handler(conv_addpoints)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(CallbackQueryHandler(button_handler))


    logging.info("🚀 Бот запущен и готов к работе!")
    app.run_polling()


if __name__ == '__main__':
    main()
