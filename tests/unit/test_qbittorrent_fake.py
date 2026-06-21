from __future__ import annotations

import pytest

from qbit_telegram_controller.qbittorrent import (
    AddDownloadRequest,
    AddDownloadStatus,
    FakeQBittorrentService,
    QBittorrentAuthenticationError,
    QBittorrentService,
    QBittorrentUnavailable,
    TorrentListQuery,
    TorrentNotFound,
    TorrentState,
    normalize_text_download_inputs,
)
from qbit_telegram_controller.qbittorrent.state import map_qbittorrent_state

HEX_HASH = "0123456789abcdef0123456789abcdef01234567"


async def test_fake_service_adds_defaults_and_reports_duplicate() -> None:
    service: QBittorrentService = FakeQBittorrentService()
    item = normalize_text_download_inputs(HEX_HASH)[0]
    request = AddDownloadRequest(items=[item])

    added = await service.add_download(request)
    duplicate = await service.add_download(request)
    detail = await service.get_torrent_detail(HEX_HASH)

    assert added.success_count == 1
    assert added.results[0].status == AddDownloadStatus.ADDED
    assert added.results[0].verified_auto_management
    assert added.results[0].verified_upload_limit_bps == 102400
    assert added.results[0].verified_not_paused
    assert duplicate.duplicate_count == 1
    assert duplicate.results[0].status == AddDownloadStatus.DUPLICATE
    assert detail.automatic_management is True
    assert detail.upload_limit_bps == 102400
    assert detail.state == TorrentState.DOWNLOADING


async def test_fake_service_control_operations_and_delete_idempotency() -> None:
    service = FakeQBittorrentService()
    item = normalize_text_download_inputs(HEX_HASH)[0]
    await service.add_download(AddDownloadRequest(items=[item]))

    paused = await service.pause_torrent(HEX_HASH)
    paused_detail = await service.get_torrent_detail(HEX_HASH)
    resumed = await service.resume_torrent(HEX_HASH)
    delete_first = await service.delete_torrent_with_files(HEX_HASH)
    delete_second = await service.delete_torrent_with_files(HEX_HASH)

    assert paused.operation_result == "SUCCESS"
    assert paused_detail.state == TorrentState.PAUSED
    assert resumed.operation_result == "SUCCESS"
    assert delete_first.operation_result == "SUCCESS"
    assert delete_second.operation_result == "IDEMPOTENT_NOOP"
    with pytest.raises(TorrentNotFound):
        await service.get_torrent_detail(HEX_HASH)


async def test_fake_service_global_status_and_filtering() -> None:
    service = FakeQBittorrentService()
    first = normalize_text_download_inputs(HEX_HASH)[0]
    second = normalize_text_download_inputs("a" * 40)[0]
    await service.add_download(AddDownloadRequest(items=[first, second]))
    await service.pause_torrent(second.btih or "")

    status = await service.get_global_status()
    downloading = await service.list_torrents(TorrentListQuery(TorrentState.DOWNLOADING))

    assert status.online
    assert status.total_torrents == 2
    assert status.downloading_count == 1
    assert status.paused_count == 1
    assert [torrent.torrent_hash for torrent in downloading] == [HEX_HASH]


async def test_fake_service_connection_failures_are_domain_exceptions() -> None:
    unavailable = FakeQBittorrentService(unavailable=True)
    auth_failed = FakeQBittorrentService(auth_failed=True)

    with pytest.raises(QBittorrentUnavailable):
        await unavailable.check_connection()
    with pytest.raises(QBittorrentAuthenticationError):
        await auth_failed.check_connection()


async def test_fake_service_verification_failure_returns_failed_item() -> None:
    service = FakeQBittorrentService(fail_add_verification=True)
    item = normalize_text_download_inputs(HEX_HASH)[0]

    result = await service.add_download(AddDownloadRequest(items=[item]))

    assert result.failure_count == 1
    assert result.results[0].status == AddDownloadStatus.FAILED
    assert result.results[0].error_code == "TorrentOperationFailed"


def test_state_mapping_uses_single_mapping_table() -> None:
    assert map_qbittorrent_state("metaDL") == TorrentState.DOWNLOADING
    assert map_qbittorrent_state("stoppedUP") == TorrentState.PAUSED
    assert map_qbittorrent_state("unknown", progress=1.0) == TorrentState.COMPLETED
    assert map_qbittorrent_state("unexpected") == TorrentState.UNKNOWN


def test_add_request_enforces_defaults() -> None:
    item = normalize_text_download_inputs(HEX_HASH)[0]

    with pytest.raises(ValueError):
        AddDownloadRequest(items=[item], start_immediately=False)
    with pytest.raises(ValueError):
        AddDownloadRequest(items=[item], automatic_management=False)
    with pytest.raises(ValueError):
        AddDownloadRequest(items=[item], upload_limit_bps=0)
