"""Alias for :mod:`pylikec4.lint`."""

from .lint import *  # noqa: F401,F403
from .lint import LintViolation, lint, lint_project

__all__ = ["LintViolation", "lint", "lint_project"]
