from __future__ import annotations

import io
import logging

from qbit_telegram_controller.observability import (
    RedactingFilter,
    RedactingFormatter,
    redact_sensitive,
)

FAKE_TOKEN = "123456:" + "A" * 32
FAKE_ALLOWED_IDS = "111111111" + "," + "222222222"
FAKE_PASSWORD = "qbit-password"
FAKE_HASH = "0123456789abcdef0123456789abcdef01234567"
FAKE_MAGNET = "magnet:?xt=urn:btih:" + FAKE_HASH + "&tr=http://tracker"


def test_redact_sensitive_removes_core_secret_shapes() -> None:
    text = (
        f"token={FAKE_TOKEN} "
        f"password={FAKE_PASSWORD} "
        "Authorization: Bearer abc.def.ghi\n"
        f"TELEGRAM_ALLOWED_USER_IDS={FAKE_ALLOWED_IDS} "
        f"{FAKE_MAGNET}"
    )

    redacted = redact_sensitive(text)

    assert FAKE_TOKEN not in redacted
    assert FAKE_PASSWORD not in redacted
    assert "Bearer abc.def.ghi" not in redacted
    assert "111111111" not in redacted
    assert "222222222" not in redacted
    assert FAKE_HASH not in redacted
    assert "tracker" not in redacted
    assert "token=<redacted>" in redacted
    assert "password=<redacted>" in redacted
    assert "Authorization: <redacted>" in redacted
    assert "magnet:<redacted>" in redacted


def test_redacting_logging_filter_and_formatter_hide_sensitive_values() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RedactingFilter())
    handler.setFormatter(RedactingFormatter("%(levelname)s:%(message)s"))
    logger = logging.getLogger("qbit_telegram_controller.tests.redaction")
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(logging.INFO)

    logger.info("token=%s password=%s", FAKE_TOKEN, FAKE_PASSWORD)

    output = stream.getvalue()
    assert FAKE_TOKEN not in output
    assert FAKE_PASSWORD not in output
    assert "token=<redacted>" in output
    assert "password=<redacted>" in output
