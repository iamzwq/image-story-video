"""网页后台返回给浏览器的错误。"""
from __future__ import annotations


class HttpError(Exception):
    def __init__(self, status: int, message: str, code: str = "") -> None:
        super().__init__(message)
        self.status, self.message, self.code = status, message, code
