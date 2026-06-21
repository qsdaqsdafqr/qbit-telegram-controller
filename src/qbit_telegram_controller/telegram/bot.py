"""Bot and dispatcher factories."""

from __future__ import annotations

from aiogram import Bot, Dispatcher

from qbit_telegram_controller.application import TorrentApplicationService
from qbit_telegram_controller.auth import AuthorizationService
from qbit_telegram_controller.config import AppSettings

from .handlers import build_router
from .i18n import COMMAND_MENU_LANGUAGE_CODES, command_menu
from .middleware import TelegramAuthorizationMiddleware


def create_bot(settings: AppSettings) -> Bot:
    return Bot(token=settings.telegram_bot_token.get_secret_value())


async def configure_bot_menu(bot: Bot) -> None:
    """Register Telegram command menus for default and Chinese clients."""

    await bot.set_my_commands(command_menu("en"))
    for language_code in COMMAND_MENU_LANGUAGE_CODES:
        await bot.set_my_commands(command_menu("zh"), language_code=language_code)


def create_dispatcher(
    *,
    settings: AppSettings,
    application: TorrentApplicationService,
) -> Dispatcher:
    dispatcher = Dispatcher()
    router = build_router(application)
    authorization = AuthorizationService(settings.telegram_allowed_user_ids)
    authorization_middleware = TelegramAuthorizationMiddleware(authorization)
    router.message.middleware(authorization_middleware)
    router.callback_query.middleware(authorization_middleware)
    dispatcher.include_router(router)
    dispatcher.startup.register(configure_bot_menu)
    return dispatcher
