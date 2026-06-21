"""Telegram command handlers."""

from __future__ import annotations

from io import BytesIO
from typing import Any

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import InlineKeyboardMarkup

from qbit_telegram_controller.application import ApplicationError, TorrentApplicationService
from qbit_telegram_controller.qbittorrent import (
    AddDownloadStatus,
    DownloadInputType,
    InvalidDownloadInput,
    NormalizedDownloadInput,
    QBittorrentError,
)
from qbit_telegram_controller.scheduler import AutoRefreshSessionManager
from qbit_telegram_controller.storage import CallbackType, RetentionPolicy

from .callback_data import (
    LIST_FILTER_ALL,
    LIST_FILTER_DOWNLOADING,
    decode_callback_data,
)
from .i18n import Locale, choose, expired_callback_message, locale_from_event
from .keyboards import (
    build_add_confirm_keyboard,
    build_add_review_keyboard,
    build_delete_confirmation_keyboard,
    build_detail_keyboard,
    build_list_keyboard,
)
from .rendering import (
    render_add_confirmation,
    render_add_result,
    render_add_review,
    render_control_error,
    render_delete_confirmation,
    render_delete_result,
    render_detail,
    render_detail_error,
    render_help,
    render_invalid_add_input,
    render_list,
    render_start,
    render_status,
)

MAX_TORRENT_FILE_BYTES = 2 * 1024 * 1024


def build_router(
    application: TorrentApplicationService,
    *,
    auto_refresh: AutoRefreshSessionManager | None = None,
) -> Router:
    router = Router(name="qbit_telegram_controller")
    refresh_sessions = auto_refresh or AutoRefreshSessionManager()

    @router.message(CommandStart())
    async def start_handler(message: Any) -> None:
        await handle_start(message)

    @router.message(Command("help"))
    async def help_handler(message: Any) -> None:
        await handle_help(message)

    @router.message(Command("status"))
    async def status_handler(message: Any) -> None:
        await handle_status(message, application=application)

    @router.message(Command("list"))
    async def list_handler(message: Any) -> None:
        await handle_list_command(message, application=application)

    @router.message(Command("downloading"))
    async def downloading_handler(message: Any) -> None:
        await handle_list_command(message, application=application, downloading_only=True)

    @router.message(F.document)
    async def document_handler(message: Any) -> None:
        await handle_torrent_file_message(message, application=application)

    @router.message(F.text)
    async def text_handler(message: Any) -> None:
        await handle_add_text_message(message, application=application)

    @router.callback_query()
    async def callback_handler(callback: Any) -> None:
        await handle_callback_query(
            callback,
            application=application,
            auto_refresh=refresh_sessions,
        )

    return router


async def handle_start(message: Any) -> None:
    await message.answer(render_start(locale=_event_locale(message)))


async def handle_help(message: Any) -> None:
    await message.answer(render_help(locale=_event_locale(message)))


async def handle_status(message: Any, *, application: TorrentApplicationService) -> None:
    user_id = int(message.from_user.id)
    status = await application.get_status(user_id=user_id)
    await message.answer(render_status(status, locale=_event_locale(message)))


async def handle_list_command(
    message: Any,
    *,
    application: TorrentApplicationService,
    downloading_only: bool = False,
) -> None:
    user_id = _event_user_id(message)
    list_filter = LIST_FILTER_DOWNLOADING if downloading_only else LIST_FILTER_ALL
    await _render_list_to_message(
        message,
        application=application,
        user_id=user_id,
        list_filter=list_filter,
        page=1,
        edit=False,
        locale=_event_locale(message),
    )


async def handle_add_text_message(
    message: Any,
    *,
    application: TorrentApplicationService,
) -> None:
    text = str(getattr(message, "text", "") or "")
    if text.strip().startswith("/"):
        return
    try:
        inputs = application.prepare_text_downloads(text)
    except InvalidDownloadInput as exc:
        await message.answer(
            render_invalid_add_input(exc.safe_message, locale=_event_locale(message))
        )
        return
    if not inputs:
        await message.answer(
            render_invalid_add_input(
                "no supported Magnet, hash, URL, or torrent file found",
                locale=_event_locale(message),
            )
        )
        return
    await _render_add_review_to_message(
        message,
        application=application,
        user_id=_event_user_id(message),
        inputs=inputs,
        edit=False,
        locale=_event_locale(message),
    )


