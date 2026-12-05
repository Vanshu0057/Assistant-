"""FastAPI + WebSocket Control Center for Chehak Voice Assistant."""

from __future__ import annotations

import asyncio
import datetime as dt
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import psutil
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .brain import ChehakBrain
from .config import ChehakConfig
from .speech_io import Speaker

STATIC_DIR = Path(__file__).resolve().parent / "static"


class CommandPayload(BaseModel):
    command: str
    speak: bool = True


class EventBus:
    """Thread-safe bridge from Chehak's sync voice loop to async WebSocket clients."""

    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.history: list[dict[str, Any]] = []
        self.status: str = "idle"
        self.loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def emit(self, event_type: str, data: dict[str, Any]) -> None:
        payload = {
            "type": event_type,
            "timestamp": dt.datetime.now().strftime("%H:%M:%S"),
            **data,
        }
        if event_type == "message":
            self.history.append(payload)
            if len(self.history) > 100:
                self.history = self.history[-100:]
        elif event_type == "status":
            self.status = data.get("status", "idle")

        if self.loop and self.clients:
            asyncio.run_coroutine_threadsafe(self._broadcast(payload), self.loop)

    async def _broadcast(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self.clients):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


def create_app(
    config: ChehakConfig,
    brain: ChehakBrain,
    speaker: Speaker,
    bus: EventBus,
    listener: Any = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        bus.bind_loop(asyncio.get_running_loop())
        yield

    app = FastAPI(title="Chehak Voice Assistant", version="1.0.0", lifespan=lifespan)

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        html_path = STATIC_DIR / "index.html"
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/api/status")
    async def api_status() -> dict[str, Any]:
        batt = psutil.sensors_battery()
        return {
            "assistant": config.assistant_name,
            "status": bus.status,
            "active": brain.is_active(),
            "cpu_percent": psutil.cpu_percent(interval=None),
            "ram_percent": psutil.virtual_memory().percent,
            "battery_percent": round(batt.percent) if batt else None,
            "battery_plugged": batt.power_plugged if batt else None,
            "history": bus.history[-40:],
        }

    @app.post("/api/command")
    async def api_command(payload: CommandPayload) -> dict[str, Any]:
        text = payload.command.strip()
        if not text:
            return {"ok": False, "reply": "Empty command."}
        bus.emit("message", {"sender": "user", "text": text})
        try:
            result = await asyncio.to_thread(brain.process, text, False)
            reply = result.reply
            handled = result.handled
            should_exit = result.should_exit
        except Exception as exc:
            reply = f"Command failed: {exc}"
            handled = False
            should_exit = False
        bus.emit("message", {"sender": "chehak", "text": reply})
        if payload.speak and reply:
            speaker.say(reply, wait=False)
        return {
            "ok": True,
            "reply": reply,
            "handled": handled,
            "should_exit": should_exit,
        }

    @app.post("/api/listen")
    async def api_listen() -> dict[str, Any]:
        if listener is None:
            return {"ok": False, "reply": "Microphone listener is not attached."}
        bus.emit("status", {"status": "listening"})
        try:
            heard = await asyncio.to_thread(listener.listen_priority, 7.0)
        except Exception as exc:
            bus.emit("status", {"status": "idle"})
            return {"ok": False, "reply": f"Mic error: {exc}"}
        if not heard:
            bus.emit("status", {"status": "idle"})
            return {"ok": False, "heard": "", "reply": "Kuch sunai nahi diya, please dobara boliye."}
        bus.emit("message", {"sender": "user", "text": heard})
        try:
            result = await asyncio.to_thread(brain.process, heard, False)
            reply = result.reply
        except Exception as exc:
            reply = f"Command failed: {exc}"
        bus.emit("status", {"status": "speaking"})
        bus.emit("message", {"sender": "chehak", "text": reply})
        if reply:
            speaker.say(reply, wait=False)
        bus.emit("status", {"status": "idle"})
        return {"ok": True, "heard": heard, "reply": reply}

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        bus.clients.add(ws)
        await ws.send_json({"type": "init", "status": bus.status, "history": bus.history[-40:]})
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            bus.clients.discard(ws)

    return app


def start_dashboard_thread(
    config: ChehakConfig,
    brain: ChehakBrain,
    speaker: Speaker,
    bus: EventBus,
    listener: Any = None,
) -> threading.Thread:
    app = create_app(config, brain, speaker, bus, listener=listener)

    def _run() -> None:
        uvicorn.run(
            app,
            host=config.dashboard_host,
            port=config.dashboard_port,
            log_level="warning",
        )

    thread = threading.Thread(target=_run, daemon=True, name="ChehakDashboard")
    thread.start()
    return thread
