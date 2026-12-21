"""Сценарій «Одеса»: початкова обстановка (як у макеті UI) і хвилі нових цілей.

Шари: surface (надводні), subsurface (підводні), air (повітряні), ground (наземні).
"""

from __future__ import annotations

import random
from typing import Callable

from . import geo
from .tracks import Fleeting, Goto, Loiter, Patrol, Static, Straight, Track

KIND_LABEL = {
    "warship": "корабель", "boat": "катер", "usv": "БЕК", "small": "мала ціль", "patrol": "патрульний катер",
    "cargo": "вантажне судно", "tanker": "танкер", "fishing": "рибальське судно",
    "submarine": "підводний човен", "uuv": "НПА", "mine": "міноподібний обʼєкт", "bio": "біологічний шум",
    "fighter": "винищувач", "helicopter": "гелікоптер", "uav": "ударний БпЛА", "uav_recon": "розвідувальний БпЛА",
    "sam": "мобільна вогнева група", "truck": "вантажівка", "apc": "бронетранспортер", "car": "автомобіль",
}
# Як називати групу в текстах подій (за типом членів групи).
GROUP_LABEL = {"usv": "Рій БЕК", "uav": "Група ударних БпЛА"}
# Маршрути наземної техніки (усі точки й відрізки — на суші, далі 0,4 км від води; перевірено тестом).
# Туди й назад: останні точки повторюються у зворотному порядку, щоб не різати навпростець через лиман.
ROUTE_SOUTH = [(-2.5, -1.5), (-3, -7), (-4.5, -12), (-13.5, -13), (-13, -18), (-9.5, -22.5), (-13, -18), (-13.5, -13), (-4.5, -12), (-3, -7)]
# Північний маршрут іде Пересипом — вузьким перешийком між Куяльницьким лиманом і морем.
_PERESYP = [(-1.2, 4.6), (-0.5, 5.4), (-0.2, 6.3), (0.3, 7.3)]
ROUTE_NORTH = [(-2.2, 3.2), *_PERESYP, (1.5, 9.5), (6, 11.5), (12, 15), (16, 16.8), (12, 15), (6, 11.5), (1.5, 9.5), *reversed(_PERESYP)]
GROUND_ARRIVE_KM = 0.2  # техніка проходить точку маршруту впритул, щоб не зрізати кути до води
ROUTE_CONVOY = [(-8, -2), (-13.5, -13), (-12.5, -19), (-9.5, -22.5), (-12.5, -19), (-13.5, -13)]
# Цілі ударних БпЛА: порт, порт Південний, місто.
UAV_TARGETS = [(0.4, 0.6), (20.6, 14.4), (-2.5, -4.0)]
OUTBOUND_END = (16.5, -4.5)
FAIRWAY_END = (15.5, -4.2)
PIVDENNYI = (20.6, 14.4)