async def handle_torrent_file_message(
    message: Any,
    *,
    application: TorrentApplicationService,
    filename: str | None = None,
    content: bytes | None = None,
) -> None:
    try:
        file_name, file_content = await _torrent_file_content(
            message,
            filename=filename,
            content=content,
        )
        item = application.prepare_torrent_file_download(
            filename=file_name,
            content=file_content,
        )
    except InvalidDownloadInput as exc:
        await message.answer(
            render_invalid_add_input(exc.safe_message, locale=_event_locale(message))
        )
        return
    await _render_add_review_to_message(
        message,
        application=application,
        user_id=_event_user_id(message),
        inputs=[item],
        edit=False,
        locale=_event_locale(message),
    )


async def handle_callback_query(
    callback: Any,
    *,
    application: TorrentApplicationService,
    auto_refresh: AutoRefreshSessionManager,
) -> None:
    locale = _event_locale(callback)
    decoded = decode_callback_data(getattr(callback, "data", None))
    if decoded is None:
        await _answer_callback(callback, expired_callback_message(locale))
        return
    if decoded.callback_type == CallbackType.PAGE:
        await handle_page_callback(
            callback,
            token=decoded.token,
            application=application,
            locale=locale,
        )
        return
    if decoded.callback_type == CallbackType.DETAIL:
        await handle_detail_callback(
            callback,
            token=decoded.token,
            application=application,
            auto_refresh=auto_refresh,
            locale=locale,
        )
        return
    if decoded.callback_type == CallbackType.REFRESH:
        await handle_refresh_callback(
            callback,
            token=decoded.token,
            application=application,
            auto_refresh=auto_refresh,
            locale=locale,
        )
        return
    if decoded.callback_type == CallbackType.AUTO_REFRESH_START:
        await handle_auto_refresh_start_callback(
            callback,
            token=decoded.token,
            application=application,
            auto_refresh=auto_refresh,
            locale=locale,
        )
        return
    if decoded.callback_type == CallbackType.AUTO_REFRESH_STOP:
        await handle_auto_refresh_stop_callback(
            callback,
            token=decoded.token,
            application=application,
            auto_refresh=auto_refresh,
            locale=locale,
        )
        return
    if decoded.callback_type == CallbackType.BACK:
        await handle_back_callback(
            callback,
            token=decoded.token,
            application=application,
            auto_refresh=auto_refresh,
            locale=locale,
        )
        return
    if decoded.callback_type == CallbackType.RETENTION_SELECT:
        await handle_retention_select_callback(
            callback,
            token=decoded.token,
            application=application,
            locale=locale,
        )
        return
    if decoded.callback_type == CallbackType.CANCEL:
        await handle_cancel_callback(
            callback,
            token=decoded.token,
            application=application,
            locale=locale,
        )
        return
    if decoded.callback_type == CallbackType.PAUSE:
        await handle_pause_callback(
            callback,
            token=decoded.token,
            application=application,
            auto_refresh=auto_refresh,
            locale=locale,
        )
        return
    if decoded.callback_type == CallbackType.RESUME:
        await handle_resume_callback(
            callback,
            token=decoded.token,
            application=application,
            auto_refresh=auto_refresh,
            locale=locale,
        )
        return
    if decoded.callback_type == CallbackType.DELETE_REQUEST:
        await handle_delete_request_callback(
            callback,
            token=decoded.token,
            application=application,
            auto_refresh=auto_refresh,
            locale=locale,
        )
        return
    if decoded.callback_type == CallbackType.DELETE_CONFIRM:
        await handle_delete_confirm_callback(
            callback,
            token=decoded.token,
            application=application,
            auto_refresh=auto_refresh,
            locale=locale,
        )
        return
    if decoded.callback_type == CallbackType.RETENTION_UPDATE:
        await handle_retention_update_callback(
            callback,
            token=decoded.token,
            application=application,
            auto_refresh=auto_refresh,
            locale=locale,
        )
        return
    await _answer_callback(
        callback,
        choose(
            locale,
            en="Action is not available on this page.",
            zh="此页面上的操作不可用。",
        ),
    )


