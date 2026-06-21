# qbit-telegram-controller

用 Telegram 控制一台 qBittorrent 的轻量级 Bot。

适合放在 NAS、家用服务器或小型 VPS 上运行。部署完成后，你可以在
Telegram 里查看 qBittorrent 状态、查看种子列表、添加磁力链接、暂停、
恢复和删除任务。

## 它能做什么

- 查看 qBittorrent 当前状态。
- 查看全部种子和下载中的任务。
- 发送磁力链接或 BTIH hash 后直接进入添加任务流程。
- 添加成功后自动跳转到种子详情。
- 查看种子详情、进度百分比和进度条。
- 暂停、恢复、删除种子，删除本地文件前会二次确认。
- 自动按 Telegram 客户端语言使用中文或英文。
- 在 Telegram 中注册命令菜单。
- 使用 SQLite 保存 Bot 自己的状态，重启后仍可继续使用。

## 部署前准备

你需要先准备好这些信息：

1. 一台已经安装 Docker 和 Docker Compose 的机器。
2. 一个正在运行的 qBittorrent，并且已经开启 Web UI。
3. qBittorrent Web UI 的地址、用户名和密码。
4. 一个 Telegram Bot token。
5. 允许使用这个 Bot 的 Telegram 用户 ID。

### 获取 Telegram Bot token

1. 在 Telegram 中打开 `@BotFather`。
2. 发送 `/newbot`，按提示创建 Bot。
3. 复制 BotFather 给你的 token。

token 类似这样：

```text
数字ID:一长串由 BotFather 生成的字符
```

不要把真实 token 发给别人，也不要提交到公开仓库。

### 获取自己的 Telegram 用户 ID

可以在 Telegram 中搜索 `@userinfobot`，发送任意消息后查看自己的数字 ID。

`TELEGRAM_ALLOWED_USER_IDS` 只填写允许使用 Bot 的用户 ID。多个用户用英文逗号
分隔。

## 使用 Docker Compose 部署

新建一个目录，例如：

```bash
mkdir -p ~/qbit-telegram-controller
cd ~/qbit-telegram-controller
mkdir -p data
```

创建 `compose.yml`：

```yaml
services:
  qbit-telegram-controller:
    image: ghcr.io/qsdaqsdafqr/qbit-telegram-controller:release
    container_name: qbit-telegram-controller
    network_mode: host
    restart: unless-stopped
    env_file:
      - .env
    environment:
      DATA_DIR: /app/data
    volumes:
      - ./data:/app/data
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
```

创建 `.env`：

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

启动：

```bash
docker compose --env-file .env -f compose.yml pull
docker compose --env-file .env -f compose.yml up -d
```

查看是否启动成功：

```bash
docker compose -f compose.yml ps
docker logs -f qbit-telegram-controller
```

看到容器状态为 `healthy` 后，就可以在 Telegram 中打开你的 Bot 使用。

## 配置说明

| 配置项 | 说明 |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | BotFather 给你的 Telegram Bot token。 |
| `TELEGRAM_ALLOWED_USER_IDS` | 允许使用 Bot 的 Telegram 数字用户 ID，多个 ID 用英文逗号分隔。 |
| `QBITTORRENT_URL` | qBittorrent Web UI 地址。使用 host 网络时，本机 qBittorrent 通常可以填 `http://127.0.0.1:8080`。 |
| `QBITTORRENT_USERNAME` | qBittorrent Web UI 用户名。 |
| `QBITTORRENT_PASSWORD` | qBittorrent Web UI 密码。 |
| `DEFAULT_UPLOAD_LIMIT_BPS` | 默认上传限速，单位是 byte/s。 |
| `RETENTION_DAYS` | 默认保留天数。 |
| `DATA_DIR` | 容器内数据目录，通常保持 `/app/data`。 |
| `TZ` | 时区，例如 `Asia/Shanghai`。 |
| `LOG_LEVEL` | 日志级别，日常使用建议保持 `INFO`。 |

## Telegram 中怎么用

Bot 支持这些命令：

```text
/start
/help
/status
/list
/downloading
```

