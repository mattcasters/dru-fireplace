from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings

from app.modbus_client import FireplaceClient, FireplaceError
from app.protocol import PRESETS, Action

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("pymodbus").setLevel(logging.CRITICAL)
log = logging.getLogger("dru")


class Settings(BaseSettings):
    modbus_host: str = "10.0.0.145"
    modbus_port: int = 502
    fireplace_unit: int = 2
    gateway_unit: int = 1
    listen_host: str = "0.0.0.0"
    listen_port: int = 8090


settings = Settings()
client = FireplaceClient(
    settings.modbus_host,
    port=settings.modbus_port,
    fireplace_unit=settings.fireplace_unit,
    gateway_unit=settings.gateway_unit,
)

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="DRU Fireplace", version="1.0.0")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class ConfirmBody(BaseModel):
    confirm: bool = False


class FlameBody(BaseModel):
    percent: int = Field(ge=0, le=100)


class WaveBody(BaseModel):
    enabled: bool


class PatternBody(BaseModel):
    preset: str | None = None
    steps: list[int] | None = None
    interval_s: int | None = Field(default=None, ge=1, le=120)


class SecondBody(BaseModel):
    on: bool
    confirm: bool = False


def _ok_or_400(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except FireplaceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "modbus_host": settings.modbus_host,
        "modbus_port": settings.modbus_port,
        "reachable": client.ping(),
    }


@app.get("/api/status")
def status():
    return client.read_status().to_dict()


@app.post("/api/on")
def turn_on(body: ConfirmBody):
    _ok_or_400(client.action, Action.MAIN_ON, confirm_ignite=body.confirm)
    return {"ok": True}


@app.post("/api/off")
def turn_off():
    _ok_or_400(client.action, Action.OFF)
    return {"ok": True}


@app.post("/api/second")
def second_burner(body: SecondBody):
    action = Action.SECOND_ON if body.on else Action.SECOND_OFF
    _ok_or_400(client.action, action, confirm_ignite=body.confirm if body.on else False)
    return {"ok": True}


@app.post("/api/flame")
def flame(body: FlameBody):
    _ok_or_400(client.set_flame, body.percent)
    return {"ok": True, "percent": body.percent}


@app.post("/api/wave")
def wave(body: WaveBody):
    _ok_or_400(client.set_wave, body.enabled)
    return {"ok": True, "enabled": body.enabled}


@app.post("/api/pattern")
def pattern(body: PatternBody):
    if body.preset:
        if body.preset not in PRESETS:
            raise HTTPException(status_code=400, detail=f"unknown preset {body.preset}")
        steps = PRESETS[body.preset]
    elif body.steps:
        steps = body.steps
    else:
        raise HTTPException(status_code=400, detail="preset or steps required")
    _ok_or_400(client.set_pattern, steps, body.interval_s)
    return {"ok": True, "steps": steps, "interval_s": body.interval_s}


@app.post("/api/reset")
def reset(body: ConfirmBody):
    _ok_or_400(client.action, Action.RESET, confirm_reset=body.confirm)
    return {"ok": True}