async def handle_page_callback(
    callback: Any,
    *,
    token: str,
    application: TorrentApplicationService,
    locale: Locale,
) -> None:
    user_id = _event_user_id(callback)
    context = await _resolve_context(
        callback,
        application=application,
        user_id=user_id,
        token=token,
        callback_type=CallbackType.PAGE,
        locale=locale,
    )
    if context is None:
        return
    message = _callback_message(callback)
    if message is None:
        await _answer_callback(callback, expired_callback_message(locale))
        return
    await _render_list_to_message(
        message,
        application=application,
        user_id=user_id,
        list_filter=_context_list_filter(context),
        page=_context_page(context),
        edit=True,
        locale=locale,
    )
    await _answer_callback(callback)


async def handle_detail_callback(
    callback: Any,
    *,
    token: str,
    application: TorrentApplicationService,
    auto_refresh: AutoRefreshSessionManager,
    locale: Locale,
) -> None:
    user_id = _event_user_id(callback)
    context = await _resolve_context(
        callback,
        application=application,
        user_id=user_id,
        token=token,
        callback_type=CallbackType.DETAIL,
        locale=locale,
    )
    if context is None:
        return
    message = _callback_message(callback)
    torrent_hash = _context_hash(context)
    if message is None or torrent_hash is None:
        await _answer_callback(callback, expired_callback_message(locale))
        return
    auto_refresh.stop(user_id)
    await _render_detail_to_message(
        message,
        application=application,
        user_id=user_id,
        torrent_hash=torrent_hash,
        list_filter=_context_list_filter(context),
        page=_context_page(context),
        edit=True,
        locale=locale,
    )
    await _answer_callback(callback)


async def handle_refresh_callback(
    callback: Any,
    *,
    token: str,
    application: TorrentApplicationService,
    auto_refresh: AutoRefreshSessionManager,
    locale: Locale,
) -> None:
    user_id = _event_user_id(callback)
    context = await _resolve_context(
        callback,
        application=application,
        user_id=user_id,
        token=token,
        callback_type=CallbackType.REFRESH,
        locale=locale,
    )
    if context is None:
        return
    message = _callback_message(callback)
    if message is None:
        await _answer_callback(callback, expired_callback_message(locale))
        return
    if context.get("target") == "DETAIL":
        torrent_hash = _context_hash(context)
        if torrent_hash is None:
            await _answer_callback(callback, expired_callback_message(locale))
            return
        await _render_detail_to_message(
            message,
            application=application,
            user_id=user_id,
            torrent_hash=torrent_hash,
            list_filter=_context_list_filter(context),
            page=_context_page(context),
            edit=True,
            auto_refresh_active=auto_refresh.is_active(user_id),
            locale=locale,
        )
    else:
        auto_refresh.stop(user_id)
        await _render_list_to_message(
            message,
            application=application,
            user_id=user_id,
            list_filter=_context_list_filter(context),
            page=_context_page(context),
            edit=True,
            locale=locale,
        )
    await _answer_callback(callback)


async def handle_auto_refresh_start_callback(
    callback: Any,
    *,
    token: str,
    application: TorrentApplicationService,
    auto_refresh: AutoRefreshSessionManager,
    locale: Locale,
) -> None:
    user_id = _event_user_id(callback)
    context = await _resolve_context(
        callback,
        application=application,
        user_id=user_id,
        token=token,
        callback_type=CallbackType.AUTO_REFRESH_START,
        locale=locale,
    )
    message = _callback_message(callback)
    torrent_hash = _context_hash(context) if context is not None else None
    if context is None or message is None or torrent_hash is None:
        await _answer_callback(callback, expired_callback_message(locale))
        return

    async def refresh_once() -> None:
        await _render_detail_to_message(
            message,
            application=application,
            user_id=user_id,
            torrent_hash=torrent_hash,
            list_filter=_context_list_filter(context),
            page=_context_page(context),
            edit=True,
            auto_refresh_active=True,
            locale=locale,
        )

    await refresh_once()
    auto_refresh.start(user_id, refresh_once)
    await _answer_callback(
        callback,
        choose(locale, en="Auto refresh started.", zh="已开启自动刷新。"),
    )


