from __future__ import annotations

import hashlib

import pytest

from qbit_telegram_controller.qbittorrent import (
    DownloadInputType,
    InvalidDownloadInput,
    normalize_text_download_inputs,
    normalize_torrent_file,
)

HEX_HASH = "0123456789abcdef0123456789abcdef01234567"
BASE32_HASH = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
MAGNET = "magnet:?xt=urn:btih:" + HEX_HASH + "&tr=http://tracker.example/announce"


def test_text_input_normalizes_magnet_hash_url_and_base32_without_leaking_tracker() -> None:
    text = f"{MAGNET} {BASE32_HASH} https://example.test/download/file.torrent?token=secret"

    items = normalize_text_download_inputs(text)

    assert [item.source_type for item in items] == [
        DownloadInputType.MAGNET,
        DownloadInputType.BTIH_BASE32,
        DownloadInputType.TORRENT_URL,
    ]
    assert items[0].btih == HEX_HASH
    assert items[0].canonical_uri == "magnet:?xt=urn:btih:" + HEX_HASH
    assert "tracker" not in items[0].display_label
    assert items[1].btih == BASE32_HASH
    assert items[2].btih is None
    assert "token=secret" not in items[2].display_label


def test_hex_hash_input_converts_to_magnet() -> None:
    items = normalize_text_download_inputs(HEX_HASH.upper())

    assert len(items) == 1
    assert items[0].source_type == DownloadInputType.BTIH_HEX
    assert items[0].btih == HEX_HASH
    assert items[0].canonical_uri == "magnet:?xt=urn:btih:" + HEX_HASH


def test_torrent_file_v1_extracts_infohash_and_size() -> None:
    info = (
        b"d"
        b"6:lengthi123e"
        b"4:name4:test"
        b"12:piece lengthi16384e"
        b"6:pieces20:aaaaaaaaaaaaaaaaaaaa"
        b"e"
    )
    content = b"d8:announce14:http://tracker4:info" + info + b"e"
    expected_hash = hashlib.sha1(info).hexdigest()

    item = normalize_torrent_file("test.torrent", content)

    assert item.source_type == DownloadInputType.TORRENT_FILE
    assert item.btih == expected_hash
    assert item.size_bytes == 123
    assert item.display_label.endswith(expected_hash[-6:])
    assert not item.is_hybrid


def test_torrent_file_hybrid_uses_v1_infohash() -> None:
    info = (
        b"d"
        b"12:meta versioni2e"
        b"4:name6:hybrid"
        b"12:piece lengthi16384e"
        b"6:pieces20:bbbbbbbbbbbbbbbbbbbb"
        b"e"
    )
    content = b"d4:info" + info + b"e"

    item = normalize_torrent_file("hybrid.torrent", content)

    assert item.btih == hashlib.sha1(info).hexdigest()
    assert item.is_hybrid
    assert not item.is_pure_v2


def test_torrent_file_pure_v2_is_rejected() -> None:
    info = b"d12:meta versioni2e4:name4:testee"
    content = b"d4:info" + info + b"e"

    with pytest.raises(InvalidDownloadInput):
        normalize_torrent_file("pure-v2.torrent", content)


def test_invalid_text_returns_empty_collection() -> None:
    assert normalize_text_download_inputs("hello world") == []
