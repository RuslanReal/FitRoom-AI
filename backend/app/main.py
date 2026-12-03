import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import Settings
from .gemini import GeminiService, ServiceError
from .limits import LocalLimits, PHOTO_PATH, MAX_BODY, MAX_PHOTO
from .photos import prepare_photo
from .schemas import PhotoRequest, StylistReply, StylistRequest, TaskReply
from .tryon import TryOnService, routes
from .generation_guard import TryOnError

# Release constants are loaded with this application, never read from disk by /health.
BUILD_ID = "fitroom-backend-13.1"
API_CONTRACT = 2

def create_app(settings=None, service=None, tryon=None):
    settings = settings if settings is not None else Settings.load()
    stylist = service if service is not None else GeminiService(settings)
    # SDK diagnostics must not expose conversations, credentials or upstream error payloads.
    for name in ("google_genai", "httpx2", "httpcore2", "python_multipart"):
        logger = logging.getLogger(name)
        if not any(isinstance(h, logging.NullHandler) for h in logger.handlers):
            logger.addHandler(logging.NullHandler())
        logger.propagate = False

    tryon = tryon or TryOnService(settings)
    app = FastAPI(title="FitRoom AI local backend", docs_url=None, redoc_url=None, lifespan=tryon.lifespan)
    app.include_router(routes(tryon))
    app.add_middleware(LocalLimits, settings=settings)
    hosts = ["localhost", "127.0.0.1"]
    if settings.lan_host:
        hosts.append(settings.lan_host)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_, exc):
        return JSONResponse({"detail": "invalid_request"}, 422)

    @app.exception_handler(ServiceError)
    async def unavailable(_, exc):
        return JSONResponse({"detail": exc.code}, exc.status,
                             headers={"Retry-After": exc.retry_after} if exc.retry_after else None)

    @app.exception_handler(TryOnError)
    async def tryon_error(_, exc):
        return JSONResponse({"detail":exc.code}, exc.status, headers={"Cache-Control":"no-store"})

    @app.get("/health")
    async def health():
        return {"status": "ok", "build": BUILD_ID, "api_contract": API_CONTRACT, "tryon_geometry": 1,
                "stylist_context_version": 2}

    @app.post("/api/ai/stylist", response_model=TaskReply | StylistReply)
    async def reply(request: StylistRequest):
        return await stylist.reply(request)

    @app.post(PHOTO_PATH, response_model=TaskReply | StylistReply)
    async def photo_reply(request: Request):
        body = await request.body()
        size = int.from_bytes(body[:4], "big")
        if not 0 < size <= MAX_BODY or len(body) <= 4 + size:
            raise ServiceError(422, "invalid_photo_request")
        if len(body) - size - 4 > MAX_PHOTO:
            raise ServiceError(413, "photo_too_large")
        try:
            data = PhotoRequest.model_validate_json(body[4:4 + size])
            image = await run_in_threadpool(prepare_photo, body[4 + size:])
        except (ValueError, OSError):
            raise ServiceError(422, "invalid_photo") from None
        return await stylist.reply(data, image)

    return app


app = create_app()
