"""
_logging.py — Centralized logging configuration for the TPD dashboard pipeline.

Usage:
    from pipeline.helpers._logging import get_logger

    logger = get_logger(__name__)
    logger.error("Something went wrong", exc_info=True)
"""

import logging
import sys


def get_logger(name: str) -> logging.Logger:
    """
    Get a logger instance with consistent formatting.

    Parameters
    ----------
    name : str
        Logger name (typically __name__)

    Returns
    -------
    logging.Logger
        Configured logger instance
    """
    logger = logging.getLogger(name)

    if not logger.handlers:
        logger.setLevel(logging.WARNING)
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        ))
        logger.addHandler(handler)

    return logger
