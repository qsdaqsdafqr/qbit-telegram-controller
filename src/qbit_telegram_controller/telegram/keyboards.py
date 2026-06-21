"""Inline keyboard builders for Telegram pages."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from qbit_telegram_controller.application import TorrentApplicationService
from qbit_telegram_controller.qbittorrent import NormalizedDownloadInput
from qbit_telegram_controller.rendering import TorrentDetailView, TorrentListView
from qbit_telegram_controller.storage import CallbackType, RetentionPolicy

from .callback_data import (
    LIST_FILTER_ALL,
    encode_callback_data,
)
from .i18n import Locale, choose


async def build_list_keyboard(
    *,
    application: TorrentApplicationService,
    user_id: int,
    view: TorrentListView,
    list_filter: str,
    locale: Locale = "en",
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for item in view.items:
        token = await application.create_callback_token(
            user_id=user_id,
            callback_type=CallbackType.DETAIL,
            context={
                "torrent_hash": item.torrent_hash,
                "list_filter": list_filter,
                "page": view.page,
            },
            torrent_hash=item.torrent_hash,
        )
        rows.append(
            [
                InlineKeyboardButton(
                    text=_button_text(item.name),
                    callback_data=encode_callback_data(CallbackType.DETAIL, token),
                )
            ]
        )

    page_buttons: list[InlineKeyboardButton] = []
    if view.page > 1:
        page_buttons.append(
            await _callback_button(
                application=application,
                user_id=user_id,
                callback_type=CallbackType.PAGE,
                text=choose(locale, en="Prev", zh="上一页"),
                context={"list_filter": list_filter, "page": view.page - 1},
            )
        )
    if view.page < view.total_pages:
        page_buttons.append(
            await _callback_button(
                application=application,
                user_id=user_id,
                callback_type=CallbackType.PAGE,
                text=choose(locale, en="Next", zh="下一页"),
                context={"list_filter": list_filter, "page": view.page + 1},
            )
        )
    if page_buttons:
        rows.append(page_buttons)

    rows.append(
        [
            await _callback_button(
                application=application,
                user_id=user_id,
                callback_type=CallbackType.REFRESH,
                text=choose(locale, en="Refresh", zh="刷新"),
                context={
                    "target": "LIST",
                    "list_filter": list_filter,
                    "page": view.page,
                },
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def build_detail_keyboard(
    *,
    application: TorrentApplicationService,
    user_id: int,
    detail: TorrentDetailView,
    list_filter: str = LIST_FILTER_ALL,
    page: int = 1,
    auto_refresh_active: bool = False,
    locale: Locale = "en",
) -> InlineKeyboardMarkup:
    context = {
        "torrent_hash": detail.torrent_hash,
        "list_filter": list_filter,
        "page": page,
    }
    rows = [
        [
            await _callback_button(
                application=application,
                user_id=user_id,
                callback_type=CallbackType.REFRESH,
                text=choose(locale, en="Refresh", zh="刷新"),
                context={"target": "DETAIL", **context},
                torrent_hash=detail.torrent_hash,
                torrent_instance_id=detail.instance_id,
            )
        ],
        [
            await _callback_button(
                application=application,
                user_id=user_id,
                callback_type=(
                    CallbackType.AUTO_REFRESH_STOP
                    if auto_refresh_active
                    else CallbackType.AUTO_REFRESH_START
                ),
                text=(
                    choose(locale, en="Stop auto", zh="停止自动刷新")
                    if auto_refresh_active
                    else choose(locale, en="Auto refresh", zh="自动刷新")
                ),
                context=context,
                torrent_hash=detail.torrent_hash,
                torrent_instance_id=detail.instance_id,
            )
        ],
        [
            await _callback_button(
                application=application,
                user_id=user_id,
                callback_type=CallbackType.PAUSE,
                text=choose(locale, en="Pause", zh="暂停"),
                context=context,
                torrent_hash=detail.torrent_hash,
                torrent_instance_id=detail.instance_id,
            ),
            await _callback_button(
                application=application,
                user_id=user_id,
                callback_type=CallbackType.RESUME,
                text=choose(locale, en="Resume", zh="继续"),
                context=context,
                torrent_hash=detail.torrent_hash,
                torrent_instance_id=detail.instance_id,
            ),
        ],
        *(
            [
                [
                    await _callback_button(
                        application=application,
                        user_id=user_id,
                        callback_type=CallbackType.RETENTION_UPDATE,
                        text=choose(locale, en="Keep forever", zh="永久保留"),
                        context={
                            **context,
                            "retention_policy": RetentionPolicy.KEEP_FOREVER.value,
                        },
                        torrent_hash=detail.torrent_hash,
                        torrent_instance_id=detail.instance_id,
                    ),
                    await _callback_button(
                        application=application,
                        user_id=user_id,
                        callback_type=CallbackType.RETENTION_UPDATE,
                        text=choose(locale, en="Delete after 14 days", zh="14 天后删除"),
                        context={
                            **context,
                            "retention_policy": (
                                RetentionPolicy.DELETE_14_DAYS_AFTER_COMPLETION.value
                            ),
                        },
                        torrent_hash=detail.torrent_hash,
                        torrent_instance_id=detail.instance_id,
                    ),
                ]
            ]
            if detail.is_managed
            else []
        ),
        [
            await _callback_button(
                application=application,
                user_id=user_id,
                callback_type=CallbackType.DELETE_REQUEST,
                text=choose(locale, en="Delete task", zh="删除任务"),
                context=context,
                torrent_hash=detail.torrent_hash,
                torrent_instance_id=detail.instance_id,
            )
        ],
        [
            await _callback_button(
                application=application,
                user_id=user_id,
                callback_type=CallbackType.BACK,
                text=choose(locale, en="Back", zh="返回"),
                context={"list_filter": list_filter, "page": page},
            )
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def build_delete_confirmation_keyboard(
    *,
    application: TorrentApplicationService,
    user_id: int,
    confirm_token: str,
    torrent_hash: str,
    list_filter: str,
    page: int,
    locale: Locale = "en",
) -> InlineKeyboardMarkup:
    cancel = await _callback_button(
        application=application,
        user_id=user_id,
        callback_type=CallbackType.CANCEL,
        text=choose(locale, en="Cancel", zh="取消"),
        context={
            "target": "DELETE",
            "torrent_hash": torrent_hash,
            "list_filter": list_filter,
            "page": page,
        },
        torrent_hash=torrent_hash,
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=choose(locale, en="Confirm delete files", zh="确认删除文件"),
                    callback_data=encode_callback_data(
                        CallbackType.DELETE_CONFIRM,
                        confirm_token,
                    ),
                )
            ],
            [cancel],
        ]
    )


async def build_add_review_keyboard(
    *,
    application: TorrentApplicationService,
    user_id: int,
    inputs: list[NormalizedDownloadInput],
    locale: Locale = "en",
) -> InlineKeyboardMarkup:
    packed_inputs = application.pack_download_inputs(inputs)
    rows = [
        [
            await _callback_button(
                application=application,
                user_id=user_id,
                callback_type=CallbackType.RETENTION_SELECT,
                text=choose(locale, en="Keep forever", zh="永久保留"),
                context={
                    "stage": "POLICY_SELECTED",
                    "retention_policy": RetentionPolicy.KEEP_FOREVER.value,
                    "inputs": packed_inputs,
                },
            )
        ],
        [
            await _callback_button(
                application=application,
                user_id=user_id,
                callback_type=CallbackType.RETENTION_SELECT,
                text=choose(locale, en="Delete after 14 days", zh="14 天后删除"),
                context={
                    "stage": "POLICY_SELECTED",
                    "retention_policy": RetentionPolicy.DELETE_14_DAYS_AFTER_COMPLETION.value,
                    "inputs": packed_inputs,
                },
            )
        ],
        [
            await _callback_button(
                application=application,
                user_id=user_id,
                callback_type=CallbackType.CANCEL,
                text=choose(locale, en="Cancel", zh="取消"),
                context={"target": "ADD"},
            )
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def build_add_confirm_keyboard(
    *,
    application: TorrentApplicationService,
    user_id: int,
    inputs: list[NormalizedDownloadInput],
    retention_policy: RetentionPolicy,
    locale: Locale = "en",
) -> InlineKeyboardMarkup:
    packed_inputs = application.pack_download_inputs(inputs)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                await _callback_button(
                    application=application,
                    user_id=user_id,
                    callback_type=CallbackType.RETENTION_SELECT,
                    text=choose(locale, en="Confirm add", zh="确认添加"),
                    context={
                        "stage": "CONFIRM",
                        "retention_policy": retention_policy.value,
                        "inputs": packed_inputs,
                    },
                )
            ],
            [
                await _callback_button(
                    application=application,
                    user_id=user_id,
                    callback_type=CallbackType.CANCEL,
                    text=choose(locale, en="Cancel", zh="取消"),
                    context={"target": "ADD"},
                )
            ],
        ]
    )


async def _callback_button(
    *,
    application: TorrentApplicationService,
    user_id: int,
    callback_type: CallbackType,
    text: str,
    context: dict[str, object],
    torrent_hash: str | None = None,
    torrent_instance_id: int | None = None,
) -> InlineKeyboardButton:
    token = await application.create_callback_token(
        user_id=user_id,
        callback_type=callback_type,
        context=context,
        torrent_hash=torrent_hash,
        torrent_instance_id=torrent_instance_id,
    )
    return InlineKeyboardButton(
        text=text,
        callback_data=encode_callback_data(callback_type, token),
    )


def _button_text(value: str) -> str:
    text = value.strip() or "Unnamed torrent"
    if len(text) <= 48:
        return text
    return f"{text[:45]}..."
