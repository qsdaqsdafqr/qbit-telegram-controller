"""Download input recognition and normalization."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from urllib.parse import ParseResult, parse_qsl, urlparse

from .exceptions import InvalidDownloadInput
from .models import DownloadInputType, NormalizedDownloadInput

type BValue = bytes | int | list[BValue] | dict[bytes, BValue]

_MAGNET_RE = re.compile(r"magnet:\?[^\s<>'\"]+", re.IGNORECASE)
_URL_RE = re.compile(r"https?://[^\s<>'\"]+", re.IGNORECASE)
_HEX_HASH_RE = re.compile(r"\b[0-9a-fA-F]{40}\b")
_BASE32_HASH_RE = re.compile(r"\b[A-Z2-7]{32}\b", re.IGNORECASE)
_TRAILING_URL_PUNCTUATION = ".,;:)]}"


@dataclass(frozen=True, slots=True)
class _Candidate:
    start: int
    end: int
    item: NormalizedDownloadInput


class _BencodeParser:
    def __init__(self, data: bytes) -> None:
        self._data = data
        self.info_span: tuple[int, int] | None = None

    def parse(self) -> BValue:
        value, _start, end = self._parse_value(0, depth=0)
        if end != len(self._data):
            raise InvalidDownloadInput("torrent metainfo has trailing bencode data")
        return value

    def _parse_value(self, index: int, *, depth: int) -> tuple[BValue, int, int]:
        if index >= len(self._data):
            raise InvalidDownloadInput("unexpected end of bencode data")
        marker = self._data[index : index + 1]
        if marker == b"i":
            return self._parse_int(index)
        if marker == b"l":
            return self._parse_list(index, depth=depth)
        if marker == b"d":
            return self._parse_dict(index, depth=depth)
        if marker.isdigit():
            return self._parse_bytes(index)
        raise InvalidDownloadInput("invalid bencode marker")

    def _parse_int(self, index: int) -> tuple[int, int, int]:
        end = self._data.find(b"e", index)
        if end == -1:
            raise InvalidDownloadInput("unterminated bencode integer")
        try:
            value = int(self._data[index + 1 : end])
        except ValueError as exc:
            raise InvalidDownloadInput("invalid bencode integer") from exc
        return value, index, end + 1

    def _parse_bytes(self, index: int) -> tuple[bytes, int, int]:
        colon = self._data.find(b":", index)
        if colon == -1:
            raise InvalidDownloadInput("invalid bencode byte string")
        try:
            length = int(self._data[index:colon])
        except ValueError as exc:
            raise InvalidDownloadInput("invalid bencode byte string length") from exc
        start = colon + 1
        end = start + length
        if length < 0 or end > len(self._data):
            raise InvalidDownloadInput("bencode byte string exceeds input length")
        return self._data[start:end], index, end

    def _parse_list(self, index: int, *, depth: int) -> tuple[list[BValue], int, int]:
        values: list[BValue] = []
        cursor = index + 1
        while cursor < len(self._data) and self._data[cursor : cursor + 1] != b"e":
            value, _start, cursor = self._parse_value(cursor, depth=depth + 1)
            values.append(value)
        if cursor >= len(self._data):
            raise InvalidDownloadInput("unterminated bencode list")
        return values, index, cursor + 1

    def _parse_dict(self, index: int, *, depth: int) -> tuple[dict[bytes, BValue], int, int]:
        values: dict[bytes, BValue] = {}
        cursor = index + 1
        while cursor < len(self._data) and self._data[cursor : cursor + 1] != b"e":
            key, _key_start, cursor = self._parse_bytes(cursor)
            value_start = cursor
            value, _value_start, cursor = self._parse_value(cursor, depth=depth + 1)
            if depth == 0 and key == b"info":
                self.info_span = (value_start, cursor)
            values[key] = value
        if cursor >= len(self._data):
            raise InvalidDownloadInput("unterminated bencode dictionary")
        return values, index, cursor + 1


def normalize_text_download_inputs(text: str) -> list[NormalizedDownloadInput]:
    """Extract supported download inputs from one text message."""

    candidates: list[_Candidate] = []
    occupied_spans: list[tuple[int, int]] = []

    for match in _MAGNET_RE.finditer(text):
        item = normalize_magnet(match.group(0))
        candidates.append(_Candidate(match.start(), match.end(), item))
        occupied_spans.append((match.start(), match.end()))

    for match in _URL_RE.finditer(text):
        url = match.group(0).rstrip(_TRAILING_URL_PUNCTUATION)
        end = match.start() + len(url)
        if _overlaps(occupied_spans, match.start(), end):
            continue
        item = normalize_torrent_url(url)
        candidates.append(_Candidate(match.start(), end, item))
        occupied_spans.append((match.start(), end))

    for regex in (_HEX_HASH_RE, _BASE32_HASH_RE):
        for match in regex.finditer(text):
            if _overlaps(occupied_spans, match.start(), match.end()):
                continue
            item = normalize_btih(match.group(0))
            candidates.append(_Candidate(match.start(), match.end(), item))
            occupied_spans.append((match.start(), match.end()))

    deduped: dict[str, _Candidate] = {}
    for candidate in sorted(candidates, key=lambda item: item.start):
        deduped.setdefault(candidate.item.safe_fingerprint, candidate)
    return [candidate.item for candidate in deduped.values()]


def normalize_magnet(uri: str) -> NormalizedDownloadInput:
    parsed = urlparse(uri)
    if parsed.scheme.lower() != "magnet":
        raise InvalidDownloadInput("input is not a magnet URI")

    btih: str | None = None
    for key, value in parse_qsl(parsed.query, keep_blank_values=True):
        if key.lower() == "xt" and value.lower().startswith("urn:btih:"):
            btih = _normalize_hash(value[len("urn:btih:") :])
            break
    if btih is None:
        raise InvalidDownloadInput("magnet URI does not contain a v1 BTIH")

    canonical_uri = _hash_to_magnet(btih)
    return NormalizedDownloadInput(
        source_type=DownloadInputType.MAGNET,
        canonical_uri=canonical_uri,
        btih=btih,
        safe_fingerprint=_fingerprint(canonical_uri),
        display_label=_display_label("MAGNET", btih),
    )


def normalize_btih(value: str) -> NormalizedDownloadInput:
    btih = _normalize_hash(value)
    canonical_uri = _hash_to_magnet(btih)
    source_type = DownloadInputType.BTIH_HEX if len(btih) == 40 else DownloadInputType.BTIH_BASE32
    return NormalizedDownloadInput(
        source_type=source_type,
        canonical_uri=canonical_uri,
        btih=btih,
        safe_fingerprint=_fingerprint(canonical_uri),
        display_label=_display_label(source_type.value, btih),
    )


def normalize_torrent_url(url: str) -> NormalizedDownloadInput:
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise InvalidDownloadInput("torrent URL must be HTTP or HTTPS")
    return NormalizedDownloadInput(
        source_type=DownloadInputType.TORRENT_URL,
        canonical_uri=url,
        btih=None,
        safe_fingerprint=_fingerprint(url),
        display_label=_safe_url_label(parsed),
    )


def normalize_torrent_file(filename: str, content: bytes) -> NormalizedDownloadInput:
    """Normalize a local `.torrent` file payload."""

    if not filename.lower().endswith(".torrent"):
        raise InvalidDownloadInput("torrent file name must end with .torrent")
    parser = _BencodeParser(content)
    value = parser.parse()
    if not isinstance(value, dict):
        raise InvalidDownloadInput("torrent metainfo must be a dictionary")
    info = value.get(b"info")
    if not isinstance(info, dict) or parser.info_span is None:
        raise InvalidDownloadInput("torrent metainfo is missing info dictionary")

    meta_version = info.get(b"meta version")
    has_v1_pieces = b"pieces" in info
    is_v2 = meta_version == 2
    if is_v2 and not has_v1_pieces:
        raise InvalidDownloadInput("pure v2 torrents are not supported")
    if not has_v1_pieces:
        raise InvalidDownloadInput("torrent file does not contain a v1 infohash")

    info_start, info_end = parser.info_span
    btih = hashlib.sha1(content[info_start:info_end]).hexdigest()
    safe_fingerprint = hashlib.sha256(content).hexdigest()
    name = _torrent_name(info)
    size_bytes = _torrent_size(info)
    return NormalizedDownloadInput(
        source_type=DownloadInputType.TORRENT_FILE,
        canonical_uri=f"torrent-file:{safe_fingerprint}",
        btih=btih,
        safe_fingerprint=safe_fingerprint,
        display_label=_display_label(name or "TORRENT_FILE", btih),
        size_bytes=size_bytes,
        is_hybrid=is_v2 and has_v1_pieces,
        is_pure_v2=False,
        payload=content,
    )


def _normalize_hash(value: str) -> str:
    if _HEX_HASH_RE.fullmatch(value):
        return value.lower()
    if _BASE32_HASH_RE.fullmatch(value):
        return value.upper()
    raise InvalidDownloadInput("BTIH must be 40 hex or 32 Base32 characters")


def _hash_to_magnet(btih: str) -> str:
    return f"magnet:?xt=urn:btih:{btih}"


def _fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _display_label(prefix: str, btih: str) -> str:
    return f"{prefix} {btih[:8]}...{btih[-6:]}"


def _safe_url_label(parsed: ParseResult) -> str:
    path = parsed.path or "/"
    return f"URL {parsed.netloc}{path[:48]}"


def _torrent_name(info: dict[bytes, BValue]) -> str | None:
    name = info.get(b"name.utf-8") or info.get(b"name")
    if isinstance(name, bytes):
        return name.decode("utf-8", errors="replace")
    return None


def _torrent_size(info: dict[bytes, BValue]) -> int | None:
    length = info.get(b"length")
    if isinstance(length, int):
        return length
    files = info.get(b"files")
    if not isinstance(files, list):
        return None
    total = 0
    for file_entry in files:
        if not isinstance(file_entry, dict):
            return None
        file_length = file_entry.get(b"length")
        if not isinstance(file_length, int):
            return None
        total += file_length
    return total


def _overlaps(spans: list[tuple[int, int]], start: int, end: int) -> bool:
    return any(start < span_end and end > span_start for span_start, span_end in spans)
