"""Симулятор морської обстановки: крок, аналітика цілей, події, сигнали для спектрограм.

Час даних (`t` у кожному повідомленні) іде від моменту старту: за одну секунду реального часу
минає `speed` секунд часу даних. Годинник UI має показувати саме `t`.
"""

from __future__ import annotations

from .environment import demo_environment

import math
import random
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from . import geo, signals
from .load import LOAD_MAX, background_tracks, load_rng
from .scenario import GROUP_LABEL, KIND_LABEL, Spawner, describe, fmt_km, initial_tracks, round_bearing, targets_word
from .tracks import Goto, Track

Message = dict[str, Any]
SUBSTEP_S = 1.0  # найбільший крок інтегрування, с часу даних
SURVEY_S = 120.0  # скільки свій НПА обстежує міну
# Горизонт загрози (хв) для рівнів danger / warning: повітряні цілі швидкі, підводні повільні.
THREAT_HORIZON_MIN = {"surface": (15, 30), "subsurface": (60, 120), "air": (5, 10), "ground": (10, 20)}
# Свої бойові одиниці знищують ворожі цілі поблизу: тип → (шари цілей, радіус дії км, імовірність ураження за секунду).
# Вантажівки колони беззбройні; невідомі цілі не вражаються, поки їх не визначено як противника.
WEAPONS: dict[str, tuple[tuple[str, ...], float, float]] = {
    "sam": (("air",), 3.5, 0.04),
    "apc": (("ground",), 1.5, 0.05),
    "patrol": (("surface", "air"), 3.0, 0.03),
    "warship": (("surface", "air"), 6.0, 0.04),
    "helicopter": (("air", "surface"), 3.0, 0.03),
    "fighter": (("air",), 5.0, 0.05),
}
SEA_LAYERS = ("surface", "subsurface")


