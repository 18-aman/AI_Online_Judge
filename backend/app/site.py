"""Loopback deployment entry point serving a same-origin SPA and API."""
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from app.main import app as api

dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
site = FastAPI(openapi_url=None)


@site.middleware("http")
async def headers(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH"):
        length = request.headers.get("content-length", "")
        if not length.isdecimal() or len(length) > 9 or int(length) > 2_000_000:
            return JSONResponse({"detail": "Request body too large or missing length"}, status_code=413)
    response = await call_next(request)
    response.headers.update({
        "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; worker-src 'self' blob:; font-src 'self' data:",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "microphone=(), camera=(), geolocation=()",
        "Cache-Control": "no-store" if request.url.path.startswith("/api/") else "no-cache",
    })
    return response


site.mount("/api", api)
site.mount("/assets", StaticFiles(directory=dist / "assets"))
site.mount("/monaco", StaticFiles(directory=dist / "monaco"))


@site.get("/{route:path}")
def shell(route: str):
    return FileResponse(dist / "index.html")
