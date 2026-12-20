"""AgentCut 本地 HTTP 服务。

三层：
  · /api/*   —— 与 CLI 共用 agentcut.services；
  · /api/jobs/{id}/events —— SSE 长任务进度，可回放、可取消；
  · /（静态）—— web/ 存在时托管前端，否则返回服务信息。

所有业务端点都用同步函数，FastAPI 会放进线程池；阻塞的 Concat/ASR/渲染
不会卡住事件循环。
"""

from __future__ import annotations

import json
import os
import queue
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, quote, unquote, urlparse

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from .. import __version__
from ..adapter import ConcatError
from ..assemble import AssemblyError
from ..eval import annotate
from ..ir import PlanError
from ..regen import RegenError
from ..services import cut as cut_service
from ..services import library as library_service
from ..services import models as models_service
from ..services import quality as quality_service
from ..services import project as project_service
from ..services import script as script_service
from ..services import timeline as timeline_service
from ..services.config import Settings
from ..services.jobs import TERMINAL, Job, JobManager, job_log

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WEB_DIR = PROJECT_ROOT / "web" / "dist"
FALLBACK_WEB_DIR = PROJECT_ROOT / "web"


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class IndexRequest(CamelModel):
    source: str
    threshold: float = 27.0
    min_len: int = 15
    reindex: bool = False
    asr: bool = True
    asr_model: str = "base"
    asr_lang: str | None = None
    embed: bool = True


class ScriptParseRequest(CamelModel):
    path: str | None = None
    text: str | None = None
    out: str | None = None


class QueryRequest(CamelModel):
    units: dict[str, Any] | None = None
    path: str | None = None
    project: dict[str, Any] | None = None
    max_candidates: int = 8
    out: str | None = None


class RankRequest(CamelModel):
    plan: dict[str, Any] | None = None
    path: str | None = None
    n: int = 8
    top: int = 3
    weights: str | None = None
    no_semantic: bool = False
    out: str | None = None


class AssembleRequest(CamelModel):
    plan: dict[str, Any] | None = None
    path: str | None = None
    name: str = "script-cut"
    n: int = 12
    weights: str | None = None
    no_semantic: bool = False
    captions: bool = True
    caption_style: str = "lecture"
    out: str | None = None
    report: str | None = None


class BuildRequest(CamelModel):
    plan: dict[str, Any] | None = None
    path: str | None = None
    name: str | None = None
    location: str | None = None
    export: bool = True


class PreflightRequest(CamelModel):
    plan: dict[str, Any] | None = None
    path: str | None = None
    name: str | None = None
    location: str | None = None


class ExportRequest(CamelModel):
    folder: str
    output: str | None = None
    width: int | None = None
    height: int | None = None
    fps: int | None = None
    # None=自动分段（>10 分钟按 5 分钟一段），0=不分段，>0=指定段长
    segment_sec: float | None = None
    resume: bool = True
    keep_parts: bool = False
    # 并行渲染的段数，1=串行；每个 worker 独立 Concat 进程
    workers: int = 1


class DiffRequest(CamelModel):
    a: dict[str, Any] | None = None
    a_path: str | None = None
    b: dict[str, Any] | None = None
    b_path: str | None = None
    reject: list[int] = Field(default_factory=list)


class LockRequest(CamelModel):
    plan: dict[str, Any] | None = None
    path: str | None = None
    units: list[int]
    unlock: bool = False
    out: str | None = None


class RegenRequest(CamelModel):
    base: dict[str, Any] | None = None
    base_path: str | None = None
    query_plan: dict[str, Any] | None = None
    query_path: str | None = None
    units: list[int]
    shot_id: int | None = None
    out: str | None = None
    report_path: str | None = None
    weights: str | None = None
    n: int = 12
    no_semantic: bool = False
    force: bool = False


class PlanLoadRequest(CamelModel):
    path: str
    strict: bool = True


class PlanSaveRequest(CamelModel):
    plan: dict[str, Any]
    path: str


class MergeDiffRequest(CamelModel):
    base: dict[str, Any] | None = None
    base_path: str | None = None
    next_plan: dict[str, Any] | None = None
    next_path: str | None = None
    reject: list[int] = Field(default_factory=list)


