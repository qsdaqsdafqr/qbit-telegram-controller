"""Text rendering for basic Telegram command responses."""

from __future__ import annotations

from datetime import datetime

from qbit_telegram_controller.application import DeleteConfirmation, DeleteResult
from qbit_telegram_controller.qbittorrent import NormalizedDownloadInput
from qbit_telegram_controller.rendering import (
    AddResultView,
    StatusView,
    TorrentDetailView,
    TorrentListView,
)
from qbit_telegram_controller.storage import RetentionPolicy

from .callback_data import LIST_FILTER_DOWNLOADING
from .i18n import Locale, choose


def render_start(*, locale: Locale = "en") -> str:
    return choose(
        locale,
        en=(
            "qBittorrent controller 🧭\n"
            "Use /status, /list, or /downloading.\n"
            "Send a magnet link to add a task."
        ),
        zh=(
            "qBittorrent 控制器 🧭\n"
            "可使用 /status、/list、/downloading。\n"
            "发送磁力链接即可添加任务。"
        ),
    )


def render_help(*, locale: Locale = "en") -> str:
    return choose(
        locale,
        en=(
            "Commands:\n"
            "/status - show qBittorrent status\n"
            "/list - show all torrents\n"
            "/downloading - show downloading torrents\n"
            "Send a magnet link, torrent URL, hash, or .torrent file to add it."
        ),
        zh=(
            "命令：\n"
            "/status - 查看 qBittorrent 状态\n"
            "/list - 查看全部种子\n"
            "/downloading - 查看下载中任务\n"
            "发送磁力链接、种子 URL、哈希或 .torrent 文件即可添加。"
        ),
    )


def render_status(view: StatusView, *, locale: Locale = "en") -> str:
    online = _online_label(view.online, locale=locale)
    version = view.version or _unknown(locale)
    free_space = _format_bytes(view.free_space_bytes)
    dht_nodes = _unknown(locale) if view.dht_nodes is None else str(view.dht_nodes)
    if locale == "zh":
        return (
            f"qBittorrent：{online}\n"
            f"版本：{version}\n"
            f"总数：{view.total_torrents}\n"
            f"下载中：{view.downloading_count}\n"
            f"做种：{view.seeding_count}\n"
            f"暂停：{view.paused_count}\n"
            f"错误：{view.error_count}\n"
            f"下载：{_format_bytes(view.download_speed_bps)}/s\n"
            f"上传：{_format_bytes(view.upload_speed_bps)}/s\n"
            f"剩余空间：{free_space}\n"
            f"DHT 节点：{dht_nodes}"
        )
    return (
        f"qBittorrent: {online}\n"
        f"Version: {version}\n"
        f"Total: {view.total_torrents}\n"
        f"Downloading: {view.downloading_count}\n"
        f"Seeding: {view.seeding_count}\n"
        f"Paused: {view.paused_count}\n"
        f"Errors: {view.error_count}\n"
        f"Download: {_format_bytes(view.download_speed_bps)}/s\n"
        f"Upload: {_format_bytes(view.upload_speed_bps)}/s\n"
        f"Free space: {free_space}\n"
        f"DHT nodes: {dht_nodes}"
    )


def render_list(
    view: TorrentListView,
    *,
    list_filter: str,
    locale: Locale = "en",
) -> str:
    if locale == "zh":
        title = "下载中任务 ⬇️" if list_filter == LIST_FILTER_DOWNLOADING else "全部种子 📋"
        total_line = f"第 {view.page}/{view.total_pages} 页 - 共 {view.total_items} 个"
    else:
        title = (
            "Downloading torrents ⬇️"
            if list_filter == LIST_FILTER_DOWNLOADING
            else "All torrents 📋"
        )
        total_line = f"Page {view.page}/{view.total_pages} - {view.total_items} total"
    lines = [title, total_line]
    if not view.items:
        lines.append(choose(locale, en="No torrents found.", zh="没有找到种子。"))
        return "\n".join(lines)

    offset = (view.page - 1) * view.page_size
    for index, item in enumerate(view.items, start=offset + 1):
        managed = _managed_label(item.is_managed, locale=locale)
        lines.extend(
            [
                f"{index}. {_state_icon(item.state)} {item.name}",
                (
                    f"   {_format_progress(item.progress)} | "
                    f"{_state_label(item.state, locale=locale)} | "
                    f"DL {_format_bytes(item.download_speed_bps)}/s | "
                    f"UL {_format_bytes(item.upload_speed_bps)}/s | "
                    f"ETA {_format_eta(item.eta_seconds, locale=locale)} | {managed}"
                ),
            ]
        )
    return "\n".join(lines)


