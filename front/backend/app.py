from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path
from queue import Empty

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .config import EVENT_HISTORY_LIMIT, FRONTEND_ROOT, HTTP_HOST, HTTP_PORT
from .event_bus import EventBus
from .service_manager import ServiceManager
from .system_monitor import SystemMonitor

APP_TITLE = "RK3576 Front Console"

app = FastAPI(title=APP_TITLE)
event_bus = EventBus(history_limit=EVENT_HISTORY_LIMIT)
service_manager = ServiceManager(event_bus)
system_monitor = SystemMonitor(event_bus)
shutdown_event = threading.Event()


def build_summary() -> dict[str, str | int]:
    snapshot = service_manager.get_snapshot()
    statuses = [item["status"] for item in snapshot.values()]
    if any(status == "error" for status in statuses):
        overall = "error"
    elif any(status in {"running", "starting", "stopping"} for status in statuses):
        overall = "running"
    else:
        overall = "stopped"
    return {"overall": overall, "service_count": len(snapshot)}


def build_runtime() -> dict[str, str | int]:
    return {
        "host": HTTP_HOST,
        "port": HTTP_PORT,
        "url": f"http://127.0.0.1:{HTTP_PORT}",
    }


def sse_frame(event: dict) -> str:
    name = event.get("type", "message")
    data = json.dumps(event, ensure_ascii=False)
    return f"event: {name}\ndata: {data}\n\n"


async def event_stream(request: Request):
    queue, history = event_bus.subscribe()
    try:
        for item in history:
            if shutdown_event.is_set() or await request.is_disconnected():
                break
            yield sse_frame(item)

        while not shutdown_event.is_set():
            if await request.is_disconnected():
                break

            try:
                item = await asyncio.to_thread(queue.get, True, 1.0)
                yield sse_frame(item)
            except Empty:
                yield "event: ping\ndata: {}\n\n"
            except asyncio.CancelledError:
                break
    finally:
        event_bus.unsubscribe(queue)


def ensure_service(service: str) -> str:
    if service not in service_manager.get_snapshot():
        raise HTTPException(status_code=404, detail=f"unknown service: {service}")
    return service


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(FRONTEND_ROOT / "index.html")


@app.get("/healthz")
async def healthz() -> JSONResponse:
    return JSONResponse({"ok": True, "summary": build_summary(), "runtime": build_runtime()})


@app.get("/api/meta")
async def api_meta() -> JSONResponse:
    return JSONResponse({"title": APP_TITLE, "runtime": build_runtime()})


@app.get("/api/metrics")
async def api_metrics() -> JSONResponse:
    return JSONResponse({"metrics": system_monitor.snapshot()})


@app.get("/api/status")
async def api_status() -> JSONResponse:
    return JSONResponse(
        {
            "services": service_manager.get_snapshot(),
            "summary": build_summary(),
            "metrics": system_monitor.snapshot(),
        }
    )


@app.get("/api/logs")
async def api_logs(
    service: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
) -> JSONResponse:
    if service is not None:
        ensure_service(service)
    return JSONResponse(service_manager.get_logs(service=service, limit=limit))


@app.get("/api/events")
async def api_events(request: Request) -> StreamingResponse:
    headers = {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(event_stream(request), media_type="text/event-stream", headers=headers)


@app.post("/api/start/all")
async def api_start_all() -> JSONResponse:
    return JSONResponse(service_manager.start_all_async())


@app.post("/api/stop/all")
async def api_stop_all() -> JSONResponse:
    return JSONResponse(service_manager.stop_all())


@app.post("/api/restart/all")
async def api_restart_all() -> JSONResponse:
    return JSONResponse(service_manager.restart_all())


@app.post("/api/exit")
async def api_exit() -> JSONResponse:
    result = service_manager.stop_all()
    event_bus.publish(
        {
            "type": "frontend_exit",
            "service": "system",
            "message": "前端已请求退出，全部模块已停止",
        }
    )
    return JSONResponse({"ok": True, "message": "all services stopped, frontend may close now", "result": result})


@app.post("/api/services/{service}/start")
async def api_start_service(service: str) -> JSONResponse:
    ensure_service(service)
    return JSONResponse(service_manager.start_service(service))


@app.post("/api/services/{service}/stop")
async def api_stop_service(service: str) -> JSONResponse:
    ensure_service(service)
    return JSONResponse(service_manager.stop_service(service))


@app.post("/api/services/{service}/restart")
async def api_restart_service(service: str) -> JSONResponse:
    ensure_service(service)
    return JSONResponse(service_manager.restart_service(service))


@app.on_event("startup")
async def startup() -> None:
    shutdown_event.clear()
    system_monitor.start()


@app.on_event("shutdown")
async def shutdown() -> None:
    shutdown_event.set()
    event_bus.publish({"type": "server_shutdown", "service": "system", "text": "server shutting down"})
    system_monitor.stop()
    service_manager.stop_all()


static_dir = Path(FRONTEND_ROOT)
app.mount("/static", StaticFiles(directory=static_dir), name="static")