class ProxyRequest(CamelModel):
    plan: dict[str, Any] | None = None
    path: str | None = None
    width: int = 480
    fps: int = 15
    crf: int = 30
    name: str | None = None
    location: str | None = None


class CutRequest(CamelModel):
    media: str
    style: str = "lecture"
    reindex: bool = False
    asr_model: str = "base"
    asr_lang: str | None = None
    min_silence: float | None = None
    fillers: bool = True
    repetition: bool = True
    keep: list[str] = Field(default_factory=list)
    captions: bool = True


class CutRunRequest(CutRequest):
    name: str | None = None
    location: str | None = None
    export: bool = True
    max_remove: float = 0.4
    force: bool = False


class ProjectNewRequest(CamelModel):
    parent: str
    name: str = "未命名项目"
    timeline: dict[str, Any] | None = None
    width: int = 1920
    height: int = 1080
    fps: float = 30
    material_root: str | None = None
    ui: dict[str, Any] | None = None


class ProjectOpenRequest(CamelModel):
    package: str
    strict: bool = True


class ProjectSaveRequest(CamelModel):
    package: str
    timeline: dict[str, Any]
    ui: dict[str, Any] | None = None
    meta: dict[str, Any] | None = None
    snapshot: bool = False
    keep: int = project_service.SNAPSHOT_KEEP


class ProjectSaveAsRequest(CamelModel):
    package: str
    target_dir: str
    name: str | None = None


class ProjectSnapshotRequest(CamelModel):
    package: str
    timeline: dict[str, Any] | None = None
    ui: dict[str, Any] | None = None
    keep: int = project_service.SNAPSHOT_KEEP


class ProjectRecoverRequest(CamelModel):
    package: str
    snapshot: str | None = None
    target_dir: str | None = None


class ProjectRelinkRequest(CamelModel):
    package: str
    mapping: dict[str, str]


class ProjectPathRequest(CamelModel):
    package: str


class ProjectImportRequest(CamelModel):
    source: str
    name: str | None = None
    parent: str | None = None


class MusicScanRequest(CamelModel):
    dir: str | None = None
    refresh: bool = True


def _pick(doc: Any, path: str | None, label: str) -> Any:
    if doc is not None:
        return doc
    if path:
        return path
    raise HTTPException(400, f"需要 {label} 或 {label}Path")


def _cut_kwargs(req: CutRequest) -> dict:
    return {
        "style": req.style,
        "reindex": req.reindex,
        "asr_model": req.asr_model,
        "asr_lang": req.asr_lang,
        "min_silence": req.min_silence,
        "use_fillers": req.fillers,
        "use_repetition": req.repetition,
        "keep_ids": set(req.keep) or None,
        "captions": req.captions,
    }


def _sse(event: dict) -> str:
    data = event.get("data")
    payload = data if isinstance(data, str) else json.dumps(
        data, ensure_ascii=False)
    return f"event: {event.get('event', 'message')}\ndata: {payload}\n\n"


class _TokenMiddleware:
    """桌面壳用的一次性 token 校验。

    只拦 `/api/*`；静态资源与 `/annotate` 不拦。支持请求头
    `X-AgentCut-Token` 与查询参数 `token`（EventSource / `<video>` 无法
    自定义请求头，只能用查询参数）。
    """

    def __init__(self, app, token: str):
        self.app = app
        self.token = token

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or not scope.get("path", "").startswith("/api"):
            return await self.app(scope, receive, send)

        headers = dict(scope.get("headers") or [])
        supplied = headers.get(b"x-agentcut-token", b"").decode(
            "utf-8", "ignore")
        if not supplied:
            query = parse_qs(scope.get("query_string", b"").decode(
                "utf-8", "ignore"))
            supplied = (query.get("token") or [""])[0]
        if supplied != self.token:
            body = b'{"detail":"invalid token"}'
            await send({
                "type": "http.response.start",
                "status": 401,
                "headers": [(b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode())],
            })
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)


