from __future__ import annotations

from fastapi import Request

from animstudio.context import AppContext


def ctx(request: Request) -> AppContext:
    return request.app.state.ctx
