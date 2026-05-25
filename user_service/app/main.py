from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.api.applications import router as api_router
from app.api.vacancies import router as vacancies_router
from app.kafka.producer import start_producer, stop_producer
from app.kafka.result_consumer import start_consumer, stop_consumer
from app.logging import setup_logging
from app.schemas.api import ErrorDetail, ErrorResponse
from app.ui import routes as ui_routes

setup_logging()

_TEMPLATES_DIR = Path(__file__).parent / "ui" / "templates"
_STATIC_DIR = Path(__file__).parent / "ui" / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    await start_producer()
    await start_consumer()
    yield
    await stop_consumer()
    await stop_producer()


app = FastAPI(title="HR User Service", lifespan=lifespan)

templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))
ui_routes.templates = templates

app.include_router(api_router)
app.include_router(vacancies_router)
app.include_router(ui_routes.router)

if _STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")


@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    if request.url.path.startswith("/api/"):
        body = ErrorResponse(error=ErrorDetail(code="NOT_FOUND", message="Resource not found"))
        return JSONResponse(status_code=404, content=body.model_dump())
    return templates.TemplateResponse("errors/404.html", {"request": request}, status_code=404)


@app.exception_handler(500)
async def internal_error_handler(request: Request, exc):
    if request.url.path.startswith("/api/"):
        body = ErrorResponse(error=ErrorDetail(code="INTERNAL_ERROR", message="Internal server error"))
        return JSONResponse(status_code=500, content=body.model_dump())
    return templates.TemplateResponse("errors/file_unavailable.html", {"request": request}, status_code=500)