def create_app(settings: Settings | None = None,
               web_dir: str | Path | None = None,
               token: str | None = None) -> FastAPI:
    app = FastAPI(title="AgentCut", version=__version__,
                  description="本地 AI 剪辑服务：素材库、脚本装配、时间线与导出")
    app.state.settings = settings or Settings()
    app.state.jobs = JobManager(
        state_path=app.state.settings.library_home() / "jobs.json")
    if token:
        app.add_middleware(_TokenMiddleware, token=token)

    def jobs() -> JobManager:
        return app.state.jobs

    # ---------------------------------------------------------------- 任务工厂
    # 每个任务类型注册一个「参数 → 执行函数」工厂；重启后按 jobs.json
    # 里的 params 重建，用于失败/中断重试。

    builders: dict[str, Callable[[dict], Callable[[Job], Any]]] = {}

    def target_of(kind: str, params: dict) -> Callable[[Job], Any]:
        factory = builders.get(kind)
        if factory is None:
            raise HTTPException(500, f"任务类型未注册：{kind}")
        return factory(params)

    def register_builders() -> None:
        s: Settings = app.state.settings

        def library_index(p: dict):
            req = IndexRequest(**p)

            def target(job: Job) -> dict:
                return library_service.index(
                    req.source, s, threshold=req.threshold,
                    min_len=req.min_len, reindex=req.reindex, asr=req.asr,
                    asr_model=req.asr_model, asr_lang=req.asr_lang,
                    do_embed=req.embed, log=job_log(job))
            return target

        def library_cards(_p: dict):
            def target(job: Job) -> dict:
                return library_service.cards(s, refresh=True, log=job_log(job))
            return target

        def script_assemble(p: dict):
            req = AssembleRequest(**p)
            src = _pick(req.plan, req.path, "plan")

            def target(job: Job) -> dict:
                return script_service.assemble(
                    src, s, name=req.name, n=req.n, weights=req.weights,
                    no_semantic=req.no_semantic, captions=req.captions,
                    caption_style=req.caption_style, out=req.out,
                    report=req.report, log=job_log(job))
            return target

        def project_build(p: dict):
            req = BuildRequest(**p)
            src = _pick(req.plan, req.path, "plan")

            def target(job: Job) -> dict:
                job.log(f"准备构建 {req.name or 'IR 工程'}")
                return timeline_service.build(
                    s, src, name=req.name, location=req.location,
                    export=req.export, log=job_log(job))
            return target

        def project_export(p: dict):
            req = ExportRequest(**p)

            def target(job: Job) -> dict:
                return timeline_service.export(
                    s, req.folder, output=req.output, width=req.width,
                    height=req.height, fps=req.fps,
                    segment_sec=req.segment_sec, resume=req.resume,
                    keep_parts=req.keep_parts, workers=req.workers,
                    log=job_log(job))
            return target

        def project_proxy(p: dict):
            req = ProxyRequest(**p)
            src = _pick(req.plan, req.path, "plan")

            def target(job: Job) -> dict:
                return timeline_service.proxy(
                    s, src, width=req.width, fps=req.fps, crf=req.crf,
                    name=req.name, location=req.location, log=job_log(job))
            return target

        def cut_analyze(p: dict):
            req = CutRequest(**p)

            def target(job: Job) -> dict:
                analysis = cut_service.analyze(
                    req.media, s, **_cut_kwargs(req), log=job_log(job))
                return {"analysis": cut_service.analysis_dict(analysis),
                        "hasWords": bool(analysis.words)}
            return target

        def cut_run(p: dict):
            req = CutRunRequest(**p)

            def target(job: Job) -> dict:
                return cut_service.run(
                    req.media, s, **_cut_kwargs(req),
                    max_remove=req.max_remove, force=req.force,
                    name=req.name, location=req.location, export=req.export,
                    log=job_log(job))
            return target

        def models_ensure(p: dict):
            model_id = str(p.get("model_id") or "")

            def target(job: Job) -> dict:
                return models_service.ensure_model(
                    model_id, s, log=job_log(job), progress=job.set_progress)
            return target

        def library_reindex(_p: dict):
            def target(job: Job) -> dict:
                return models_service.reindex(
                    s, log=job_log(job), progress=job.set_progress)
            return target

        def music_scan(p: dict):
            def target(job: Job) -> dict:
                return models_service.scan_music_dir(
                    s, folder=p.get("dir"), refresh=bool(p.get("refresh", True)),
                    log=job_log(job), progress=job.set_progress)
            return target

        builders.update({
            "library.index": library_index,
            "library.cards": library_cards,
            "library.reindex": library_reindex,
            "script.assemble": script_assemble,
            "project.build": project_build,
            "project.export": project_export,
            "project.proxy": project_proxy,
            "cut.analyze": cut_analyze,
            "cut.run": cut_run,
            "models.ensure": models_ensure,
            "music.scan": music_scan,
        })
        # 同一个工厂同时交给 JobManager，重启恢复的任务才能重试。
        for kind, factory in builders.items():
            jobs().register(kind, factory)

    register_builders()

    def find_job(job_id: str) -> Job:
        job = jobs().get(job_id)
        if job is None:
            raise HTTPException(404, f"任务不存在：{job_id}")
        return job

    # ---------------------------------------------------------------- 诊断

    @app.get("/api/health")
    def health() -> dict:
        s: Settings = app.state.settings
        return {
            "name": "AgentCut",
            "version": __version__,
            "home": str(s.library_home()),
            "location": s.location,
            "concat": s.concat_bin,
        }

    @app.get("/api/doctor")
    def doctor() -> dict:
        return library_service.doctor(app.state.settings)

    @app.get("/api/probe")
    def probe(path: str = Query(..., description="素材文件路径")) -> dict:
        return library_service.probe(app.state.settings, path)

    @app.get("/api/media/stream")
    def media_stream(path: str = Query(..., description="已登记素材或工程产物")):
        p = Path(path)
        if not p.is_file():
            raise HTTPException(404, f"文件不存在：{path}")
        if not library_service.allowed_media(p, app.state.settings):
            raise HTTPException(403, "只允许预览素材库已登记的文件或工程产物")
        return FileResponse(p, content_disposition_type="inline")

    @app.get("/api/library/keyframe")
    def library_keyframe(path: str = Query(...)):
        home = app.state.settings.library_home().resolve()
        p = Path(path).resolve()
        if not p.is_relative_to(home) or not p.is_file():
            raise HTTPException(404, "关键帧不存在")
        return FileResponse(p)

    # ---------------------------------------------------------------- 素材库

    @app.get("/api/library/stats")
    def library_stats() -> dict:
        return library_service.stats(app.state.settings)

    @app.get("/api/library/search")
    def library_search(
        q: str = "", n: int = 10,
        semantic: bool = True,
        mode: str = "auto",
        shot_sizes: str = "",
        media_ids: str = "",
        has_face: bool | None = None,
    ) -> dict:
        sizes = [s.strip() for s in shot_sizes.split(",") if s.strip()]
        medias = [int(m) for m in media_ids.split(",") if m.strip().isdigit()]
        return library_service.search_hits(
            q, app.state.settings, n=n, semantic=semantic, mode=mode,
            shot_sizes=sizes, media_ids=medias, has_face=has_face)

    @app.get("/api/library/facets")
    def library_facets() -> dict:
        return library_service.facets(app.state.settings)

    @app.get("/api/library/visual")
    def library_visual() -> dict:
        return library_service.visual_stats(app.state.settings)

    @app.post("/api/library/reindex")
    def library_reindex() -> dict:
        params: dict = {}
        return jobs().create(
            "library.reindex", target_of("library.reindex", params),
            params=params).snapshot()

    # ---------------------------------------------------------------- 模型与音乐

    @app.get("/api/models")
    def models_status() -> dict:
        return models_service.status(app.state.settings)

    @app.post("/api/models/{model_id}/ensure")
    def model_ensure(model_id: str) -> dict:
        if not any(d["id"] == model_id for d in models_service.MODEL_DEFS):
            raise HTTPException(404, f"未知模型：{model_id}")
        params = {"model_id": model_id}
        return jobs().create(
            "models.ensure", target_of("models.ensure", params),
            params=params).snapshot()

    @app.post("/api/music/scan")
    def music_scan(req: MusicScanRequest) -> dict:
        params = req.model_dump()
        return jobs().create(
            "music.scan", target_of("music.scan", params),
            params=params).snapshot()

    @app.get("/api/quality/release")
    def quality_release() -> dict:
        return quality_service.release_status(app.state.settings)

    @app.post("/api/library/index")
    def library_index(req: IndexRequest) -> dict:
        params = req.model_dump()
        return jobs().create(
            "library.index", target_of("library.index", params),
            params=params).snapshot()

    @app.get("/api/library/cards")
    def library_cards(refresh: bool = False) -> dict:
        return library_service.cards(app.state.settings, refresh=refresh)

    @app.post("/api/library/cards/refresh")
    def library_cards_refresh() -> dict:
        return jobs().create(
            "library.cards", target_of("library.cards", {}),
            params={}).snapshot()

    # ---------------------------------------------------------------- 脚本

    @app.post("/api/script/parse")
    def script_parse(req: ScriptParseRequest) -> dict:
        if not req.path and req.text is None:
            raise HTTPException(400, "需要 path 或 text")
        doc = script_service.parse_script(
            path=req.path, text=req.text, out=req.out)
        # 内联返回时去掉重复的 out 字段不影响使用
        return doc

    @app.post("/api/script/query")
    def script_query(req: QueryRequest) -> dict:
        src = _pick(req.units, req.path, "units")
        return script_service.build_query(
            src, project=req.project, max_candidates=req.max_candidates,
            out=req.out)

    @app.post("/api/script/rank")
    def script_rank(req: RankRequest) -> dict:
        src = _pick(req.plan, req.path, "plan")
        return script_service.rank_plan(
            src, app.state.settings, n=req.n, top=req.top,
            weights=req.weights, no_semantic=req.no_semantic, out=req.out)

    @app.post("/api/script/assemble")
    def script_assemble(req: AssembleRequest) -> dict:
        params = req.model_dump()
        return jobs().create(
            "script.assemble", target_of("script.assemble", params),
            params=params).snapshot()

    # ---------------------------------------------------------------- 工程

    @app.get("/api/projects")
    def project_list(root: str | None = None) -> dict:
        return timeline_service.list_projects(
            app.state.settings, root=root)

    @app.get("/api/projects/inspect")
    def project_inspect(folder: str, plan: str | None = None) -> dict:
        return timeline_service.inspect(
            app.state.settings, folder, plan=plan)

    @app.post("/api/projects/preflight")
    def project_preflight(req: PreflightRequest) -> dict:
        src = _pick(req.plan, req.path, "plan")
        return timeline_service.preflight(
            app.state.settings, src, location=req.location, name=req.name)

    @app.post("/api/projects/build")
    def project_build(req: BuildRequest) -> dict:
        params = req.model_dump()
        return jobs().create(
            "project.build", target_of("project.build", params),
            params=params).snapshot()

    @app.post("/api/projects/export")
    def project_export(req: ExportRequest) -> dict:
        params = req.model_dump()
        return jobs().create(
            "project.export", target_of("project.export", params),
            params=params).snapshot()

    @app.post("/api/projects/diff")
    def project_diff(req: DiffRequest) -> dict:
        a = _pick(req.a, req.a_path, "a")
        b = _pick(req.b, req.b_path, "b")
        return timeline_service.diff(a, b, set(req.reject))

    @app.post("/api/projects/lock")
    def project_lock(req: LockRequest) -> dict:
        src = _pick(req.plan, req.path, "plan")
        return timeline_service.lock(
            src, set(req.units), unlock=req.unlock, out=req.out)

    @app.post("/api/projects/regen")
    def project_regen(req: RegenRequest) -> dict:
        base = _pick(req.base, req.base_path, "base")
        query = _pick(req.query_plan, req.query_path, "queryPlan")
        return timeline_service.regen(
            base, query, req.units, out=req.out, report_path=req.report_path,
            settings=app.state.settings, weights=req.weights, n=req.n,
            no_semantic=req.no_semantic, force=req.force,
            shot_id=req.shot_id)

    @app.post("/api/projects/proxy")
    def project_proxy(req: ProxyRequest) -> dict:
        params = req.model_dump()
        return jobs().create(
            "project.proxy", target_of("project.proxy", params),
            params=params).snapshot()

    # ---------------------------------------------------------------- 时间线文件

    @app.post("/api/timeline/load")
    def timeline_load(req: PlanLoadRequest) -> dict:
        return timeline_service.load_plan(req.path, validate=req.strict)

    @app.post("/api/timeline/save")
    def timeline_save(req: PlanSaveRequest) -> dict:
        return timeline_service.save_plan(req.plan, req.path)

    @app.post("/api/timeline/merge-diff")
    def timeline_merge_diff(req: MergeDiffRequest) -> dict:
        base = _pick(req.base, req.base_path, "base")
        nxt = _pick(req.next_plan, req.next_path, "nextPlan")
        return timeline_service.merge_diff(base, nxt, set(req.reject))

    # ---------------------------------------------------------------- 项目包

    def home() -> Path:
        return app.state.settings.library_home()

    @app.get("/api/project/recent")
    def project_recent(limit: int = project_service.RECENT_LIMIT) -> dict:
        return project_service.load_recent(home(), limit=limit)

    @app.get("/api/project/status")
    def project_status(package: str = Query(...)) -> dict:
        return project_service.status(package)

    @app.get("/api/project/snapshots")
    def project_snapshots(package: str = Query(...)) -> dict:
        return {"package": package,
                "snapshots": project_service.list_snapshots(package)}

    @app.post("/api/project/new")
    def project_new(req: ProjectNewRequest) -> dict:
        return project_service.new_project(
            req.parent, name=req.name, timeline=req.timeline,
            width=req.width, height=req.height, fps=req.fps,
            material_root=req.material_root, ui=req.ui, home=home())

    @app.post("/api/project/open")
    def project_open(req: ProjectOpenRequest) -> dict:
        return project_service.open_project(
            req.package, home=home(), validate=req.strict)

    @app.post("/api/project/import")
    def project_import(req: ProjectImportRequest) -> dict:
        return project_service.import_project(
            req.source, name=req.name, parent=req.parent, home=home())

    @app.post("/api/project/save")
    def project_save(req: ProjectSaveRequest) -> dict:
        return project_service.save_project(
            req.package, req.timeline, ui=req.ui, meta=req.meta,
            snapshot=req.snapshot, keep=req.keep)

    @app.post("/api/project/save-as")
    def project_save_as(req: ProjectSaveAsRequest) -> dict:
        return project_service.save_as(
            req.package, req.target_dir, name=req.name, home=home())

    @app.post("/api/project/snapshot")
    def project_snapshot(req: ProjectSnapshotRequest) -> dict:
        if req.timeline is None:
            return project_service.snapshot_current(req.package, keep=req.keep)
        return project_service.save_snapshot(
            req.package, req.timeline, ui=req.ui, keep=req.keep)

    @app.post("/api/project/recover")
    def project_recover(req: ProjectRecoverRequest) -> dict:
        return project_service.recover_project(
            req.package, snapshot=req.snapshot, target_dir=req.target_dir,
            home=home())

    @app.post("/api/project/relink")
    def project_relink(req: ProjectRelinkRequest) -> dict:
        return project_service.relink_media(req.package, req.mapping)

    @app.post("/api/project/close")
    def project_close(req: ProjectPathRequest) -> dict:
        return project_service.close_project(req.package)

    @app.post("/api/project/recent/remove")
    def project_recent_remove(req: ProjectPathRequest) -> dict:
        return project_service.remove_recent(req.package, home=home())

    # ---------------------------------------------------------------- 粗剪

    @app.post("/api/cut/analyze")
    def cut_analyze(req: CutRequest) -> dict:
        params = req.model_dump()
        return jobs().create(
            "cut.analyze", target_of("cut.analyze", params),
            params=params).snapshot()

    @app.post("/api/cut/run")
    def cut_run(req: CutRunRequest) -> dict:
        params = req.model_dump()
        return jobs().create(
            "cut.run", target_of("cut.run", params),
            params=params).snapshot()

    # ---------------------------------------------------------------- 任务

    @app.get("/api/jobs")
    def job_list(limit: int = 50) -> dict:
        return {"jobs": jobs().list(limit=limit)}

    @app.get("/api/jobs/{job_id}")
    def job_get(job_id: str) -> dict:
        job = find_job(job_id)
        return {**jobs().snapshot(job), "result": job.result}

    @app.post("/api/jobs/{job_id}/cancel")
    def job_cancel(job_id: str) -> dict:
        job = find_job(job_id)
        job.cancel()
        return jobs().snapshot(job)

    @app.post("/api/jobs/{job_id}/retry")
    def job_retry(job_id: str) -> dict:
        try:
            job = jobs().retry(job_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return jobs().snapshot(job)

    @app.post("/api/jobs/cleanup")
    def job_cleanup() -> dict:
        removed = jobs().cleanup()
        return {"removed": removed, "jobs": jobs().list(limit=200)}

    @app.get("/api/jobs/{job_id}/events")
    def job_events(job_id: str) -> StreamingResponse:
        job = find_job(job_id)

        def stream():
            q, backlog = job.subscribe()
            try:
                for ev in backlog:
                    yield _sse(ev)
                    if ev.get("event") in TERMINAL:
                        return
                while True:
                    try:
                        ev = q.get(timeout=15)
                    except queue.Empty:
                        yield ": ping\n\n"
                        continue
                    yield _sse(ev)
                    if ev.get("event") in TERMINAL:
                        return
            finally:
                job.unsubscribe(q)

        return StreamingResponse(
            stream(), media_type="text/event-stream",
            headers={"Cache-Control": "no-cache",
                     "X-Accel-Buffering": "no"})

    # ---------------------------------------------------------------- 标注

    @app.get("/annotate")
    def annotate_page():
        page = Path(__file__).resolve().parents[1] / "eval" / "annotate.html"
        if not page.is_file():
            raise HTTPException(404, "标注页面不存在")
        return FileResponse(page, media_type="text/html")

    @app.get("/api/annotate/file")
    def annotate_file(name: str = "shots.A.jsonl") -> dict:
        path = annotate.resolve(name)
        records = annotate.load(path)
        home = app.state.settings.library_home().resolve()
        for r in records:
            kf = r.get("keyframe") or ""
            if not kf.startswith("file://"):
                continue
            p = Path(unquote(urlparse(kf).path))
            if os.name == "nt" and str(p).startswith("\\"):
                p = Path(str(p).lstrip("\\"))
            p = p.resolve()
            if p.is_relative_to(home) and p.is_file():
                r["keyframeUrl"] = "/api/library/keyframe?path=" + quote(str(p))
        return {"name": name, "progress": annotate.progress(records),
                "shots": records}

    @app.post("/api/annotate/save")
    def annotate_save(payload: dict = Body(...)) -> dict:
        name = payload.get("file") or "shots.A.jsonl"
        path = annotate.resolve(name)
        try:
            rec = annotate.save(
                path, int(payload["shotId"]),
                payload.get("annotations") or {},
                payload.get("annotator") or "A")
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e)) from e
        return {"saved": rec.get("shotId"),
                "progress": annotate.progress(annotate.load(path))}

    @app.get("/api/annotate/validate")
    def annotate_validate(name: str = "shots.A.jsonl") -> dict:
        path = annotate.resolve(name)
        records = annotate.load(path)
        return {"file": name, "progress": annotate.progress(records),
                "errors": annotate.validate(records)}

    # ---------------------------------------------------------------- 静态资源

    web = Path(web_dir) if web_dir else (
        DEFAULT_WEB_DIR if DEFAULT_WEB_DIR.is_dir() else FALLBACK_WEB_DIR)
    if web.is_dir():
        app.mount("/", StaticFiles(directory=str(web), html=True), name="web")
    else:
        @app.get("/")
        def index() -> dict:
            return {
                "name": "AgentCut",
                "version": __version__,
                "api": "/api/health",
                "webDir": str(web),
                "hint": "前端静态目录不存在；建好 web/ 后重启即可托管。",
            }

    # ---------------------------------------------------------------- 错误映射

    @app.exception_handler(PlanError)
    def _plan_error(_: Any, exc: PlanError) -> JSONResponse:
        return JSONResponse({"detail": f"IR 不合法：{exc}"}, status_code=400)

    @app.exception_handler(FileNotFoundError)
    def _missing(_: Any, exc: FileNotFoundError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(ConcatError)
    def _concat(_: Any, exc: ConcatError) -> JSONResponse:
        return JSONResponse({"detail": f"Concat 拒绝：{exc}"}, status_code=502)

    @app.exception_handler(AssemblyError)
    def _assembly(_: Any, exc: AssemblyError) -> JSONResponse:
        return JSONResponse({"detail": f"装配失败：{exc}"}, status_code=400)

    @app.exception_handler(RegenError)
    def _regen(_: Any, exc: RegenError) -> JSONResponse:
        return JSONResponse({"detail": f"重生成失败：{exc}"}, status_code=409)

    @app.exception_handler(ValueError)
    def _value(_: Any, exc: ValueError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=400)

    return app


__all__ = ["create_app", "DEFAULT_WEB_DIR"]
