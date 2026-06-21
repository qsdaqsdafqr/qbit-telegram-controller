# qbit-telegram-controller

Telegram bot for controlling one qBittorrent instance from trusted Telegram
users.

The bot uses Telegram polling, talks to the qBittorrent Web UI API, and stores
its own interaction state in SQLite. It is intended for small self-hosted NAS
deployments.

## Features

- Telegram commands for qBittorrent status, torrent lists, downloading torrents,
  and torrent details.
- Magnet and BTIH input parsing.
- Add flow with retention-policy selection.
- Torrent pause, resume, delete, and file-delete confirmation flows.
- Chinese and English Telegram replies, selected from the Telegram client
  language.
- Telegram command menu registration.
- Progress bars, percentages, and readable status icons in bot messages.
- SQLite persistence for callback tokens, managed torrents, operations, and
  notifications.
- Healthcheck command for container orchestration.
- Redaction for tokens, passwords, full magnet links, and allowlists.

## Container Image

Published image:

```text
ghcr.io/qsdaqsdafqr/qbit-telegram-controller:release
```

The repository also publishes `latest` and `sha-<commit>` tags from the `main`
branch workflow.

## Configuration

Copy `.env.example` to `.env` and fill in local values.

```env
TELEGRAM_BOT_TOKEN=replace-with-telegram-bot-token
TELEGRAM_ALLOWED_USER_IDS=123456789
QBITTORRENT_URL=http://127.0.0.1:8080
QBITTORRENT_USERNAME=replace-with-qbittorrent-username
QBITTORRENT_PASSWORD=replace-with-qbittorrent-password
DEFAULT_UPLOAD_LIMIT_BPS=102400
RETENTION_DAYS=14
DATA_DIR=/app/data
TZ=Asia/Shanghai
LOG_LEVEL=INFO
```

`TELEGRAM_ALLOWED_USER_IDS` is a comma-separated allowlist of Telegram numeric
user IDs.

## Run With Docker Compose

```bash
docker compose --env-file .env -f compose.yml pull
docker compose --env-file .env -f compose.yml up -d
```

The compose file uses host networking so the container can reach a local
qBittorrent Web UI. No inbound public ports are published by this service.

SQLite data is stored under `/app/data/bot.db` in the container and mounted from
`./data` on the host.

## Telegram Commands

- `/start` - show a short introduction.
- `/help` - show available commands.
- `/status` - show qBittorrent status.
- `/list` - list torrents.
- `/downloading` - list currently downloading torrents.

Send a magnet link or BTIH hash to start the add flow.

## Local Development

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
python -m mypy src
```

## Security Notes

- Do not commit `.env`, local SQLite databases, bot tokens, passwords, real
  Telegram allowlists, or full private magnet links.
- Bot errors and logs are redacted before output where sensitive data may appear.
- The bot does not expose a shell or arbitrary command execution through
  Telegram.

## License

MIT License. See [LICENSE](LICENSE).

---

# qbit-telegram-controller 中文说明

`qbit-telegram-controller` 是一个用于控制单个 qBittorrent 实例的
Telegram Bot，适合部署在自托管 NAS 或小型服务器上。

Bot 通过 Telegram polling 接收命令，通过 qBittorrent Web UI API 控制下载，
并使用 SQLite 保存交互状态、回调 token、任务事件和通知状态。

## 功能

- 通过 Telegram 查看 qBittorrent 状态、全部种子、下载中任务和种子详情。
- 支持磁力链接和 BTIH hash 输入。
- 添加任务时支持选择保留策略。
- 支持暂停、恢复、删除和删除本地文件二次确认。
- 根据 Telegram 客户端语言自动使用中文或英文回复。
- 注册 Telegram Bot 命令菜单。
- 消息中显示百分比、进度条和更易读的状态符号。
- 使用 SQLite 持久化 Bot 自身状态。
- 容器健康检查。
- 对 token、密码、完整磁力链接和授权列表做脱敏处理。

## 容器镜像

发布镜像：

```text
ghcr.io/qsdaqsdafqr/qbit-telegram-controller:release
```

`main` 分支的发布 workflow 还会生成 `latest` 和 `sha-<commit>` 标签。

## 配置

复制 `.env.example` 为 `.env`，并填写本地真实配置。

```env
TELEGRAM_BOT_TOKEN=replace-with-telegram-bot-token
TELEGRAM_ALLOWED_USER_IDS=123456789
QBITTORRENT_URL=http://127.0.0.1:8080
QBITTORRENT_USERNAME=replace-with-qbittorrent-username
QBITTORRENT_PASSWORD=replace-with-qbittorrent-password
DEFAULT_UPLOAD_LIMIT_BPS=102400
RETENTION_DAYS=14
DATA_DIR=/app/data
TZ=Asia/Shanghai
LOG_LEVEL=INFO
```

`TELEGRAM_ALLOWED_USER_IDS` 是允许访问 Bot 的 Telegram 数字用户 ID 列表，
多个 ID 用英文逗号分隔。

## 使用 Docker Compose 运行

```bash
docker compose --env-file .env -f compose.yml pull
docker compose --env-file .env -f compose.yml up -d
```

Compose 使用 host 网络模式，方便容器访问本机或局域网内的 qBittorrent Web UI。
本服务不会对公网暴露入站端口。

SQLite 数据库位于容器内 `/app/data/bot.db`，默认挂载到宿主机 `./data`。

## Telegram 命令

- `/start` - 显示简介。
- `/help` - 显示帮助。
- `/status` - 查看 qBittorrent 状态。
- `/list` - 查看全部种子。
- `/downloading` - 查看下载中任务。

发送磁力链接或 BTIH hash 即可进入添加任务流程。

## 本地开发

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
python -m mypy src
```

## 安全说明

- 不要提交 `.env`、本地 SQLite 数据库、Bot token、密码、真实 Telegram
  授权列表或完整的私有磁力链接。
- 可能包含敏感信息的日志和错误输出会经过脱敏处理。
- Bot 不提供 shell 或任意命令执行能力。

## 许可证

本项目使用 MIT License。详见 [LICENSE](LICENSE)。