def initial_tracks() -> list[Track]:
    """Обстановка на старті — та сама, що в макеті UI."""
    to_port = lambda **kw: Goto(geo.PORT, arrive_km=0.4, **kw)  # noqa: E731
    t: list[Track] = []
    add = t.append

    def surf(id_, aff, kind, x, y, kn, beh, hdg=0.0, ais=None, group=None):
        tr = Track(id_, "surface", aff, kind, x, y, hdg, kn, beh, first_seen=-600.0, ais=ais, group=group, seed=len(t) + 1)
        if isinstance(beh, Goto):
            tr.hdg = geo.heading_to((x, y), beh.dst)
        add(tr)

    surf("H-21", "hostile", "warship", 22, -12, 18, Goto((8, -4), arrive_km=1.0, then=Loiter((8, -4), 3.0, 90)), ais=False)
    surf("H-22", "hostile", "boat", 24, 4, 30, Goto(geo.PORT_GATE, arrive_km=0.5), hdg=262, ais=False)
    for i, (x, y) in enumerate([(9.0, -10.0), (9.5, -10.4), (8.6, -9.6), (9.8, -9.8), (9.2, -10.8)]):
        surf(f"U-4{i}", "unknown", "usv", x, y, 38, to_port(), ais=False, group="swarm-1")
    surf("U-45", "unknown", "boat", 3.9, 0.6, 6, Loiter((3.6, 0.8), 1.4, 60), hdg=200, ais=False)
    surf("U-46", "unknown", "small", 16, -2, 4, Fleeting(150), hdg=40, ais=False)
    surf("F-21", "friend", "patrol", 12.5, -4.6, 22, Patrol([(12.5, -4.6), (8, -9), (3.5, -6), (8, -2)]), ais=True)
    surf("F-22", "friend", "patrol", 6.5, 6.5, 20, Patrol([(6.5, 6.5), (12, 9.8), (10, 4), (5, 3.5)]), ais=True)
    surf("N-21", "neutral", "cargo", 9.1, -2.0, 11, Goto(geo.PORT_GATE, arrive_km=0.5), ais=True)
    surf("N-22", "neutral", "tanker", 17, 11, 9, Goto(PIVDENNYI, arrive_km=0.6), ais=True)
    surf("N-23", "neutral", "cargo", 5, -0.6, 10, Goto(OUTBOUND_END, arrive_km=1.0, then=Straight()), ais=True)
    surf("N-24", "neutral", "fishing", -2.5, -19.5, 5, Loiter((-1.5, -19.5), 3.0, 80), hdg=200, ais=True)
    surf("N-25", "neutral", "fishing", 10, 9.4, 4, Loiter((10, 8.2), 2.0, 80), hdg=90, ais=True)

    def sub(id_, aff, kind, x, y, kn, beh, sensor, depth, span=None, hdg=0.0):
        tr = Track(id_, "subsurface", aff, kind, x, y, hdg, kn, beh, first_seen=-600.0, sensor=sensor,
                   depth_m=depth, span_km=span, seed=len(t) + 1)
        if isinstance(beh, Goto):
            tr.hdg = geo.heading_to((x, y), beh.dst)
        add(tr)

    sub("H-41", "hostile", "submarine", 13, -14, 6, Goto((6, -4), arrive_km=1.0, then=Loiter((6, -4), 4.0, 120)),
        "sonar_passive", (15, 25), (-3.0, 3.0))
    sub("U-50", "unknown", "uuv", 4.8, -3.8, 4, to_port(), "sonar_passive", (8, 12), (-1.0, 1.4))
    sub("U-61", "unknown", "mine", 11.1, -2.7, 0, Static(), "sonar_active", (20, 20))
    sub("F-70", "friend", "uuv", 8.5, 0.5, 3, Goto((11.1, -2.7), arrive_km=0.25, then="stop"), "sonar_active", (12, 12))
    sub("N-80", "neutral", "bio", 3.5, -12, 1, Loiter((3.5, -12), 1.5, 120), "sonar_passive", (0, 15), (-2.5, 2.5))

    def air(id_, aff, kind, x, y, kn, beh, alt, hdg=0.0, group=None):
        tr = Track(id_, "air", aff, kind, x, y, hdg, kn, beh, first_seen=-600.0, alt_m=alt, group=group, seed=len(t) + 1)
        if isinstance(beh, Goto):
            tr.hdg = tr.course = geo.heading_to((x, y), beh.dst)
        add(tr)

    air("F-31", "friend", "fighter", -20, -10, 420, Patrol([(-25, 15), (5, 25), (25, 5), (5, -25), (-20, -10)], arrive_km=5.0, jitter_km=3.0), 7000, hdg=0)
    air("F-32", "friend", "helicopter", -1, -4, 110, Loiter((-1, -4), 4.0, 60), 300, hdg=90)
    air("U-33", "unknown", "uav_recon", 12, -10, 70, Loiter((12, -10), 4.0, 90), 1800, hdg=200)
    hx, hy = geo.from_polar(140, 27)
    air("H-34", "hostile", "uav", hx, hy, 100, Goto(geo.PORT, arrive_km=0.4), 300)

    def ground(id_, aff, kind, x, y, kn, beh, hdg=0.0, group=None):
        tr = Track(id_, "ground", aff, kind, x, y, hdg, kn, beh, first_seen=-600.0, group=group, seed=len(t) + 1)
        add(tr)

    ground("F-35", "friend", "sam", -2.5, -1.5, 22, Patrol(ROUTE_SOUTH, jitter_km=0.0, arrive_km=GROUND_ARRIVE_KM), hdg=190)
    ground("F-36", "friend", "sam", -2.2, 3.2, 20, Patrol(ROUTE_NORTH, jitter_km=0.0, arrive_km=GROUND_ARRIVE_KM), hdg=30)
    for i, (x, y) in enumerate([(-6.0, -1.5), (-6.6, -1.8), (-7.2, -2.1)]):
        ground(f"F-3{7 + i}", "friend", "truck", x, y, 24, Patrol(ROUTE_CONVOY, jitter_km=0.0, arrive_km=GROUND_ARRIVE_KM), hdg=240, group="convoy-1")
    ground("U-38", "unknown", "car", -1.8, -1.6, 15, Loiter((-2.0, -2.0), 1.5, 50), hdg=0)
    return t


