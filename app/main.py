"""FastAPI app. Run with: uvicorn app.main:app"""

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartParser

from app import asr, config, pipeline, schemas, suggest

log = logging.getLogger("meant")
STATIC = Path(__file__).parent.parent / "static"
MAX_REQUEST_BYTES = config.MAX_AUDIO_BYTES + 256 * 1024  # room for the other fields

# Keep uploads in memory, so that audio is not written to a temporary file.
MultiPartParser.spool_max_size = MAX_REQUEST_BYTES


def _warm_up() -> None:
    """Load slow things early, so that the first request is not delayed."""
    try:
        if config.GEMINI_API_KEY:
            suggest.get_client()
        if not config.FAKE_ASR:
            asr.load_model()
    except Exception:
        log.exception("Start-up failed. Speech recognition may not be available.")


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(asyncio.to_thread(_warm_up))
    yield
    await task


app = FastAPI(title="Meant", lifespan=lifespan, docs_url=None, redoc_url=None)


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


@app.middleware("http")
async def limit_request_size(request: Request, call_next):
    length = request.headers.get("content-length", "")
    if request.method == "POST" and not length.isdigit():
        return _error(411, "The request has no length.")
    if length.isdigit() and int(length) > MAX_REQUEST_BYTES:
        return _error(413, "The audio clip is too large. The limit is 10 MB.")
    return await call_next(request)


@app.exception_handler(StarletteHTTPException)
async def http_error(_: Request, error: StarletteHTTPException):
    return _error(error.status_code, str(error.detail))


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, __: RequestValidationError):
    return _error(422, "The request is missing something or is not valid.")


@app.exception_handler(Exception)
async def unexpected_error(_: Request, __: Exception):
    return _error(500, "Something went wrong. Please try again.")


@app.get("/api/health")
async def health() -> schemas.HealthResponse:
    return schemas.HealthResponse(
        asr_ready=asr.is_ready(), gemini_configured=bool(config.GEMINI_API_KEY)
    )


def _parse_phrasebook(raw: str) -> list[str]:
    try:
        phrases = json.loads(raw or "[]")
    except ValueError:
        phrases = None
    if not isinstance(phrases, list) or not all(isinstance(p, str) for p in phrases):
        raise HTTPException(422, "The phrasebook must be a list of phrases.")
    return phrases


@app.post("/api/interpret")
async def interpret(
    audio: Annotated[UploadFile, File()],
    context: Annotated[str, Form()] = "",
    phrasebook: Annotated[str, Form()] = "[]",
) -> schemas.InterpretResponse:
    phrases = _parse_phrasebook(phrasebook)
    try:
        return await pipeline.interpret(await audio.read(), audio.filename or "", phrases, context)
    except asr.AudioError as error:
        raise HTTPException(400, str(error)) from None


@app.post("/api/sentences")
async def sentences(body: schemas.SentencesRequest) -> schemas.SentencesResponse:
    found, available = await suggest.suggest_sentences(
        body.sentence, body.hypotheses, body.phrasebook, body.context
    )
    return schemas.SentencesResponse(sentences=found, suggestions_available=available)


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
