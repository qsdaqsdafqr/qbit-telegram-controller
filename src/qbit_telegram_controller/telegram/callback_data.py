"""Compact Telegram callback_data encoding."""

from __future__ import annotations

from dataclasses import dataclass

from qbit_telegram_controller.storage import CallbackType

CALLBACK_VERSION = "v1"
LIST_FILTER_ALL = "ALL"
LIST_FILTER_DOWNLOADING = "DOWNLOADING"
EXPIRED_CALLBACK_MESSAGE = "Operation expired. Reopen the page."

_TYPE_TO_CODE: dict[CallbackType, str] = {
    CallbackType.PAGE: "pg",
    CallbackType.DETAIL: "dt",
    CallbackType.REFRESH: "rf",
    CallbackType.AUTO_REFRESH_START: "ars",
    CallbackType.AUTO_REFRESH_STOP: "ast",
    CallbackType.PAUSE: "ps",
    CallbackType.RESUME: "rs",
    CallbackType.DELETE_REQUEST: "dr",
    CallbackType.DELETE_CONFIRM: "dc",
    CallbackType.RETENTION_SELECT: "rts",
    CallbackType.RETENTION_UPDATE: "rtu",
    CallbackType.BACK: "bk",
    CallbackType.CANCEL: "cx",
}
_CODE_TO_TYPE = {code: callback_type for callback_type, code in _TYPE_TO_CODE.items()}


@dataclass(frozen=True, slots=True)
class DecodedCallbackData:
    callback_type: CallbackType
    token: str


def encode_callback_data(callback_type: CallbackType, token: str) -> str:
    callback_data = f"{CALLBACK_VERSION}:{_TYPE_TO_CODE[callback_type]}:{token}"
    if len(callback_data.encode()) > 64:
        raise ValueError("callback_data exceeds Telegram 64 byte limit")
    return callback_data


def decode_callback_data(value: str | None) -> DecodedCallbackData | None:
    if value is None:
        return None
    version, separator, remainder = value.partition(":")
    if version != CALLBACK_VERSION or separator == "":
        return None
    code, separator, token = remainder.partition(":")
    if separator == "" or not token:
        return None
    callback_type = _CODE_TO_TYPE.get(code)
    if callback_type is None:
        return None
    return DecodedCallbackData(callback_type=callback_type, token=token)