def render_detail(
    view: TorrentDetailView,
    *,
    auto_refresh_active: bool = False,
    locale: Locale = "en",
) -> str:
    auto_refresh = choose(locale, en="active", zh="开启") if auto_refresh_active else choose(
        locale, en="off", zh="关闭"
    )
    managed = _yes_no(view.is_managed, locale=locale)
    if locale == "zh":
        return "\n".join(
            [
                f"名称：{view.name}",
                f"Hash：{_short_hash(view.torrent_hash)}",
                f"状态：{_state_label(view.state, locale=locale)} {_state_icon(view.state)}",
                f"进度：{_format_progress(view.progress)}",
                f"大小：{_format_bytes(view.total_size_bytes)}",
                f"已下载：{_format_bytes(view.downloaded_bytes)}",
                f"已上传：{_format_bytes(view.uploaded_bytes)}",
                f"下载：{_format_bytes(view.download_speed_bps)}/s",
                f"上传：{_format_bytes(view.upload_speed_bps)}/s",
                f"ETA：{_format_eta(view.eta_seconds, locale=locale)}",
                f"分享率：{_format_float(view.ratio, locale=locale)}",
                f"Peer/Seed：{_format_optional_int(view.peers, locale=locale)}/"
                f"{_format_optional_int(view.seeds, locale=locale)}",
                f"分类：{_format_optional(view.category, locale=locale)}",
                f"标签：{_format_tags(view.tags, locale=locale)}",
                f"保存路径：{_format_optional(view.save_path, locale=locale)}",
                f"添加时间：{_format_datetime(view.added_at, locale=locale)}",
                f"完成时间：{_format_datetime(view.completed_at, locale=locale)}",
                f"保留策略：{_format_retention_policy(view.retention_policy, locale=locale)}",
                f"计划删除：{_format_optional(view.scheduled_delete_at, locale=locale)}",
                f"Bot 管理：{managed}",
                f"自动管理：{_format_bool(view.automatic_management, locale=locale)}",
                f"上传限速：{_format_bytes(view.upload_limit_bps)}/s",
                f"自动刷新：{auto_refresh}",
            ]
        )
    return "\n".join(
        [
            f"Name: {view.name}",
            f"Hash: {_short_hash(view.torrent_hash)}",
            f"State: {view.state} {_state_icon(view.state)}",
            f"Progress: {_format_progress(view.progress)}",
            f"Size: {_format_bytes(view.total_size_bytes)}",
            f"Downloaded: {_format_bytes(view.downloaded_bytes)}",
            f"Uploaded: {_format_bytes(view.uploaded_bytes)}",
            f"Download: {_format_bytes(view.download_speed_bps)}/s",
            f"Upload: {_format_bytes(view.upload_speed_bps)}/s",
            f"ETA: {_format_eta(view.eta_seconds, locale=locale)}",
            f"Ratio: {_format_float(view.ratio, locale=locale)}",
            f"Peers/Seeds: {_format_optional_int(view.peers, locale=locale)}/"
            f"{_format_optional_int(view.seeds, locale=locale)}",
            f"Category: {_format_optional(view.category, locale=locale)}",
            f"Tags: {_format_tags(view.tags, locale=locale)}",
            f"Save path: {_format_optional(view.save_path, locale=locale)}",
            f"Added: {_format_datetime(view.added_at, locale=locale)}",
            f"Completed: {_format_datetime(view.completed_at, locale=locale)}",
            f"Retention: {_format_retention_policy(view.retention_policy, locale=locale)}",
            f"Scheduled delete: {_format_optional(view.scheduled_delete_at, locale=locale)}",
            f"Managed by bot: {managed}",
            f"Auto management: {_format_bool(view.automatic_management, locale=locale)}",
            f"Upload limit: {_format_bytes(view.upload_limit_bps)}/s",
            f"Auto refresh: {auto_refresh}",
        ]
    )


def render_detail_error(torrent_hash: str, message: str, *, locale: Locale = "en") -> str:
    return choose(
        locale,
        en="\n".join(
            [
                f"Hash: {_short_hash(torrent_hash)}",
                "Torrent detail unavailable.",
                f"Reason: {message}",
            ]
        ),
        zh="\n".join(
            [
                f"Hash：{_short_hash(torrent_hash)}",
                "无法获取种子详情。",
                f"原因：{message}",
            ]
        ),
    )


