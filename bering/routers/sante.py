"""`GET /health` : l'API répond-elle, et la base aussi ? (Rien de plus en public.)"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

router = APIRouter()


@router.get("/health")
async def sante(request: Request) -> JSONResponse:
    ctx = request.app.state.ctx
    try:
        async with ctx.sessions() as session:
            await session.execute(text("SELECT 1"))
        base = True
    except Exception:
        base = False
    return JSONResponse({"status": "ok" if base else "degrade", "base": base},
                        status_code=200 if base else 503)