class Spawner:
    """Хвилі нових цілей: цивільний трафік, рибалки й загрози. Детермінований для заданого seed."""

    def __init__(self, rng: random.Random, next_id: Callable[[str], str]):
        self.rng = rng
        self.next_id = next_id
        self.timers = {"inbound": 90.0, "outbound": 150.0, "fishing": 60.0, "threat": 240.0, "air": 200.0}
        self.swarm_no = 1
        self.uav_wave_no = 0

    def _sea_point(self, b1: float, b2: float, r1: float, r2: float) -> geo.Point:
        for _ in range(60):
            p = geo.from_polar(self.rng.uniform(b1, b2), self.rng.uniform(r1, r2))
            if geo.at_sea(p, margin_km=1.0):
                return p
        return geo.from_polar(120, (r1 + r2) / 2)

    def step(self, dt: float, t: float, tracks: dict[str, Track]) -> list[Track]:
        out: list[Track] = []
        for key in self.timers:
            self.timers[key] -= dt
        rng = self.rng
        seed = lambda: rng.randint(1, 10_000)  # noqa: E731

        if self.timers["inbound"] <= 0:
            self.timers["inbound"] = rng.uniform(180, 300)
            kind = rng.choice(["cargo", "cargo", "tanker"])
            x, y = FAIRWAY_END[0] + rng.uniform(-0.5, 0.8), FAIRWAY_END[1] + rng.uniform(-0.6, 0.4)
            out.append(Track(self.next_id("N"), "surface", "neutral", kind, x, y, 0, rng.uniform(9, 13),
                             Goto(geo.PORT_GATE, arrive_km=0.5), t, ais=True, seed=seed()))

        if self.timers["outbound"] <= 0:
            self.timers["outbound"] = rng.uniform(240, 360)
            x, y = geo.PORT_GATE[0] + 0.4, geo.PORT_GATE[1] - 0.2
            out.append(Track(self.next_id("N"), "surface", "neutral", rng.choice(["cargo", "tanker"]), x, y, 0,
                             rng.uniform(9, 12), Goto(OUTBOUND_END, arrive_km=1.0, then=Straight()), t, ais=True, seed=seed()))

        if self.timers["fishing"] <= 0:
            self.timers["fishing"] = rng.uniform(200, 400)
            if sum(1 for tr in tracks.values() if tr.kind == "fishing" and not tr.background) < 4:
                c = self._sea_point(40, 200, 6, 16)
                out.append(Track(self.next_id("N"), "surface", "neutral", "fishing", c[0], c[1], rng.uniform(0, 360),
                                 rng.uniform(3, 6), Loiter(c, 2.5, 80), t, ais=rng.random() > 0.15, seed=seed()))

        if self.timers["threat"] <= 0:
            self.timers["threat"] = rng.uniform(300, 480)
            out.extend(self._threat(t, tracks, seed))

        if self.timers["air"] <= 0:
            self.timers["air"] = rng.uniform(300, 480)
            out.extend(self._air(t, seed))
        return out

    def _air(self, t: float, seed) -> list[Track]:
        """Повітряна загроза: група ударних БпЛА з моря або розвідувальний БпЛА, що проходить район."""
        rng = self.rng
        if rng.random() < 0.75:
            self.uav_wave_no += 1
            group = f"uav-{self.uav_wave_no}"
            target = rng.choice(UAV_TARGETS)
            c = self._sea_point(110, 175, 27, 29)
            res = []
            for _ in range(rng.randint(3, 6)):
                x, y = c[0] + rng.uniform(-0.8, 0.8), c[1] + rng.uniform(-0.8, 0.8)
                tr = Track(self.next_id("H"), "air", "hostile", "uav", x, y, 0, rng.uniform(90, 110),
                           Goto(target, arrive_km=0.4), t, alt_m=round(rng.uniform(150, 500)), group=group, seed=seed())
                tr.hdg = tr.course = geo.heading_to((x, y), target)
                res.append(tr)
            return res
        p = self._sea_point(80, 200, 27, 29)
        hdg = (geo.bearing_deg(*p) + 180 + rng.uniform(-40, 40)) % 360  # перетинає район
        return [Track(self.next_id("U"), "air", "unknown", "uav_recon", p[0], p[1], hdg, rng.uniform(60, 80),
                      Straight(), t, alt_m=round(rng.uniform(1200, 2500)), seed=seed())]

    def _threat(self, t: float, tracks: dict[str, Track], seed) -> list[Track]:
        rng = self.rng
        swarms = {tr.group for tr in tracks.values() if tr.group}
        options = ["boat", "small", "uuv", "submarine", "warship"] + (["swarm"] * 2 if len(swarms) < 2 else [])
        choice = rng.choice(options)
        if choice == "swarm":
            self.swarm_no += 1
            group = f"swarm-{self.swarm_no}"
            c = self._sea_point(95, 175, 12, 15)
            n = rng.randint(4, 6)
            res = []
            for _ in range(n):
                x, y = c[0] + rng.uniform(-0.6, 0.6), c[1] + rng.uniform(-0.6, 0.6)
                tr = Track(self.next_id("U"), "surface", "unknown", "usv", x, y, 0, rng.uniform(34, 40),
                           Goto(geo.PORT, arrive_km=0.4), t, ais=False, group=group, seed=seed())
                tr.hdg = geo.heading_to((x, y), geo.PORT)
                res.append(tr)
            return res
        if choice == "boat":
            p = self._sea_point(60, 150, 18, 24)
            return [Track(self.next_id("H"), "surface", "hostile", "boat", p[0], p[1], geo.heading_to(p, geo.PORT_GATE),
                          rng.uniform(26, 34), Goto(geo.PORT_GATE, arrive_km=0.5), t, ais=False, seed=seed())]
        if choice == "small":
            p = self._sea_point(70, 170, 8, 18)
            return [Track(self.next_id("U"), "surface", "unknown", "small", p[0], p[1], rng.uniform(0, 360),
                          rng.uniform(2, 6), Fleeting(rng.uniform(90, 200)), t, ais=False, seed=seed())]
        if choice == "warship":
            p = self._sea_point(100, 160, 24, 28)
            hdg = (geo.bearing_deg(*p) + rng.choice([80, -80])) % 360
            return [Track(self.next_id("H"), "surface", "hostile", "warship", p[0], p[1], hdg, rng.uniform(14, 20),
                          Straight(), t, ais=False, seed=seed())]
        if choice == "uuv":
            p = self._sea_point(90, 160, 7, 10)
            tr = Track(self.next_id("U"), "subsurface", "unknown", "uuv", p[0], p[1], 0, rng.uniform(3, 5),
                       Goto(geo.PORT, arrive_km=0.4), t, sensor="sonar_passive", depth_m=(6, 14), span_km=(-1.0, 1.4), seed=seed())
            tr.hdg = geo.heading_to(p, geo.PORT)
            return [tr]
        # підводний човен: проходить район на відстані
        p = self._sea_point(110, 170, 18, 22)
        hdg = (geo.bearing_deg(*p) + rng.choice([90, -90])) % 360
        return [Track(self.next_id("H"), "subsurface", "hostile", "submarine", p[0], p[1], hdg, rng.uniform(4, 8),
                      Straight(), t, sensor="sonar_passive", depth_m=(15, 30), span_km=(-3.0, 3.0), seed=seed())]


def describe(tr: Track) -> str:
    """Коротка назва цілі для текстів подій: «U-47 (катер, без AIS)»."""
    extra = []
    extra.append(KIND_LABEL.get(tr.kind, tr.kind))
    if tr.layer == "air" and tr.alt_m:
        extra.append(f"висота {round(tr.alt_m)} м")
    if tr.layer == "surface" and tr.ais is False and tr.aff != "friend":
        extra.append("без AIS")
    return f"{tr.id} ({', '.join(extra)})"


def targets_word(n: int) -> str:
    """«1 ціль», «3 цілі», «5 цілей»."""
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} ціль"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} цілі"
    return f"{n} цілей"


def fmt_km(v: float) -> str:
    return f"{v:.1f}".replace(".", ",")


def round_bearing(b: float) -> int:
    return int(round(b)) % 360

