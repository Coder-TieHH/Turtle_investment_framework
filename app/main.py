"""FastAPI entrypoint for the local, evidence-first Turtle Agent."""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated
from uuid import UUID

import requests
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.database import Database
from app.documents import ArtifactStore
from app.evidence import is_whitelisted_url
from app.schemas import (AnalysisCreate, CalculationCreate, ClaimCreate, FactCreate,
                         ProviderSettings, ReviewCreate, ScreeningCreate, SourceCreate)
from app.screening import run_screening
from app.services import AnalysisService, detect_market
from app.turtle import TurtleSnapshot


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")
RUNTIME_ROOT = Path(os.getenv("TURTLE_AGENT_HOME", PROJECT_ROOT / ".turtle-agent"))


def make_services() -> tuple[Database, ArtifactStore, AnalysisService]:
    database = Database(RUNTIME_ROOT / "turtle_agent.sqlite3")
    database.initialize()
    artifacts = ArtifactStore(RUNTIME_ROOT / "artifacts")
    return database, artifacts, AnalysisService(database, artifacts)


@asynccontextmanager
async def lifespan(app: FastAPI):
    database, artifacts, service = make_services()
    app.state.db, app.state.artifacts, app.state.analysis_service = database, artifacts, service
    yield


app = FastAPI(title="Turtle Investment Agent", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
                   allow_credentials=False, allow_methods=["*"], allow_headers=["*"])


def db(request: Request) -> Database:
    return request.app.state.db


def service(request: Request) -> AnalysisService:
    return request.app.state.analysis_service


def get_run_or_404(database: Database, run_id: UUID) -> dict:
    run = database.get_run(run_id)
    if not run:
        raise HTTPException(404, "分析任务不存在")
    return run


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "mode": "local-single-user", "bind": "127.0.0.1"}


@app.get("/api/analyses")
def list_analyses(request: Request) -> list[dict]:
    return db(request).list_runs()


@app.post("/api/analyses", status_code=201)
def create_analysis(payload: AnalysisCreate, request: Request) -> dict:
    market = detect_market(payload.stock_code)
    run = db(request).create_run(stock_code=payload.stock_code, market=market.value,
                                 holding_channel=payload.holding_channel, prompt=payload.prompt)
    return run


@app.get("/api/analyses/{run_id}")
def analysis_detail(run_id: UUID, request: Request) -> dict:
    database = db(request)
    run = get_run_or_404(database, run_id)
    return {"run": run, "sources": database.list_sources(run_id), "evidence": database.list_evidence(run_id),
            "facts": database.list_facts(run_id), "calculations": database.list_calculations(run_id),
            "claims": database.list_claims(run_id), "reviews": database.list_reviews(run_id),
            "turtle_snapshot": database.latest_turtle_snapshot(run_id),
            "qualitative_research": database.latest_research_output(run_id, "qualitative")}


@app.post("/api/analyses/{run_id}/sources/upload", status_code=201)
async def upload_source(run_id: UUID, request: Request, file: Annotated[UploadFile, File(...)]) -> dict:
    get_run_or_404(db(request), run_id)
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "首版只接受 PDF 一手披露文件")
    try:
        source = service(request).add_uploaded_pdf(run_id, file.filename or "source.pdf", file.file, title=file.filename)
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc
    return source


