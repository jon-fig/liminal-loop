"""Alias module for failure records."""

from .memory import *  # noqa: F401,F403
from .memory import FailureRecord, CrossingFailureRecord, AttemptFailureRecord

__all__ = ["FailureRecord", "CrossingFailureRecord", "AttemptFailureRecord"]