async def handle_auto_refresh_stop_callback(
    callback: Any,
    *,
    token: str,
    application: TorrentApplicationService,
    auto_refresh: AutoRefreshSessionManager,
    locale: Locale,
) -> None:
    user_id = _event_user_id(callback)
    auto_refresh.stop(user_id)
    context = await _resolve_context(
        callback,
        application=application,
        user_id=user_id,
        token=token,
        callback_type=CallbackType.AUTO_REFRESH_STOP,
        locale=locale,
    )
    message = _callback_message(callback)
    torrent_hash = _context_hash(context) if context is not None else None
    if context is None or message is None or torrent_hash is None:
        await _answer_callback(callback, expired_callback_message(locale))
        return
    await _render_detail_to_message(
        message,
        application=application,
        user_id=user_id,
        torrent_hash=torrent_hash,
        list_filter=_context_list_filter(context),
        page=_context_page(context),
        edit=True,
        locale=locale,
    )
    await _answer_callback(
        callback,
        choose(locale, en="Auto refresh stopped.", zh="已停止自动刷新。"),
    )


async def handle_back_callback(
    callback: Any,
    *,
    token: str,
    application: TorrentApplicationService,
    auto_refresh: AutoRefreshSessionManager,
    locale: Locale,
) -> None:
    user_id = _event_user_id(callback)
    auto_refresh.stop(user_id)
    context = await _resolve_context(
        callback,
        application=application,
        user_id=user_id,
        token=token,
        callback_type=CallbackType.BACK,
        locale=locale,
    )
    if context is None:
        return
    message = _callback_message(callback)
    if message is None:
        await _answer_callback(callback, expired_callback_message(locale))
        return
    await _render_list_to_message(
        message,
        application=application,
        user_id=user_id,
        list_filter=_context_list_filter(context),
        page=_context_page(context),
        edit=True,
        locale=locale,
    )
    await _answer_callback(callback)


async def handle_retention_select_callback(
    callback: Any,
    *,
    token: str,
    application: TorrentApplicationService,
    locale: Locale,
) -> None:
    user_id = _event_user_id(callback)
    context = await _resolve_context(
        callback,
        application=application,
        user_id=user_id,
        token=token,
        callback_type=CallbackType.RETENTION_SELECT,
        locale=locale,
    )
    message = _callback_message(callback)
    if context is None or message is None:
        await _answer_callback(callback, expired_callback_message(locale))
        return
    try:
        inputs = application.unpack_download_inputs(context.get("inputs"))
        retention_policy = _context_retention_policy(context)
    except ApplicationError:
        await _answer_callback(callback, expired_callback_message(locale))
        return
    if retention_policy is None:
        await _answer_callback(callback, expired_callback_message(locale))
        return
    if context.get("stage") == "POLICY_SELECTED":
        keyboard = await build_add_confirm_keyboard(
            application=application,
            user_id=user_id,
            inputs=inputs,
            retention_policy=retention_policy,
            locale=locale,
        )
        await _edit_or_answer(
            message,
            render_add_confirmation(
                inputs,
                retention_policy=retention_policy,
                locale=locale,
            ),
            reply_markup=keyboard,
        )
        await _answer_callback(callback)
        return
    if context.get("stage") == "CONFIRM":
        result = await application.add_downloads(
            user_id=user_id,
            inputs=inputs,
            retention_policy=retention_policy,
        )
        detail_hash = _single_added_detail_hash(result, inputs)
        if detail_hash is not None:
            await _render_detail_to_message(
                message,
                application=application,
                user_id=user_id,
                torrent_hash=detail_hash,
                list_filter=LIST_FILTER_ALL,
                page=1,
                edit=True,
                locale=locale,
            )
            await _answer_callback(
                callback,
                choose(locale, en="Add submitted. Opened detail.", zh="已提交添加，已打开详情。"),
            )
            return
        await _edit_or_answer(message, render_add_result(result, locale=locale))
        await _answer_callback(
            callback,
            choose(locale, en="Add submitted.", zh="已提交添加。"),
        )
        return
    await _answer_callback(callback, expired_callback_message(locale))


async def handle_cancel_callback(
    callback: Any,
    *,
    token: str,
    application: TorrentApplicationService,
    locale: Locale,
) -> None:
    user_id = _event_user_id(callback)
    context = await _resolve_context(
        callback,
        application=application,
        user_id=user_id,
        token=token,
        callback_type=CallbackType.CANCEL,
        locale=locale,
    )
    message = _callback_message(callback)
    if context is None or message is None:
        await _answer_callback(callback, expired_callback_message(locale))
        return
    await _edit_or_answer(message, choose(locale, en="Cancelled.", zh="已取消。"))
    await _answer_callback(callback)