也可以直接发送磁力链接或 BTIH hash。Bot 会进入添加流程，并在添加后显示种子
详情。

## 更新

进入放置 `compose.yml` 的目录后执行：

```bash
docker compose --env-file .env -f compose.yml pull
docker compose --env-file .env -f compose.yml up -d
```

## 停止

```bash
docker compose -f compose.yml down
```

数据保存在 `./data`，停止或重建容器不会自动删除数据。

## 常见问题

### Bot 没有回复

先查看日志：

```bash
docker logs -f qbit-telegram-controller
```

常见原因：

- `TELEGRAM_BOT_TOKEN` 填错。
- 当前 Telegram 用户 ID 没有加入 `TELEGRAM_ALLOWED_USER_IDS`。
- NAS 或服务器无法访问 Telegram。

### 连接不上 qBittorrent

检查这些配置：

- qBittorrent Web UI 是否已经开启。
- `QBITTORRENT_URL` 是否能从运行 Bot 的机器访问。
- qBittorrent 用户名和密码是否正确。

如果 Bot 和 qBittorrent 在同一台机器上，并且使用了 `network_mode: host`，
通常可以使用：

```env
QBITTORRENT_URL=http://127.0.0.1:8080
```

### 为什么使用 host 网络

很多 NAS 上的 qBittorrent 只监听本机或局域网地址。使用 host 网络后，Bot 更
容易访问同一台机器上的 qBittorrent Web UI，也不需要额外暴露入站端口。

## 安全提醒

- 不要把 `.env` 上传到公开仓库。
- 不要公开 Telegram Bot token、qBittorrent 密码或真实用户 ID。
- 只把可信用户加入 `TELEGRAM_ALLOWED_USER_IDS`。

## License

MIT License. See [LICENSE](LICENSE).

---

# English

`qbit-telegram-controller` is a Telegram bot for controlling one qBittorrent
instance. It is designed for small self-hosted deployments such as a NAS, home
server, or VPS.

After deployment, trusted Telegram users can check qBittorrent status, list
torrents, add magnet links, inspect torrent details, pause, resume, and delete
torrents.

## Features

- qBittorrent status, torrent list, downloading list, and torrent details.
- Magnet link and BTIH hash input.
- Automatic jump to torrent details after adding a magnet link.
- Progress percentages and readable progress bars.
- Pause, resume, delete, and delete-files confirmation.
- Chinese or English replies based on the Telegram client language.
- Telegram command menu registration.
- SQLite state stored on disk.

## What You Need

1. A machine with Docker and Docker Compose.
2. A running qBittorrent instance with Web UI enabled.
3. qBittorrent Web UI URL, username, and password.
4. A Telegram Bot token from `@BotFather`.
5. Your numeric Telegram user ID.

## Quick Start

Create a directory:

```bash
mkdir -p ~/qbit-telegram-controller
cd ~/qbit-telegram-controller
mkdir -p data
```

Create `compose.yml`:

```yaml
services:
  qbit-telegram-controller:
    image: ghcr.io/qsdaqsdafqr/qbit-telegram-controller:release
    container_name: qbit-telegram-controller
    network_mode: host
    restart: unless-stopped
    env_file:
      - .env
    environment:
      DATA_DIR: /app/data
    volumes:
      - ./data:/app/data
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
```

Create `.env`:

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

Start the bot:

```bash
docker compose --env-file .env -f compose.yml pull
docker compose --env-file .env -f compose.yml up -d
```

Check status and logs:

```bash
docker compose -f compose.yml ps
docker logs -f qbit-telegram-controller
```

## Telegram Commands

```text
/start
/help
/status
/list
/downloading
```

You can also send a magnet link or BTIH hash directly to the bot.

## Update

```bash
docker compose --env-file .env -f compose.yml pull
docker compose --env-file .env -f compose.yml up -d
```

## Security

- Do not publish `.env`.
- Do not share your bot token, qBittorrent password, or real user IDs.
- Only add trusted users to `TELEGRAM_ALLOWED_USER_IDS`.
