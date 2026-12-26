"""Error types for pylikec4."""

from __future__ import annotations


class LikeC4Error(Exception):
    """Base class for all pylikec4 errors."""


class ParseError(LikeC4Error):
    """Raised when LikeC4 source text has invalid syntax."""

    def __init__(
        self,
        message: str,
        *,
        source: str | None = None,
        line: int | None = None,
        col: int | None = None,
    ) -> None:
        self.message = message
        self.source = source
        self.line = line
        self.col = col
        where = ""
        if source:
            where = source
        if line is not None:
            where += f":{line}" if where else f"line {line}"
            if col is not None:
                where += f":{col}"
        super().__init__(f"{where}: {message}" if where else message)


class ModelError(LikeC4Error):
    """Raised when the parsed source cannot form a valid model or view."""


class ViewError(ModelError):
    """Raised when a view cannot be found or evaluated."""
