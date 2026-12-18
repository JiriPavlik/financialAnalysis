"""Logging that cannot leak personal data.

The app never logs questions, prompts, SQL results, document text or model
answers. As a second line of defence, every log record passes through the
pattern-based PII masker, so an email or phone number that slips into a log
message (for example from a library) is masked before it is written.
"""

from __future__ import annotations

import logging
import os

from .privacy import Redactor

_masker = Redactor()  # patterns only: logging must not depend on the database


class PiiMaskingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # Mask the template and each argument separately, so formatters that read
        # record.args (such as uvicorn's access log) keep working.
        if isinstance(record.msg, str):
            record.msg = _masker.redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(_masker.redact(a) if isinstance(a, str) else a for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: _masker.redact(v) if isinstance(v, str) else v for k, v in record.args.items()}
        return True


def configure_logging() -> None:
    level = os.environ.get("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    masking = PiiMaskingFilter()
    for name in ("", "app", "uvicorn", "uvicorn.error", "uvicorn.access", "httpx", "anthropic"):
        logger = logging.getLogger(name)
        logger.addFilter(masking)
        for handler in logger.handlers:
            handler.addFilter(masking)
    # The Anthropic SDK logs request bodies at DEBUG; keep it at WARNING whatever LOG_LEVEL says.
    logging.getLogger("anthropic").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
