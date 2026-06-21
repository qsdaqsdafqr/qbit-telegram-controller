"""Telegram bot integration layer."""

from .bot import configure_bot_menu, create_bot, create_dispatcher
from .callback_data import (
    EXPIRED_CALLBACK_MESSAGE,
    LIST_FILTER_ALL,
    LIST_FILTER_DOWNLOADING,
    decode_callback_data,
    encode_callback_data,
)
from .handlers import (
    build_router,
    handle_add_text_message,
    handle_callback_query,
    handle_help,
    handle_list_command,
    handle_start,
    handle_status,
    handle_torrent_file_message,
)
from .middleware import UNAUTHORIZED_MESSAGE, TelegramAuthorizationMiddleware

__all__ = [
    "EXPIRED_CALLBACK_MESSAGE",
    "LIST_FILTER_ALL",
    "LIST_FILTER_DOWNLOADING",
    "TelegramAuthorizationMiddleware",
    "UNAUTHORIZED_MESSAGE",
    "build_router",
    "configure_bot_menu",
    "create_bot",
    "create_dispatcher",
    "decode_callback_data",
    "encode_callback_data",
    "handle_add_text_message",
    "handle_callback_query",
    "handle_help",
    "handle_list_command",
    "handle_start",
    "handle_status",
    "handle_torrent_file_message",
]