def render_add_review(inputs: list[NormalizedDownloadInput], *, locale: Locale = "en") -> str:
    lines = (
        ["已识别下载 🧲", "请选择保留策略后再添加。"]
        if locale == "zh"
        else ["Recognized downloads 🧲", "Select one retention policy before adding."]
    )
    for index, item in enumerate(inputs, start=1):
        hybrid = choose(locale, en=" hybrid", zh="（混合）") if item.is_hybrid else ""
        source_type = _source_type_label(item.source_type.value, locale=locale)
        lines.append(f"{index}. {source_type}{hybrid} - {item.display_label}")
    return "\n".join(lines)


def render_add_confirmation(
    inputs: list[NormalizedDownloadInput],
    *,
    retention_policy: RetentionPolicy,
    locale: Locale = "en",
) -> str:
    return choose(
        locale,
        en="\n".join(
            [
                f"Ready to add {len(inputs)} download(s).",
                f"Retention: {_format_retention_policy(retention_policy.value, locale=locale)}",
                "Confirm to submit these downloads to qBittorrent.",
            ]
        ),
        zh="\n".join(
            [
                f"准备添加 {len(inputs)} 个下载。",
                f"保留策略：{_format_retention_policy(retention_policy.value, locale=locale)}",
                "确认后会提交到 qBittorrent。",
            ]
        ),
    )


def render_add_result(view: AddResultView, *, locale: Locale = "en") -> str:
    lines = [
        choose(locale, en="Add result", zh="添加结果"),
        (
            f"{choose(locale, en='Added', zh='已添加')}: {view.success_count} | "
            f"{choose(locale, en='Duplicate', zh='重复')}: {view.duplicate_count} | "
            f"{choose(locale, en='Failed', zh='失败')}: {view.failure_count}"
        ),
    ]
    for index, item in enumerate(view.items, start=1):
        label = item.name or item.input_fingerprint[:12]
        hash_summary = _short_hash(item.torrent_hash) if item.torrent_hash else _unknown(locale)
        line = f"{index}. {item.status} - {label} - {hash_summary}"
        if item.error_summary:
            line = f"{line} - {item.error_summary}"
        lines.append(line)
    return "\n".join(lines)


def render_invalid_add_input(message: str, *, locale: Locale = "en") -> str:
    return choose(locale, en=f"Cannot add download: {message}", zh=f"无法添加下载：{message}")


def render_delete_confirmation(
    detail: TorrentDetailView,
    confirmation: DeleteConfirmation,
    *,
    locale: Locale = "en",
) -> str:
    return choose(
        locale,
        en="\n".join(
            [
                "Delete task and local files?",
                f"Name: {detail.name}",
                f"Hash: {_short_hash(confirmation.torrent_hash)}",
                "This operation always deletes qBittorrent local files.",
                f"Expires: {confirmation.expires_at.isoformat()}",
            ]
        ),
        zh="\n".join(
            [
                "删除任务和本地文件？",
                f"名称：{detail.name}",
                f"Hash：{_short_hash(confirmation.torrent_hash)}",
                "此操作一定会删除 qBittorrent 本地文件。",
                f"过期时间：{confirmation.expires_at.isoformat()}",
            ]
        ),
    )


def render_delete_result(result: DeleteResult, *, locale: Locale = "en") -> str:
    if result.operation_result == "EXPIRED":
        return choose(locale, en="Delete confirmation expired.", zh="删除确认已过期。")
    hash_summary = _short_hash(result.torrent_hash) if result.torrent_hash else _unknown(locale)
    return choose(
        locale,
        en="\n".join(
            [
                "Delete result",
                f"Hash: {hash_summary}",
                f"Result: {result.operation_result}",
            ]
        ),
        zh="\n".join(
            [
                "删除结果",
                f"Hash：{hash_summary}",
                f"结果：{result.operation_result}",
            ]
        ),
    )


def render_control_error(message: str, *, locale: Locale = "en") -> str:
    return choose(locale, en=f"Operation failed: {message}", zh=f"操作失败：{message}")


