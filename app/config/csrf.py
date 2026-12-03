from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse

from app.config.settings import settings


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def extract_origin(url: str) -> str:
    try:
        parsed = urlsplit(url)

        if parsed.scheme not in {"http", "https"}:
            return ""

        if not parsed.hostname:
            return ""

        if parsed.username or parsed.password:
            return ""

        return f"{parsed.scheme}://{parsed.netloc}"

    except ValueError:
        return ""


async def csrf_protection(request: Request, call_next):
    if not settings.is_production:
        return await call_next(request)

    if request.method.upper() in SAFE_METHODS:
        return await call_next(request)

    expected_origin = settings.public_origin

    origin = request.headers.get("origin")
    referer = request.headers.get("referer")

    if origin is not None:
        received_origin = origin
    elif referer:
        received_origin = extract_origin(referer)
    else:
        received_origin = ""

    if (
        not expected_origin
        or received_origin != expected_origin
    ):
        return JSONResponse(
            status_code=403,
            content={
                "detail": "Request origin not allowed"
            },
        )

    return await call_next(request)