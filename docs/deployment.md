# Deployment

## Files

- `Dockerfile` builds the Python 3.12 bot image for CI and local release builds.
- `compose.yml` runs the published release image with host networking and a persistent `./data` mount.
- `.env.example` documents required variables. Copy it to `.env` locally and fill real values outside git.

## Image

```text
ghcr.io/qsdaqsdafqr/qbit-telegram-controller:release
```

## Start

```bash
docker compose --env-file .env -f compose.yml pull
docker compose --env-file .env -f compose.yml up -d
```

The container command runs `alembic upgrade head` before starting outbound Telegram polling.

## Health

The image healthcheck runs:

```bash
python -m qbit_telegram_controller.healthcheck
```

It verifies configuration, SQLite access, and qBittorrent connectivity.

## Notes

- The service uses `network_mode: host` so it can reach a NAS-local qBittorrent Web UI.
- No inbound public ports are published.
- SQLite is stored under `/app/data/bot.db`, mounted to `./data`.
- Docker JSON logs are rotated at 10 MiB with 3 retained files.
