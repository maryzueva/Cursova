"""FastAPI-сервер карти: жива морська обстановка (Одеса) для UI.

Запуск з кореня репозиторію:

    uvicorn server.main:app --reload

Дані генеруються в реальному часі (server/sea), контракт: server/sea/README.md і
shared/schema/sea.schema.json. Мок-файлів і програвання записів немає.
"""

from __future__ import annotations

import asyncio
import logging
import random
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from server.sea import geo as sea_geo
from server.sea.load import LOAD_MAX
from server.sea.simulator import SeaSimulator

log = logging.getLogger("radar.server")

Message = dict[str, Any]

app = FastAPI(title="Radar map feed", version="0.2.0")


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"status": "ok", "source": "sea-simulator"}


# --- Морська обстановка (Одеса) для нового UI -----------------------------------------------

SEA_TICK_S = 1.0
SEA_MAX_SPEED = 60.0


def _clamp_speed(value: Any) -> float:
    try:
        return min(SEA_MAX_SPEED, max(0.1, float(value)))
    except (TypeError, ValueError):
        return 1.0


def _clamp_load(value: Any) -> int:
    try:
        return min(LOAD_MAX, max(0, int(value)))
    except (TypeError, ValueError):
        return 0


@app.get("/sea/zones")
async def sea_zones() -> dict[str, Any]:
    """Зони району (GeoJSON): зона обмеження, порт, підхідний канал, РЛС, донна антена ГАС."""
    return sea_geo.zones_geojson()


@app.websocket("/ws/sea")
async def ws_sea(ws: WebSocket) -> None:
    """Жива морська обстановка: щосекунди нові положення цілей, події, водоспад ГАС і сигнал вибраної цілі.

    Параметри: ?speed=1 (скільки секунд даних за секунду реального часу); ?seed=7 — відтворити
    той самий сценарій (без seed кожне підключення отримує новий); ?load=1000 — додати фонові
    цілі для перевірки адаптивного відображення під навантаженням (0…2000).
    Клієнт -> сервер: pause / resume / {"type": "speed", "value": 10} / {"type": "select", "id": "U-40" | null}.
    """
    await ws.accept()
    try:
        seed = int(ws.query_params["seed"])
    except (KeyError, ValueError):
        seed = random.randrange(1, 1_000_000)
    sim = SeaSimulator(seed=seed, speed=_clamp_speed(ws.query_params.get("speed", 1)),
                       load=_clamp_load(ws.query_params.get("load", 0)))
    outbox: asyncio.Queue[list[Message]] = asyncio.Queue()
    state = {"paused": False, "closed": False}

    async def send_all(msgs: list[Message]) -> None:
        for msg in msgs:
            await ws.send_json(msg)

    async def read_commands() -> None:
        try:
            while True:
                data = await ws.receive_json()
                if not isinstance(data, dict):
                    continue
                kind = data.get("type")
                if kind in ("pause", "resume"):
                    state["paused"] = kind == "pause"
                    await outbox.put([sim.status(state["paused"])])
                elif kind == "speed":
                    sim.speed = _clamp_speed(data.get("value"))
                    await outbox.put([sim.status(state["paused"])])
                elif kind == "select":
                    await outbox.put(sim.select(data.get("id")))
        except (WebSocketDisconnect, RuntimeError, ValueError):
            pass
        finally:
            state["closed"] = True
            await outbox.put([])  # розбудити цикл відправлення

    await send_all([sim.hello(), sim.snapshot(), sim.btr_history(), sim.status(False)])
    reader = asyncio.create_task(read_commands())
    loop = asyncio.get_running_loop()
    next_tick = loop.time() + SEA_TICK_S
    try:
        while not state["closed"]:
            try:
                msgs = await asyncio.wait_for(outbox.get(), max(0.0, next_tick - loop.time()))
                await send_all(msgs)
                continue
            except asyncio.TimeoutError:
                pass
            now = loop.time()
            next_tick = max(next_tick + SEA_TICK_S, now)  # після паузи не наздоганяємо пропущене
            if not state["paused"]:
                # Під навантаженням крок важкий: рахуємо його в окремому потоці, щоб сервер
                # і далі приймав команди (пауза, вибір цілі) та обслуговував інших клієнтів.
                await send_all(await asyncio.to_thread(sim.step, SEA_TICK_S))
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        reader.cancel()
        log.info("sea client disconnected")