async def handle_pause_callback(
    callback: Any,
    *,
    token: str,
    application: TorrentApplicationService,
    auto_refresh: AutoRefreshSessionManager,
    locale: Locale,
) -> None:
    await _handle_pause_resume_callback(
        callback,
        token=token,
        application=application,
        auto_refresh=auto_refresh,
        callback_type=CallbackType.PAUSE,
        operation="pause",
        locale=locale,
    )


async def handle_resume_callback(
    callback: Any,
    *,
    token: str,
    application: TorrentApplicationService,
    auto_refresh: AutoRefreshSessionManager,
    locale: Locale,
) -> None:
    await _handle_pause_resume_callback(
        callback,
        token=token,
        application=application,
        auto_refresh=auto_refresh,
        callback_type=CallbackType.RESUME,
        operation="resume",
        locale=locale,
    )


async def handle_delete_request_callback(
    callback: Any,
    *,
    token: str,
    application: TorrentApplicationService,
    auto_refresh: AutoRefreshSessionManager,
    locale: Locale,
) -> None:
    user_id = _event_user_id(callback)
    auto_refresh.stop(user_id)
    resolved = await _resolve_detail_action(
        callback,
        application=application,
        user_id=user_id,
        token=token,
        callback_type=CallbackType.DELETE_REQUEST,
        locale=locale,
    )
    if resolved is None:
        return
    context, message, torrent_hash = resolved
    try:
        detail = await application.get_detail(user_id=user_id, torrent_hash=torrent_hash)
        confirmation = await application.request_delete_confirmation(
            user_id=user_id,
            torrent_hash=torrent_hash,
        )
    except QBittorrentError as exc:
        await _edit_or_answer(message, render_control_error(exc.safe_message, locale=locale))
        await _answer_callback(callback)
        return
    keyboard = await build_delete_confirmation_keyboard(
        application=application,
        user_id=user_id,
        confirm_token=confirmation.token,
        torrent_hash=torrent_hash,
        list_filter=_context_list_filter(context),
        page=_context_page(context),
        locale=locale,
    )
    await _edit_or_answer(
        message,
        render_delete_confirmation(detail, confirmation, locale=locale),
        reply_markup=keyboard,
    )
    await _answer_callback(callback)


async def handle_delete_confirm_callback(
    callback: Any,
    *,
    token: str,
    application: TorrentApplicationService,
    auto_refresh: AutoRefreshSessionManager,
    locale: Locale,
) -> None:
    user_id = _event_user_id(callback)
    auto_refresh.stop(user_id)
    result = await application.confirm_delete(user_id=user_id, token=token)
    if result.operation_result == "EXPIRED":
        await _answer_callback(callback, expired_callback_message(locale))
        return
    message = _callback_message(callback)
    if message is None:
        await _answer_callback(callback, expired_callback_message(locale))
        return
    await _edit_or_answer(message, render_delete_result(result, locale=locale))
    await _answer_callback(callback, choose(locale, en="Deleted.", zh="已删除。"))


async def handle_retention_update_callback(
    callback: Any,
    *,
    token: str,
    application: TorrentApplicationService,
    auto_refresh: AutoRefreshSessionManager,
    locale: Locale,
) -> None:
    user_id = _event_user_id(callback)
    auto_refresh.stop(user_id)
    resolved = await _resolve_detail_action(
        callback,
        application=application,
        user_id=user_id,
        token=token,
        callback_type=CallbackType.RETENTION_UPDATE,
        locale=locale,
    )
    if resolved is None:
        return
    context, message, torrent_hash = resolved
    retention_policy = _context_retention_policy(context)
    if retention_policy is None:
        await _answer_callback(callback, expired_callback_message(locale))
        return
    try:
        detail = await application.update_retention_policy(
            user_id=user_id,
            torrent_hash=torrent_hash,
            retention_policy=retention_policy,
        )
    except (ApplicationError, QBittorrentError) as exc:
        message_text = getattr(exc, "safe_message", str(exc))
        await _edit_or_answer(message, render_control_error(message_text, locale=locale))
        await _answer_callback(callback)
        return
    keyboard = await build_detail_keyboard(
        application=application,
        user_id=user_id,
        detail=detail,
        list_filter=_context_list_filter(context),
        page=_context_page(context),
        locale=locale,
    )
    await _edit_or_answer(
        message,
        render_detail(detail, locale=locale),
        reply_markup=keyboard,
    )
    await _answer_callback(
        callback,
        choose(locale, en="Retention updated.", zh="保留策略已更新。"),
    )


