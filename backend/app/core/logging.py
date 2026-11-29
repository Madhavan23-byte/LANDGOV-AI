"""
LandGov AI — Centralized Structured Logging Configuration.

Provides a consistent, timestamped, severity-tagged log format across all
backend modules. Log level is controlled by the LOG_LEVEL setting.

References:
    - Phase 0: docs/phase-0/security_and_risk_assessment.md (RSK-007)
    - No secrets, credentials, or document content may appear in logs.
"""

import logging
import sys
from typing import Optional


def setup_logging(log_level: str = "INFO", app_name: str = "LandGov AI") -> None:
    """Configure the root logger with a standard format.

    Args:
        log_level: Minimum severity level (DEBUG, INFO, WARNING, ERROR, CRITICAL).
        app_name: Application identifier included in log prefix.
    """
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(numeric_level)
    console_handler.setFormatter(formatter)

    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)

    # Avoid duplicate handlers on repeated calls
    if not root_logger.handlers:
        root_logger.addHandler(console_handler)

    # Suppress noisy third-party loggers in non-DEBUG modes
    if numeric_level > logging.DEBUG:
        logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
        logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

    logging.getLogger(app_name).info(
        "Logging configured: level=%s", log_level.upper()
    )


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """Return a named logger for the calling module.

    Args:
        name: Logger name, typically __name__ of the calling module.

    Returns:
        A configured logging.Logger instance.
    """
    return logging.getLogger(name or "landgov_ai")
