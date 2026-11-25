"""Structured tool errors: the model gets a code + plain-language message + optional suggestion."""

from __future__ import annotations


class ToolError(Exception):
    def __init__(self, code: str, message: str, suggestion: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.suggestion = suggestion

    def to_dict(self) -> dict:
        out = {"ok": False, "error_code": self.code, "message": self.message}
        if self.suggestion:
            out["suggestion"] = self.suggestion
        return out