def _format_bytes(value: int | None) -> str:
    if value is None:
        return "unknown"
    units = ["B", "KiB", "MiB", "GiB", "TiB"]
    amount = float(value)
    unit = units[0]
    for unit in units:
        if amount < 1024 or unit == units[-1]:
            break
        amount /= 1024
    if unit == "B":
        return f"{int(amount)} {unit}"
    return f"{amount:.1f} {unit}"


def _format_percent(value: float) -> str:
    return f"{max(0.0, min(value, 1.0)) * 100:.1f}%"


def _format_progress(value: float) -> str:
    normalized = max(0.0, min(value, 1.0))
    filled = round(normalized * 10)
    bar = "▰" * filled + "▱" * (10 - filled)
    return f"{bar} {_format_percent(normalized)}"


def _format_eta(value: int | None, *, locale: Locale = "en") -> str:
    if value is None or value < 0:
        return _unknown(locale)
    hours, remainder = divmod(value, 3600)
    minutes, seconds = divmod(remainder, 60)
    if locale == "zh":
        if hours:
            return f"{hours}小时 {minutes}分钟"
        if minutes:
            return f"{minutes}分钟 {seconds}秒"
        return f"{seconds}秒"
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {seconds}s"
    return f"{seconds}s"


def _short_hash(value: str) -> str:
    if len(value) <= 16:
        return value
    return f"{value[:8]}...{value[-6:]}"


def _format_float(value: float | None, *, locale: Locale = "en") -> str:
    return _unknown(locale) if value is None else f"{value:.2f}"


def _format_optional_int(value: int | None, *, locale: Locale = "en") -> str:
    return _unknown(locale) if value is None else str(value)


def _format_optional(value: str | None, *, locale: Locale = "en") -> str:
    return value if value else _unknown(locale)


def _format_tags(value: list[str], *, locale: Locale = "en") -> str:
    return ", ".join(value) if value else choose(locale, en="none", zh="无")


def _format_datetime(value: datetime | None, *, locale: Locale = "en") -> str:
    if value is None:
        return _unknown(locale)
    return value.isoformat()


def _format_bool(value: bool | None, *, locale: Locale = "en") -> str:
    if value is None:
        return _unknown(locale)
    return _yes_no(value, locale=locale)


def _format_retention_policy(value: str | None, *, locale: Locale = "en") -> str:
    if value == RetentionPolicy.KEEP_FOREVER.value:
        return choose(locale, en="Keep forever", zh="永久保留")
    if value == RetentionPolicy.DELETE_14_DAYS_AFTER_COMPLETION.value:
        return choose(locale, en="Delete 14 days after completion", zh="完成 14 天后删除")
    return _unknown(locale)


def _online_label(online: bool, *, locale: Locale) -> str:
    if online:
        return choose(locale, en="online ✅", zh="在线 ✅")
    return choose(locale, en="offline ⚠️", zh="离线 ⚠️")


def _unknown(locale: Locale) -> str:
    return choose(locale, en="unknown", zh="未知")


def _yes_no(value: bool, *, locale: Locale) -> str:
    if value:
        return choose(locale, en="yes", zh="是")
    return choose(locale, en="no", zh="否")


def _managed_label(value: bool, *, locale: Locale) -> str:
    if value:
        return choose(locale, en="managed", zh="Bot 管理")
    return choose(locale, en="external", zh="外部")


def _state_icon(state: str) -> str:
    return {
        "DOWNLOADING": "⬇️",
        "SEEDING": "🌱",
        "PAUSED": "⏸️",
        "COMPLETED": "✅",
        "ERROR": "⚠️",
        "CHECKING": "🔎",
        "QUEUED": "⏳",
    }.get(state, "❔")


def _state_label(state: str, *, locale: Locale) -> str:
    if locale == "zh":
        return {
            "DOWNLOADING": "下载中",
            "SEEDING": "做种",
            "PAUSED": "暂停",
            "COMPLETED": "已完成",
            "ERROR": "错误",
            "CHECKING": "校验中",
            "QUEUED": "队列中",
            "UNKNOWN": "未知",
        }.get(state, state)
    return state


def _source_type_label(source_type: str, *, locale: Locale) -> str:
    if locale == "zh":
        return {
            "MAGNET": "磁力链接",
            "TORRENT_FILE": "种子文件",
            "TORRENT_URL": "种子 URL",
            "BTIH_HEX": "BTIH Hex",
            "BTIH_BASE32": "BTIH Base32",
        }.get(source_type, source_type)
    return source_type
