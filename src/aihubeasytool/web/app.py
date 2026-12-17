from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .. import indexing, jobs
from ..downloads import preview
from ..service import Service


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    files: list[str] = Field(default_factory=list)
    resources: list[str] = Field(default_factory=list)
    all: bool = False
    max_file_size: str | int | None = None


def create_app(service=None):
    service = service or Service()
    app = FastAPI(title="AI Hub 탐색기", docs_url=None, redoc_url=None)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]", "testserver"]
    )
    static = Path(__file__).with_name("static")
    app.mount("/static", StaticFiles(directory=static), name="static")

    @app.middleware("http")
    async def local_requests(request: Request, call_next):
        if request.method == "POST":
            origin = request.headers.get("origin")
            if request.headers.get("x-requested-with") != "AIHubDesk" or (
                origin and urlsplit(origin).netloc != request.headers.get("host")
            ):
                return JSONResponse({"detail": "로컬 탐색기에서 요청하세요."}, 403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' https://aihub.or.kr https://*.aihub.or.kr; connect-src 'self'; object-src 'none'; frame-ancestors 'none'"
        )
        return response

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({"detail": str(exc)}, 400)

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return JSONResponse({"detail": str(exc.args[0])}, 404)

    @app.exception_handler(RuntimeError)
    async def unavailable(request, exc):
        return JSONResponse({"detail": str(exc)}, 503)

    @app.get("/")
    def home():
        return FileResponse(static / "index.html")

    @app.get("/api/status")
    def status():
        return service.status()

    @app.get("/api/datasets")
    def search(q: str = "", page: int = Query(1, ge=1), kind: str = ""):
        return service.store.search(q, page, kind)

    @app.post("/api/sync")
    def sync():
        return service.sync()

    @app.get("/api/index")
    def index_status():
        return indexing.status(service)

    @app.post("/api/index")
    def index_batch():
        return indexing.start(service, limit=20, background=True)

    @app.get("/api/datasets/{key}")
    def info(key: str):
        return service.info(key)

    @app.get("/api/datasets/{key}/files")
    def files(key: str, refresh: bool = False):
        return service.listing(key, "files", refresh)

    @app.get("/api/datasets/{key}/resources")
    def resources(key: str, refresh: bool = False, check_size: bool = False):
        return service.listing(key, "resources", refresh, check_size)

    @app.post("/api/datasets/{key}/preview")
    def plan(key: str, body: Selection):
        return preview(service, key, body.model_dump())

    @app.post("/api/datasets/{key}/download", status_code=202)
    def start_download(key: str, body: Selection):
        return jobs.submit(service, key, body.model_dump(), background=True)

    @app.get("/api/jobs")
    def history():
        return {"items": jobs.history(service)}

    @app.post("/api/jobs/{job_id}/retry", status_code=202)
    def retry(job_id: str):
        return jobs.retry(service, job_id, background=True)

    return app
