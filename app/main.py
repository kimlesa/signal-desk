import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager

import joblib
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.model import MAX_LENGTH, predict, validate_text
from pipeline.store import ROOT, load_release

logger = logging.getLogger("uvicorn.error")


class PredictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(strict=True, min_length=1, max_length=MAX_LENGTH)

    @field_validator("text")
    @classmethod
    def clean(cls, text):
        return validate_text(text)


class PredictResponse(BaseModel):
    category: str
    confidence: float
    manual_review: bool
    version: str
    request_id: str


@asynccontextmanager
async def lifespan(app):
    directory, metadata = load_release()
    app.state.model = joblib.load(directory / "model.joblib")
    app.state.release = metadata
    yield


app = FastAPI(title="Signal Desk", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def request_log(request: Request, call_next):
    request.state.request_id = str(uuid.uuid4())
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = request.state.request_id
        return response
    finally:
        if request.url.path == "/predict":
            event = {"request_id": request.state.request_id, "status": status,
                     "version": request.app.state.release["version"],
                     "latency_ms": round((time.perf_counter() - start) * 1000, 3),
                     "input_chars": getattr(request.state, "input_chars", None),
                     "category": getattr(request.state, "category", None),
                     "manual_review": getattr(request.state, "manual_review", None)}
            logger.info(json.dumps(event, ensure_ascii=False))
            log_path = os.getenv("SIGNAL_LOG")
            if log_path:
                with open(log_path, "a", encoding="utf-8") as handle:
                    handle.write(json.dumps(event, ensure_ascii=False) + "\n")


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse(status_code=422, content={"detail":
                        "Provide a non-empty text string of at most 500 characters.",
                        "request_id": request.state.request_id})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/version")
def version():
    return app.state.release


@app.post("/predict", response_model=PredictResponse)
def classify(body: PredictRequest, request: Request):
    result = predict(app.state.model, body.text)
    request.state.input_chars = len(body.text)
    request.state.category = result["category"]
    request.state.manual_review = result["manual_review"]
    return {**result, "version": app.state.release["version"],
            "request_id": request.state.request_id}


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(ROOT / "app" / "dashboard.html")