async def _handle_pause_resume_callback(
    callback: Any,
    *,
    token: str,
    application: TorrentApplicationService,
    auto_refresh: AutoRefreshSessionManager,
    callback_type: CallbackType,
    operation: str,
    locale: Locale,
) -> None:
    user_id = _event_user_id(callback)
    auto_refresh.stop(user_id)
    resolved = await _resolve_detail_action(
        callback,
        application=application,
        user_id=user_id,
        token=token,
        callback_type=callback_type,
        locale=locale,
    )
    if resolved is None:
        return
    context, message, torrent_hash = resolved
    try:
        if operation == "pause":
            await application.pause_torrent(user_id=user_id, torrent_hash=torrent_hash)
            answer = choose(locale, en="Paused.", zh="已暂停。")
        else:
            await application.resume_torrent(user_id=user_id, torrent_hash=torrent_hash)
            answer = choose(locale, en="Resumed.", zh="已继续。")
    except QBittorrentError as exc:
        await _edit_or_answer(message, render_control_error(exc.safe_message, locale=locale))
        await _answer_callback(callback)
        return
    await _render_detail_to_message(
        message,
        application=application,
        user_id=user_id,
        torrent_hash=torrent_hash,
        list_filter=_context_list_filter(context),
        page=_context_page(context),
        edit=True,
        locale=locale,
    )
    await _answer_callback(callback, answer)


async def _resolve_detail_action(
    callback: Any,
    *,
    application: TorrentApplicationService,
    user_id: int,
    token: str,
    callback_type: CallbackType,
    locale: Locale,
) -> tuple[dict[str, Any], Any, str] | None:
    context = await _resolve_context(
        callback,
        application=application,
        user_id=user_id,
        token=token,
        callback_type=callback_type,
        locale=locale,
    )
    message = _callback_message(callback)
    torrent_hash = _context_hash(context)
    if context is None or message is None or torrent_hash is None:
        await _answer_callback(callback, expired_callback_message(locale))
        return None
    return context, message, torrent_hash


async def _render_add_review_to_message(
    message: Any,
    *,
    application: TorrentApplicationService,
    user_id: int,
    inputs: list[NormalizedDownloadInput],
    edit: bool,
    locale: Locale,
) -> None:
    keyboard = await build_add_review_keyboard(
        application=application,
        user_id=user_id,
        inputs=inputs,
        locale=locale,
    )
    text = render_add_review(inputs, locale=locale)
    if edit:
        await _edit_or_answer(message, text, reply_markup=keyboard)
        return
    await _answer_message(message, text, reply_markup=keyboard)


async def _render_list_to_message(
    message: Any,
    *,
    application: TorrentApplicationService,
    user_id: int,
    list_filter: str,
    page: int,
    edit: bool,
    locale: Locale,
) -> None:
    view = await application.list_torrents(
        user_id=user_id,
        page=page,
        downloading_only=list_filter == LIST_FILTER_DOWNLOADING,
    )
    keyboard = await build_list_keyboard(
        application=application,
        user_id=user_id,
        view=view,
        list_filter=list_filter,
        locale=locale,
    )
    text = render_list(view, list_filter=list_filter, locale=locale)
    if edit:
        await _edit_or_answer(message, text, reply_markup=keyboard)
        return
    await _answer_message(message, text, reply_markup=keyboard)


async def _render_detail_to_message(
    message: Any,
    *,
    application: TorrentApplicationService,
    user_id: int,
    torrent_hash: str,
    list_filter: str,
    page: int,
    edit: bool,
    auto_refresh_active: bool = False,
    locale: Locale = "en",
) -> None:
    try:
        detail = await application.get_detail(user_id=user_id, torrent_hash=torrent_hash)
    except QBittorrentError as exc:
        text = render_detail_error(torrent_hash, exc.safe_message, locale=locale)
        keyboard = None
    else:
        text = render_detail(
            detail,
            auto_refresh_active=auto_refresh_active,
            locale=locale,
        )
        keyboard = await build_detail_keyboard(
            application=application,
            user_id=user_id,
            detail=detail,
            list_filter=list_filter,
            page=page,
            auto_refresh_active=auto_refresh_active,
            locale=locale,
        )
    if edit:
        await _edit_or_answer(message, text, reply_markup=keyboard)
        return
    await _answer_message(message, text, reply_markup=keyboard)