@app.post("/api/analyses/{run_id}/sources/web", status_code=201)
def capture_web_source(run_id: UUID, payload: SourceCreate, request: Request) -> dict:
    """Fetch only an allowlisted first-party URL, then preserve a local snapshot."""
    run = get_run_or_404(db(request), run_id)
    if not payload.url:
        raise HTTPException(422, "网页来源必须提供 URL")
    policy = is_whitelisted_url(run["market"], payload.url)
    if not policy.ok:
        raise HTTPException(422, policy.reason)
    try:
        response = requests.get(payload.url, timeout=30, allow_redirects=False,
                                headers={"User-Agent": "Turtle-Investment-Agent/0.1 research snapshot"})
        response.raise_for_status()
        if len(response.content) > 10 * 1024 * 1024:
            raise ValueError("网页快照超过 10 MB 上限")
        if "pdf" in response.headers.get("content-type", "").lower() or payload.url.lower().split("?", 1)[0].endswith(".pdf"):
            return service(request).add_downloaded_pdf(run_id, url=payload.url, title=payload.title, content=response.content)
        return service(request).add_web_source(run_id, kind=payload.kind.value, url=payload.url, title=payload.title,
                                               captured_at=(payload.captured_at or datetime.now().astimezone()).isoformat(), content=response.content)
    except (requests.RequestException, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/analyses/{run_id}/facts", status_code=201)
def create_fact(run_id: UUID, payload: FactCreate, request: Request) -> dict:
    get_run_or_404(db(request), run_id)
    try:
        return service(request).add_fact(run_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/analyses/{run_id}/calculations", status_code=201)
def create_calculation(run_id: UUID, payload: CalculationCreate, request: Request) -> dict:
    get_run_or_404(db(request), run_id)
    calculation = db(request).add_calculation(run_id, payload.model_dump())
    service(request).refresh_gate(run_id)
    return calculation


@app.post("/api/analyses/{run_id}/claims", status_code=201)
def create_claim(run_id: UUID, payload: ClaimCreate, request: Request) -> dict:
    get_run_or_404(db(request), run_id)
    return service(request).add_claim(run_id, payload.model_dump())


@app.put("/api/analyses/{run_id}/turtle-snapshot", status_code=201)
def save_turtle_snapshot(run_id: UUID, payload: TurtleSnapshot, request: Request) -> dict:
    get_run_or_404(db(request), run_id)
    try:
        return service(request).save_turtle_snapshot(run_id, payload.model_dump(mode="json"))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/analyses/{run_id}/turtle-preview")
def turtle_preview(run_id: UUID, request: Request) -> dict:
    get_run_or_404(db(request), run_id)
    try:
        return service(request).turtle_preview(run_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/analyses/{run_id}/turtle-snapshot/from-tushare", status_code=201)
def build_tushare_snapshot(run_id: UUID, request: Request) -> dict:
    get_run_or_404(db(request), run_id)
    try:
        return service(request).build_tushare_snapshot(run_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/analyses/{run_id}/draft-report")
def create_draft_report(run_id: UUID, request: Request) -> dict:
    get_run_or_404(db(request), run_id)
    try:
        path = service(request).generate_draft_report(run_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"status": "draft", "report_url": f"/api/analyses/{run_id}/draft-report", "path": str(path)}


@app.get("/api/analyses/{run_id}/draft-report")
def download_draft_report(run_id: UUID, request: Request):
    get_run_or_404(db(request), run_id)
    path = request.app.state.artifacts.draft_report_path(run_id)
    if not path.exists():
        raise HTTPException(404, "尚未生成报告草稿")
    return FileResponse(path, media_type="text/markdown", filename=f"turtle-draft-{run_id}.md")


@app.post("/api/analyses/{run_id}/analyze", status_code=202)
def run_model_analysis(run_id: UUID, request: Request, background_tasks: BackgroundTasks) -> dict:
    get_run_or_404(db(request), run_id)
    background_tasks.add_task(service(request).run_model_analysis, run_id)
    return {"status": "queued", "message": "主模型提取和独立证据复核已排队。"}


@app.post("/api/analyses/{run_id}/tushare-facts")
def import_tushare_facts(run_id: UUID, request: Request) -> dict:
    get_run_or_404(db(request), run_id)
    try:
        return service(request).import_tushare_atomic_facts(run_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/analyses/{run_id}/collect-tushare", status_code=202)
def collect_tushare(run_id: UUID, request: Request, background_tasks: BackgroundTasks) -> dict:
    get_run_or_404(db(request), run_id)
    background_tasks.add_task(service(request).collect_tushare_data, run_id)
    return {"status": "queued", "message": "Tushare 数据采集已排队。"}


@app.post("/api/analyses/{run_id}/run-full", status_code=202)
def run_full_research(run_id: UUID, request: Request, background_tasks: BackgroundTasks) -> dict:
    get_run_or_404(db(request), run_id)
    background_tasks.add_task(service(request).run_full_research, run_id)
    return {"status": "queued", "message": "完整龟龟研究已排队：数据、六维研究、计算与报告草稿。"}


@app.post("/api/analyses/{run_id}/research/official-sources", status_code=202)
def research_official_sources(run_id: UUID, request: Request, background_tasks: BackgroundTasks) -> dict:
    """Use the configured model to plan a bounded search for unresolved items."""
    get_run_or_404(db(request), run_id)
    background_tasks.add_task(service(request).run_official_research, run_id)
    return {"status": "queued", "message": "模型将仅检索白名单中的官方资料，并保存本地快照供后续复核。"}


@app.post("/api/analyses/{run_id}/research/followups", status_code=202)
def run_research_followups(run_id: UUID, request: Request, background_tasks: BackgroundTasks) -> dict:
    """Resolve the first-pass model's verification to-dos in one safe loop."""
    get_run_or_404(db(request), run_id)
    background_tasks.add_task(service(request).run_model_followups, run_id)
    return {"status": "queued", "message": "将根据首轮模型研究的待办补充官方资料，并重新执行受限研究。"}


@app.get("/api/analyses/{run_id}/qualitative-report")
def download_qualitative_report(run_id: UUID, request: Request):
    get_run_or_404(db(request), run_id)
    path = request.app.state.artifacts.qualitative_report_path(run_id)
    if not path.exists():
        raise HTTPException(404, "尚未生成六维商业质量报告")
    return FileResponse(path, media_type="text/markdown", filename=f"qualitative-{run_id}.md")


@app.post("/api/analyses/{run_id}/research/review", status_code=201)
def review_research(run_id: UUID, payload: ReviewCreate, request: Request) -> dict:
    output = db(request).latest_research_output(run_id, "qualitative")
    if not output:
        raise HTTPException(404, "尚未生成模型研究建议")
    review = db(request).add_review(run_id, "research_output", output["id"], payload.decision.value, payload.reason)
    if payload.decision.value in {"approve", "waive"} and db(request).latest_turtle_snapshot(run_id):
        db(request).update_run(run_id, gate_status="ready", status="ready_for_review")
        db(request).add_event(run_id, "info", "review", "整份模型研究建议已人工确认；可锁定正式报告。")
    return review


@app.post("/api/analyses/{run_id}/claims/{claim_id}/review", status_code=201)
def review_claim(run_id: UUID, claim_id: UUID, payload: ReviewCreate, request: Request) -> dict:
    database = db(request)
    if not any(claim["id"] == str(claim_id) for claim in database.list_claims(run_id)):
        raise HTTPException(404, "声明不存在")
    review = database.add_review(run_id, "claim", claim_id, payload.decision.value, payload.reason)
    service(request).refresh_gate(run_id)
    return review


@app.post("/api/analyses/{run_id}/finalize")
def finalize(run_id: UUID, request: Request) -> dict:
    try:
        report_path = service(request).finalize(run_id)
    except PermissionError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"status": "finalized", "report_url": f"/api/analyses/{run_id}/report", "path": str(report_path)}


@app.get("/api/analyses/{run_id}/report")
def download_report(run_id: UUID, request: Request):
    path = request.app.state.artifacts.report_path(run_id)
    if not path.exists():
        raise HTTPException(404, "正式报告尚未生成")
    return FileResponse(path, media_type="text/markdown", filename=f"turtle-report-{run_id}.md")


@app.post("/api/analyses/{run_id}/validation-diagnostics")
def create_validation_diagnostics(run_id: UUID, request: Request) -> dict:
    get_run_or_404(db(request), run_id)
    path = service(request).write_validation_diagnostics(run_id)
    return {"status": "created", "download_url": f"/api/analyses/{run_id}/validation-diagnostics", "path": str(path)}


@app.get("/api/analyses/{run_id}/validation-diagnostics")
def download_validation_diagnostics(run_id: UUID, request: Request):
    get_run_or_404(db(request), run_id)
    path = request.app.state.artifacts.validation_diagnostics_path(run_id)
    if not path.exists():
        raise HTTPException(404, "尚未生成证据校验问题清单")
    return FileResponse(path, media_type="text/markdown", filename=f"validation-diagnostics-{run_id}.md")


@app.get("/api/analyses/{run_id}/events")
async def events(run_id: UUID, request: Request):
    get_run_or_404(db(request), run_id)

    async def stream():
        last_id = 0
        while True:
            if await request.is_disconnected():
                return
            rows = db(request).events_after(run_id, last_id)
            for row in rows:
                last_id = row["id"]
                yield f"id: {last_id}\nevent: progress\ndata: {json.dumps(row, ensure_ascii=False)}\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/api/settings/model")
def get_model_settings(request: Request) -> dict:
    return db(request).get_setting("model") or ProviderSettings().model_dump()


@app.put("/api/settings/model")
def save_model_settings(payload: ProviderSettings, request: Request) -> dict:
    # Keys are deliberately referenced by environment-variable name, never stored in SQLite.
    value = payload.model_dump()
    db(request).set_setting("model", value)
    return value


@app.get("/api/screenings")
def list_screenings(request: Request) -> list[dict]:
    return db(request).list_screenings()


@app.post("/api/screenings", status_code=202)
def create_screening(payload: ScreeningCreate, request: Request, background_tasks: BackgroundTasks) -> dict:
    record = db(request).create_screening(payload.model_dump())
    background_tasks.add_task(
        run_screening,
        db(request),
        record["id"],
        payload.model_dump(),
        PROJECT_ROOT,
        RUNTIME_ROOT,
    )
    return record


@app.get("/api/screenings/{screening_id}")
def screening_detail(screening_id: UUID, request: Request) -> dict:
    result = db(request).get_screening(screening_id)
    if not result:
        raise HTTPException(404, "选股任务不存在")
    return result


@app.get("/")
def root() -> HTMLResponse:
    return HTMLResponse("""<!doctype html><html><body><h1>Turtle Investment Agent</h1><p>Frontend is not built. Run <code>npm install && npm run dev</code> in <code>web/</code>.</p></body></html>""")