class SeaSimulator:
    def __init__(self, seed: int = 7, speed: float = 1.0, start: Optional[datetime] = None, load: int = 0):
        self.seed = seed
        self.rng = random.Random(seed)
        self.speed = max(0.1, float(speed))
        self.start = (start or datetime.now(timezone.utc)).replace(microsecond=0)
        self.t = 0.0
        self._ids = {"H": 100, "U": 100, "F": 100, "N": 100}
        self.tracks: dict[str, Track] = {tr.id: tr for tr in initial_tracks()}
        # Навантаження: фонові цілі з власною випадковістю, тож основний сценарій від них не залежить.
        self.load = max(0, min(LOAD_MAX, int(load)))
        self.load_rng = load_rng(seed)
        self.tracks.update((tr.id, tr) for tr in background_tracks(self.load, seed))
        self.spawner = Spawner(self.rng, self._next_id)
        self._ev = 0
        self._groups_flagged: set[str] = set()
        self._surveys: dict[str, tuple[float, str]] = {}
        self._ais_timer = 420.0
        self.selected: Optional[str] = None
        self._sig_idx = 0  # стовпчики доплера (0,1 с реального часу)
        self._lofar_acc = 0.0
        self._lofar_idx = 0
        self._btr_idx = 0
        self._echo_prev: tuple[str, float] = ("", 0.0)  # ціль і її радіальна швидкість на попередньому кроці

    # --- службове -----------------------------------------------------------------------------

    def _next_id(self, prefix: str) -> str:
        self._ids[prefix] += 1
        while f"{prefix}-{self._ids[prefix]}" in self.tracks:  # номер уже зайняла фонова ціль
            self._ids[prefix] += 1
        return f"{prefix}-{self._ids[prefix]}"

    def ts(self, t: Optional[float] = None) -> str:
        dt = self.start + timedelta(seconds=self.t if t is None else t)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    def _event(self, kind: str, tr: Track, text: str) -> Message:
        self._ev += 1
        return {"type": "event", "id": f"ev-{self._ev}", "t": self.ts(), "kind": kind, "obj": tr.id, "layer": tr.layer, "text": text}

    # --- аналітика цілі ---------------------------------------------------------------------------

    def _range_bounds(self, tr: Track) -> Optional[tuple[float, float]]:
        if not tr.span_km:
            return None
        r = tr.range_km
        return max(0.1, r + tr.span_km[0]), r + tr.span_km[1]

    def analysis(self, tr: Track) -> dict[str, Any]:
        c, tc = geo.cpa(tr.pos, tr.hdg, tr.kn)
        res: dict[str, Any] = {
            "cpa_km": round(c, 2),
            "tcpa_min": round(tc, 1),
            "in_restricted_zone": geo.in_restricted_zone(tr.pos),
        }
        c_min, t_lo, t_hi = c, tc, tc
        bounds = self._range_bounds(tr)
        if bounds:
            pts = [geo.from_polar(tr.bearing, r) for r in bounds]
            ends = [geo.cpa(p, tr.hdg, tr.kn) for p in pts]
            res["cpa_span_km"] = [round(min(e[0] for e in ends), 2), round(max(e[0] for e in ends), 2)]
            res["tcpa_span_min"] = [round(min(e[1] for e in ends), 1), round(max(e[1] for e in ends), 1)]
            c_min = min(c, *(e[0] for e in ends))
            t_lo, t_hi = res["tcpa_span_min"]
        level = "none"
        if tr.aff in ("hostile", "unknown") and tr.kn > 0 and t_hi > 0:
            horizon = THREAT_HORIZON_MIN.get(tr.layer, (15, 30))
            t_ref = max(0.0, t_lo)
            if c_min < 1.0 and t_ref <= horizon[0]:
                level = "danger"
            elif c_min < 2.0 and t_ref <= horizon[1]:
                level = "warning"
        res["threat_level"] = level
        return res

    def track_json(self, tr: Track) -> Message:
        lat, lon = geo.to_latlon(tr.x, tr.y)
        d: Message = {
            "id": tr.id,
            "layer": tr.layer,
            "aff": tr.aff,
            "kind": tr.kind,
            "kind_label": KIND_LABEL.get(tr.kind, tr.kind),
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "hdg_deg": round(tr.hdg, 1),
            "spd_kn": round(tr.kn, 1),
            "first_seen": self.ts(tr.first_seen),
            "sensor": tr.sensor,
            "bearing_deg": round(tr.bearing, 1),
            "range_km": round(tr.range_km, 2),
        }
        if tr.layer == "surface":
            d["ais"] = bool(tr.ais)
        if tr.depth_m:
            d["depth_m"] = list(tr.depth_m)
        if tr.alt_m is not None:
            d["alt_m"] = round(tr.alt_m)
        bounds = self._range_bounds(tr)
        if bounds:
            d["range_span_km"] = [round(bounds[0], 2), round(bounds[1], 2)]
        if tr.group:
            d["group"] = tr.group
        d["analysis"] = self.analysis(tr)
        return d

    # --- повідомлення ---------------------------------------------------------------------------

    def hello(self) -> Message:
        lat0, lon0 = geo.to_latlon(0, 0)
        plat, plon = geo.to_latlon(*geo.PORT)
        return {
            "type": "hello",
            "t": self.ts(),
            "version": 1,
            "speed": self.speed,
            "load": self.load,
            "tick_s": 1.0,
            "site": {
                "radar": {"lat": round(lat0, 6), "lon": round(lon0, 6)},
                "sonar": {"lat": round(lat0, 6), "lon": round(lon0, 6)},
                "port": {"lat": round(plat, 6), "lon": round(plon, 6)},
                "ranges_km": [5, 10, 15, 20, 25],
            },
            "zones": geo.zones_geojson(),
            "environment": demo_environment(),
            "kinds": KIND_LABEL,
            "btr": {"az0_deg": signals.BTR_AZ0, "step_deg": signals.BTR_STEP, "bins": signals.BTR_BINS, "row_s": signals.BTR_ROW_S},
            "doppler": {"radar_ghz": signals.RADAR_GHZ, "vmax_ms": signals.DOPPLER_VMAX, "bins": signals.DOPPLER_BINS,
                        "col_s": signals.DOPPLER_COL_S},
            "lofar": {"fmax_hz": signals.LOFAR_FMAX, "bins": signals.LOFAR_BINS, "row_s": signals.LOFAR_ROW_S},
        }

    def snapshot(self) -> Message:
        return {"type": "snapshot", "t": self.ts(), "tracks": [self.track_json(tr) for tr in self.tracks.values()]}

    def status(self, paused: bool) -> Message:
        return {"type": "status", "t": self.ts(), "paused": paused, "speed": self.speed}

    # --- ГАС: водоспад пеленгів -----------------------------------------------------------------

    def _btr_sources(self, back_s: float = 0.0) -> list[tuple[float, float, bool]]:
        out = []
        for tr in self.tracks.values():
            if tr.layer not in SEA_LAYERS or tr.background:
                continue  # ГАС чує лише морські цілі; фонові цілі навантаження водоспад не засмічують
            level = signals.SONAR_LEVEL.get(tr.kind, 0.3)
            if level <= 0:
                continue
            vx, vy = geo.velocity_km_s(tr.hdg, tr.kn)
            x, y = tr.x - vx * back_s, tr.y - vy * back_s
            r = max(0.3, (x * x + y * y) ** 0.5)
            out.append((geo.bearing_deg(x, y), level * max(0.25, 1 - r / 45), tr.kind == "bio"))
        return out

    def btr_history(self, rows: int = 72) -> Message:
        """Останні rows рядків (найновіший останній) — щоб водоспад був заповнений одразу."""
        hist = []
        for k in range(rows - 1, -1, -1):
            hist.append(signals.btr_row(self._btr_sources(back_s=k * signals.BTR_ROW_S), self._btr_idx - k))
        return {"type": "btr", "t": self.ts(), "row_s": signals.BTR_ROW_S, "rows": hist}

    # --- сигнал вибраної цілі ---------------------------------------------------------------------

    def select(self, track_id: Optional[str]) -> list[Message]:
        """Вибрати ціль для спектрограми. Повертає одразу історію за вікно."""
        self.selected = track_id if track_id in self.tracks else None
        if not self.selected:
            return []
        tr = self.tracks[self.selected]
        if tr.layer != "subsurface":
            # Історія за 10 с: положення цілі відновлюємо назад по прямій, тож лінія корпусу
            # в історії змінюється так само плавно, як змінювалась би наживо.
            back = signals.DOPPLER_COL_S * self.speed
            cols = [signals.doppler_column(tr.kind, i, tr.seed, *self._echo(tr, (self._sig_idx - 1 - i) * back))
                    for i in range(self._sig_idx - 100, self._sig_idx)]
            self._echo_prev = (tr.id, self._echo(tr)[0])
            return [{"type": "doppler", "t": self.ts(), "id": tr.id, "history": True,
                     "vmax_ms": signals.doppler_span(tr.kind), "cols": cols}]
        rows = [signals.lofar_row(tr.kind, i, tr.seed) for i in range(self._lofar_idx - 40, self._lofar_idx)]
        return [{"type": "lofar", "t": self.ts(), "id": tr.id, "history": True, "rows": rows}]

    @staticmethod
    def _echo(tr: Track, back_s: float = 0.0) -> tuple[float, float]:
        """Радіальна швидкість цілі відносно РЛС, м/с (плюс — наближається), і сила відбиття 0..1 за дальністю.

        back_s — на скільки секунд часу даних назад: положення відновлюємо по прямій з поточним курсом.
        """
        vx, vy = geo.velocity_km_s(tr.hdg, tr.kn)
        x, y = tr.x - vx * back_s, tr.y - vy * back_s
        r = math.hypot(x, y, (tr.alt_m or 0) / 1000)  # похила дальність: повітряна ціль не пролітає крізь РЛС
        level = max(0.45, min(1.0, 1.15 - r / 40))
        if r < 1e-6 or tr.kn <= 0:
            return 0.0, level
        return -(x * vx + y * vy) / r * 1000.0, level

    def _signals(self, real_dt: float) -> list[Message]:
        n = max(1, round(real_dt / signals.DOPPLER_COL_S))
        start = self._sig_idx
        self._sig_idx += n
        self._lofar_acc += real_dt
        new_rows = int(self._lofar_acc // signals.LOFAR_ROW_S)
        self._lofar_acc -= new_rows * signals.LOFAR_ROW_S
        row0 = self._lofar_idx
        self._lofar_idx += new_rows
        tr = self.tracks.get(self.selected or "")
        if not tr:
            return []
        if tr.layer != "subsurface":
            # Положення цілі сервер оновлює раз на крок, а стовпчики йдуть кожні 0,1 с: радіальну
            # швидкість між кроками змінюємо плавно, щоб лінія корпусу не стрибала сходинками.
            v_r, level = self._echo(tr)
            prev_id, prev = self._echo_prev
            if prev_id != tr.id:
                prev = v_r
            self._echo_prev = (tr.id, v_r)
            cols = [signals.doppler_column(tr.kind, i, tr.seed, prev + (v_r - prev) * (k + 1) / n, level)
                    for k, i in enumerate(range(start, self._sig_idx))]
            return [{"type": "doppler", "t": self.ts(), "id": tr.id, "vmax_ms": signals.doppler_span(tr.kind), "cols": cols}]
        if new_rows:
            rows = [signals.lofar_row(tr.kind, i, tr.seed) for i in range(row0, self._lofar_idx)]
            return [{"type": "lofar", "t": self.ts(), "id": tr.id, "rows": rows}]
        return []

    # --- події ----------------------------------------------------------------------------------

    def _on_new(self, tr: Track) -> list[Message]:
        b, r = round_bearing(tr.bearing), fmt_km(tr.range_km)
        if tr.group:
            if tr.group in self._groups_flagged or f"new:{tr.group}" in self._groups_flagged:
                return []
            self._groups_flagged.add(f"new:{tr.group}")
            members = [m for m in self.tracks.values() if m.group == tr.group]
            if tr.kind == "uav":
                return [self._event("new", tr, f"Нова група ударних БпЛА: {targets_word(len(members))}, азимут {b}°, {r} км, "
                                                 f"висота {round(tr.alt_m or 0)} м")]
            return [self._event("new", tr, f"Новий рій БЕК: {targets_word(len(members))}, азимут {b}°, {r} км")]
        if tr.layer == "air" and tr.aff in ("hostile", "unknown"):
            return [self._event("new", tr, f"Нова повітряна ціль {describe(tr)}: азимут {b}°, {r} км")]
        if tr.layer == "subsurface":
            what = "дальність невідома" if tr.sensor == "sonar_passive" else f"{r} км"
            return [self._event("new", tr, f"Новий підводний контакт {tr.id}: пеленг {b}°, {what}")]
        if tr.aff in ("hostile", "unknown"):
            return [self._event("new", tr, f"Нова ціль {describe(tr)}: азимут {b}°, {r} км")]
        return [self._event("info", tr, f"{tr.id} ({KIND_LABEL[tr.kind]}) зʼявилося в районі, AIS {'є' if tr.ais else 'немає'}")]

    def _on_removed(self, tr: Track) -> list[Message]:
        reason = tr.remove_reason
        label = KIND_LABEL.get(tr.kind, tr.kind)
        if reason == "destroyed":
            verb = "збито" if tr.layer == "air" else "знищено"
            by = f": {tr.destroyed_by}" if tr.destroyed_by else ""
            return [self._event("info", tr, f"{tr.id} ({label}) {verb}{by}")]
        if reason == "arrived":
            if tr.group:
                key = f"arrived:{tr.group}"
                if key in self._groups_flagged:
                    return []
                self._groups_flagged.add(key)
                if tr.kind == "uav":
                    return [self._event("threat", tr, f"Група ударних БпЛА ({tr.group}) долетіла до цілі")]
                return [self._event("threat", tr, f"{GROUP_LABEL.get(tr.kind, 'Група')} ({tr.group}) досяг району порту")]
            if tr.aff in ("hostile", "unknown"):
                if tr.layer == "air":
                    return [self._event("threat", tr, f"{describe(tr)} долетів до цілі")]
                return [self._event("threat", tr, f"{describe(tr)} досяг району порту")]
            return [self._event("info", tr, f"{tr.id} ({label}) прибуло до порту")]
        if reason == "faded":
            return [self._event("info", tr, f"Відмітка {tr.id} зникла: ймовірно, хибна ціль від хвиль")]
        if reason == "cleared":
            return [self._event("info", tr, f"{tr.id} ({label}) знешкоджено")]
        return [self._event("info", tr, f"{tr.id} ({label}) вийшов з району спостереження")]

    def _detect(self, tr: Track) -> list[Message]:
        out: list[Message] = []
        if tr.aff not in ("hostile", "unknown"):
            return out
        inz = geo.in_restricted_zone(tr.pos)
        if inz and "zone" not in tr.flags:
            tr.flags.add("zone")
            key = f"zone:{tr.group}"
            where = "над зоною" if tr.layer == "air" else "у зоні"
            if not tr.group:
                out.append(self._event("threat", tr, f"{describe(tr)} {where} обмеження судноплавства"))
            elif key not in self._groups_flagged:  # для рою — одна подія на весь рій
                self._groups_flagged.add(key)
                verb = "над зоною" if tr.layer == "air" else "у зону"
                out.append(self._event("threat", tr, f"{GROUP_LABEL.get(tr.kind, 'Група')} ({tr.group}) "
                                                     f"{'зайшла' if tr.layer == 'air' else 'увійшов'} {verb} обмеження судноплавства"))
        elif not inz and "zone" in tr.flags:
            tr.flags.discard("zone")
            if not tr.group:
                out.append(self._event("info", tr, f"{tr.id} вийшов із зони обмеження"))
        a = self.analysis(tr)
        if a["threat_level"] == "danger" and "danger" not in tr.flags:
            tr.flags.add("danger")
            if tr.group:
                if tr.group not in self._groups_flagged:
                    self._groups_flagged.add(tr.group)
                    ids = sorted(m.id for m in self.tracks.values() if m.group == tr.group)
                    out.append(self._event("threat", tr, f"{GROUP_LABEL.get(tr.kind, 'Група')} {ids[0]}…{ids[-1]} ({len(ids)} од.) "
                                                         f"{'летить' if tr.layer == 'air' else 'іде'} на порт: "
                                                         f"зближення {fmt_km(a['cpa_km'])} км через {max(0, round(a['tcpa_min']))} хв"))
            elif "cpa_span_km" in a:
                lo, hi = a["tcpa_span_min"]
                out.append(self._event("threat", tr, f"{describe(tr)} на пеленгу {round_bearing(tr.bearing)}°: зближення з портом "
                                                     f"до {fmt_km(a['cpa_span_km'][1])} км через {max(0, round(lo))}–{max(0, round(hi))} хв"))
            else:
                verb = "летить" if tr.layer == "air" else "іде"
                out.append(self._event("threat", tr, f"{describe(tr)} {verb} на порт: зближення {fmt_km(a['cpa_km'])} км "
                                                     f"через {max(0, round(a['tcpa_min']))} хв"))
        return out

    def _surveys_step(self) -> list[Message]:
        """Свій НПА біля міни обстежує її SURVEY_S секунд, потім міну знешкоджено, НПА повертається."""
        out: list[Message] = []
        for tr in list(self.tracks.values()):
            if tr.aff == "friend" and tr.kind == "uuv" and tr.arrived and "survey" not in tr.flags:
                mines = [m for m in self.tracks.values() if m.kind == "mine"]
                if mines:
                    mine = min(mines, key=lambda m: geo.dist(m.pos, tr.pos))
                    tr.flags.add("survey")
                    self._surveys[tr.id] = (self.t, mine.id)
                    out.append(self._event("info", tr, f"{tr.id} почав обстеження {mine.id}"))
        for uid, (t0, mid) in list(self._surveys.items()):
            if self.t - t0 >= SURVEY_S:
                del self._surveys[uid]
                if mid in self.tracks:
                    self.tracks[mid].remove_reason = "cleared"
                if uid in self.tracks:
                    u = self.tracks[uid]
                    u.behavior = Goto(geo.PORT_GATE, arrive_km=0.5)
                    u.kn = u.base_kn = 3.0
                    u.arrived = False
        return out

    def _engage_step(self, dt: float) -> None:
        """Свої бойові одиниці вражають ворожі цілі в радіусі дії; уражена ціль зникає з карти (подія — при видаленні)."""
        shooters = [(tr, WEAPONS[tr.kind]) for tr in self.tracks.values()
                    if tr.aff == "friend" and tr.kind in WEAPONS and not tr.background]
        for tr in self.tracks.values():
            if tr.aff != "hostile" or tr.remove_reason or tr.background:
                continue
            for shooter, (layers, reach_km, p_per_s) in shooters:
                if tr.layer in layers and geo.dist(tr.pos, shooter.pos) <= reach_km and self.rng.random() < p_per_s * dt:
                    tr.remove_reason = "destroyed"
                    tr.destroyed_by = shooter.id
                    break

    def _ais_step(self, dt: float) -> list[Message]:
        self._ais_timer -= dt
        if self._ais_timer > 0:
            return []
        self._ais_timer = self.rng.uniform(420, 720)
        cand = [tr for tr in self.tracks.values() if tr.layer == "surface" and tr.aff == "neutral" and tr.ais and not tr.background]
        if not cand:
            return []
        tr = self.rng.choice(cand)
        tr.ais = False
        return [self._event("info", tr, f"{tr.id} ({KIND_LABEL[tr.kind]}) вимкнуло AIS")]

    # --- крок ------------------------------------------------------------------------------------

    def step(self, real_dt: float = 1.0) -> list[Message]:
        """Просунути симуляцію на real_dt секунд реального часу (speed × real_dt часу даних)."""
        events: list[Message] = []
        removed: list[str] = []
        btr_rows: list[list[float]] = []
        remaining = real_dt * self.speed
        while remaining > 1e-9:
            dt = min(SUBSTEP_S, remaining)
            remaining -= dt
            self.t += dt
            for tr in self.spawner.step(dt, self.t, self.tracks):
                self.tracks[tr.id] = tr
            for tr in self.spawner_new_since(dt):
                events.extend(self._on_new(tr))
            for tr in list(self.tracks.values()):
                rng = self.load_rng if tr.background else self.rng
                tr.behavior.step(tr, dt, rng)
                if not tr.remove_reason:
                    tr.steer(dt, rng)
                    tr.move(dt)
                    if tr.range_km > geo.AREA_RADIUS_KM:
                        tr.remove_reason = "left"
            self._engage_step(dt)
            events.extend(self._surveys_step())
            events.extend(self._ais_step(dt))
            for tr in list(self.tracks.values()):
                if tr.remove_reason:
                    del self.tracks[tr.id]
                    removed.append(tr.id)
                    events.extend(self._on_removed(tr))
                    if self.selected == tr.id:
                        self.selected = None
                else:
                    events.extend(self._detect(tr))
            while (self._btr_idx + 1) * signals.BTR_ROW_S <= self.t:
                self._btr_idx += 1
                btr_rows.append(signals.btr_row(self._btr_sources(), self._btr_idx))
        msgs: list[Message] = [{"type": "delta", "t": self.ts(), "upsert": [self.track_json(tr) for tr in self.tracks.values()], "remove": removed}]
        msgs.extend(events)
        if btr_rows:
            msgs.append({"type": "btr", "t": self.ts(), "row_s": signals.BTR_ROW_S, "rows": btr_rows})
        msgs.extend(self._signals(real_dt))
        return msgs

    def spawner_new_since(self, dt: float) -> list[Track]:
        """Цілі, що зʼявилися на цьому підкроці (first_seen == поточний час)."""
        return [tr for tr in self.tracks.values() if abs(tr.first_seen - self.t) < 1e-9]