async def _resolve_context(
    callback: Any,
    *,
    application: TorrentApplicationService,
    user_id: int,
    token: str,
    callback_type: CallbackType,
    locale: Locale,
) -> dict[str, Any] | None:
    context = await application.resolve_callback_token(
        user_id=user_id,
        token=token,
        callback_type=callback_type,
    )
    if context is None:
        await _answer_callback(callback, expired_callback_message(locale))
        return None
    return context


def _event_user_id(event: Any) -> int:
    user = getattr(event, "from_user", None)
    if user is None:
        raise ValueError("telegram event is missing from_user")
    return int(user.id)


def _event_locale(event: Any) -> Locale:
    return locale_from_event(event)


def _single_added_detail_hash(
    result: Any,
    inputs: list[NormalizedDownloadInput],
) -> str | None:
    if len(result.items) != 1 or len(inputs) != 1:
        return None
    if inputs[0].source_type != DownloadInputType.MAGNET:
        return None
    item = result.items[0]
    if item.torrent_hash is None:
        return None
    if item.status not in {
        AddDownloadStatus.ADDED.value,
        AddDownloadStatus.DUPLICATE.value,
    }:
        return None
    return str(item.torrent_hash)


def _callback_message(callback: Any) -> Any | None:
    return getattr(callback, "message", None)


def _context_list_filter(context: dict[str, Any]) -> str:
    value = context.get("list_filter")
    if value == LIST_FILTER_DOWNLOADING:
        return LIST_FILTER_DOWNLOADING
    return LIST_FILTER_ALL


def _context_page(context: dict[str, Any]) -> int:
    value = context.get("page")
    if isinstance(value, int):
        return max(1, value)
    return 1


def _context_hash(context: dict[str, Any] | None) -> str | None:
    if context is None:
        return None
    value = context.get("torrent_hash")
    if not isinstance(value, str):
        return None
    return value.lower()


def _context_retention_policy(context: dict[str, Any]) -> RetentionPolicy | None:
    value = context.get("retention_policy")
    if not isinstance(value, str):
        return None
    try:
        return RetentionPolicy(value)
    except ValueError:
        return None


async def _torrent_file_content(
    message: Any,
    *,
    filename: str | None,
    content: bytes | None,
) -> tuple[str, bytes]:
    if filename is not None and content is not None:
        _validate_torrent_file_size(len(content))
        return filename, content

    document = getattr(message, "document", None)
    if document is None:
        raise InvalidDownloadInput("message does not contain a torrent file")
    file_name = str(getattr(document, "file_name", "") or "")
    file_size = getattr(document, "file_size", None)
    if isinstance(file_size, int):
        _validate_torrent_file_size(file_size)
    bot = getattr(message, "bot", None)
    if bot is None:
        raise InvalidDownloadInput("telegram bot file client is unavailable")
    file_info = await bot.get_file(document.file_id)
    destination = BytesIO()
    await bot.download_file(file_info.file_path, destination=destination)
    file_content = destination.getvalue()
    _validate_torrent_file_size(len(file_content))
    return file_name, file_content


def _validate_torrent_file_size(size: int) -> None:
    if size > MAX_TORRENT_FILE_BYTES:
        raise InvalidDownloadInput("torrent file exceeds 2 MiB limit")


async def _answer_message(
    message: Any,
    text: str,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    await message.answer(text, reply_markup=reply_markup)


async def _edit_or_answer(
    message: Any,
    text: str,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    edit_text = getattr(message, "edit_text", None)
    if callable(edit_text):
        try:
            await edit_text(text, reply_markup=reply_markup)
            return
        except TelegramBadRequest:
            edit_text = None
    answer = getattr(message, "answer", None)
    if callable(answer):
        await answer(text, reply_markup=reply_markup)


async def _answer_callback(callback: Any, text: str | None = None) -> None:
    answer = getattr(callback, "answer", None)
    if not callable(answer):
        return
    if text is None:
        await answer()
        return
    await answer(text)
