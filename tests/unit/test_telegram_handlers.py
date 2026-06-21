from __future__ import annotations

from dataclasses import dataclass

from qbit_telegram_controller.rendering import StatusView
from qbit_telegram_controller.telegram import build_router, handle_help, handle_start, handle_status
from qbit_telegram_controller.telegram.i18n import COMMAND_MENU_LANGUAGE_CODES, command_menu


@dataclass(slots=True)
class User:
    id: int
    language_code: str | None = None


class Message:
    def __init__(self, user_id: int = 1001, language_code: str | None = None) -> None:
        self.from_user = User(user_id, language_code)
        self.answers: list[str] = []

    async def answer(self, text: str) -> None:
        self.answers.append(text)


class Application:
    def __init__(self) -> None:
        self.user_id: int | None = None

    async def get_status(self, *, user_id: int) -> StatusView:
        self.user_id = user_id
        return StatusView(
            online=True,
            version="v5",
            total_torrents=3,
            downloading_count=1,
            seeding_count=1,
            paused_count=1,
            error_count=0,
            download_speed_bps=1024,
            upload_speed_bps=2048,
            free_space_bytes=4096,
            dht_nodes=7,
        )


async def test_start_and_help_handlers_render_basic_commands() -> None:
    start_message = Message()
    help_message = Message()

    await handle_start(start_message)
    await handle_help(help_message)

    assert "/status" in start_message.answers[0]
    assert "/downloading" in help_message.answers[0]


async def test_start_handler_follows_telegram_chinese_language() -> None:
    message = Message(language_code="zh-CN")

    await handle_start(message)

    assert "qBittorrent 控制器" in message.answers[0]
    assert "发送磁力链接" in message.answers[0]


async def test_status_handler_calls_application_use_case() -> None:
    message = Message(user_id=1001)
    application = Application()

    await handle_status(message, application=application)  # type: ignore[arg-type]

    assert application.user_id == 1001
    assert "qBittorrent: online" in message.answers[0]
    assert "Total: 3" in message.answers[0]
    assert "Download: 1.0 KiB/s" in message.answers[0]


def test_command_menu_has_default_and_chinese_descriptions() -> None:
    english = command_menu("en")
    chinese = command_menu("zh")

    assert [command.command for command in english] == [
        "status",
        "list",
        "downloading",
        "help",
    ]
    assert english[0].description == "Show qBittorrent status"
    assert chinese[0].description == "查看 qBittorrent 状态"


def test_command_menu_language_codes_are_telegram_api_safe() -> None:
    assert COMMAND_MENU_LANGUAGE_CODES == ("zh",)


def test_build_router_registers_basic_routes() -> None:
    router = build_router(Application())  # type: ignore[arg-type]

    assert len(router.message.handlers) >= 3
