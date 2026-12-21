"""Фонові цілі для перевірки адаптивного відображення під навантаженням (параметр ?load=N).

До основного сценарію додається N живих цілей, що рухаються за тими самими моделями руху й
так само тримаються свого середовища. Суміш свідомо щільна: якірні стоянки, рибальські флотилії,
групи кораблів противника, бо саме скупчення роблять групування на карті потрібним.

Щоб основний сценарій лишався відтворюваним (той самий seed — та сама обстановка з навантаженням
і без нього), фонові цілі:
- мають свій генератор випадкових чисел і свою нумерацію (від LOAD_ID_START);
- не беруть участі в ураженні (не стріляють і не вражаються);
- не додаються до водоспаду пеленгів ГАС і до випадкових подій AIS;
- не зʼявляються з подією «нова»: на старті вони вже давно в районі.
"""

from __future__ import annotations

import random
from typing import Callable

from . import geo
from .scenario import GROUND_ARRIVE_KM, ROUTE_CONVOY, ROUTE_NORTH, ROUTE_SOUTH
from .tracks import Loiter, Patrol, Static, Track

LOAD_MAX = 2000
LOAD_ID_START = 1000
# Частки суміші (у сумі 1); як саме будується кожна частка — у LoadBuilder.build.
SHARES: dict[str, float] = {
    "anchorage": 0.15,  # нейтральні судна на якірних стоянках (нерухомі, дуже щільно)
    "fishing": 0.20,  # рибальські флотилії
    "transit": 0.15,  # транзитні судна між двома точками
    "neutral_ground": 0.05,  # цивільний транспорт на дорогах
    "neutral_bio": 0.05,  # біологічний шум (ГАС)
    "friend_sea": 0.06,  # свої патрульні катери
    "friend_air": 0.02,  # свої гелікоптери
    "friend_ground": 0.02,  # свої вантажівки на маршрутах
    "hostile_sea": 0.06,  # групи кораблів і катерів противника далеко в морі
    "hostile_air": 0.03,  # групи БпЛА противника, що барражують над морем
    "hostile_sub": 0.01,  # підводні човни противника
    "unknown_sea": 0.12,  # невідомі малі цілі й катери
    "unknown_air": 0.05,  # невідомі розвідувальні БпЛА
    "unknown_sub": 0.03,  # невідомі підводні апарати
}
FIRST_SEEN_S = -3600.0  # фонові цілі в районі вже годину: без позначки «нова»
# Центри барражування й точки маршрутів. Разом із радіусом барражування (до 4 км) цілі лишаються
# в межах району (geo.AREA_RADIUS_KM = 32 км) і не прибираються як такі, що вийшли.
SEA_FAR_KM = (20.0, 27.0)  # де тримаються ворожі групи: далі за дальність своїх засобів
SEA_MID_KM = (6.0, 25.0)
TRANSIT_KM = (8.0, 27.0)
ZONE_CLEARANCE_KM = 3.0  # центри барражування не ближче до зони обмеження, ніж її радіус + це
ROUTES = (ROUTE_SOUTH, ROUTE_NORTH, ROUTE_CONVOY)


def counts(n: int) -> dict[str, int]:
    """Розкласти n на частки SHARES; остачу від округлення дістають рибалки."""
    out = {key: int(n * share) for key, share in SHARES.items()}
    out["fishing"] += n - sum(out.values())
    return out


class LoadBuilder:
    def __init__(self, rng: random.Random, next_id: Callable[[str], str]):
        self.rng = rng
        self.next_id = next_id
        self.tracks: list[Track] = []

    # --- точки ----------------------------------------------------------------------------------

    def sea_point(self, r1: float, r2: float, margin: float = 1.0, clear_zone: bool = True) -> geo.Point:
        for _ in range(200):
            p = geo.from_polar(self.rng.uniform(0, 360), self.rng.uniform(r1, r2))
            if not geo.at_sea(p, margin):
                continue
            if clear_zone and geo.dist(p, geo.RESTRICTED_CENTER) < geo.RESTRICTED_RADIUS_KM + ZONE_CLEARANCE_KM:
                continue
            return p
        return geo.from_polar(130, (r1 + r2) / 2)

    def near(self, c: geo.Point, spread: float, layer: str) -> geo.Point:
        for _ in range(40):
            p = (c[0] + self.rng.uniform(-spread, spread), c[1] + self.rng.uniform(-spread, spread))
            if layer == "air" or geo.at_sea(p, geo.COAST_MARGIN_KM):
                return p
        return c

    # --- цілі -----------------------------------------------------------------------------------

    def add(self, prefix: str, layer: str, aff: str, kind: str, p: geo.Point, kn: float, behavior, **kw) -> Track:
        tr = Track(self.next_id(prefix), layer, aff, kind, p[0], p[1], self.rng.uniform(0, 360), kn, behavior,
                   first_seen=FIRST_SEEN_S, seed=self.rng.randint(1, 10_000), background=True, **kw)
        self.tracks.append(tr)
        return tr

    def groups(self, total: int, size: tuple[int, int], make: Callable[[geo.Point], None], center: Callable[[], geo.Point]) -> None:
        """Розбити total цілей на групи розміру size навколо центрів center()."""
        left = total
        while left > 0:
            k = min(left, self.rng.randint(*size))
            c = center()
            for _ in range(k):
                make(c)
            left -= k

    def loiter(self, c: geo.Point, radius: float) -> Loiter:
        return Loiter(c, radius, self.rng.uniform(50, 110))

    def route_point(self) -> tuple[list[geo.Point], int, geo.Point]:
        route = self.rng.choice(ROUTES)
        k = self.rng.randrange(len(route))
        a, b = route[k], route[(k + 1) % len(route)]
        s = self.rng.random()
        return route, (k + 1) % len(route), (a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s)

    def build(self, n: int) -> list[Track]:
        c = counts(n)
        rng = self.rng
        ais = lambda: rng.random() > 0.1  # noqa: E731

        # Якірні стоянки: 2–4 щільні скупчення нерухомих суден.
        stands = [self.sea_point(6, 16) for _ in range(rng.randint(2, 4))]
        for _ in range(c["anchorage"]):
            p = self.near(rng.choice(stands), 1.2, "surface")
            self.add("N", "surface", "neutral", rng.choice(["cargo", "cargo", "tanker"]), p, 0.0, Static(), ais=True)

        self.groups(c["fishing"], (8, 25), lambda ctr: self.add(
            "N", "surface", "neutral", "fishing", self.near(ctr, 1.5, "surface"), rng.uniform(2, 5),
            self.loiter(ctr, 2.0), ais=ais()), lambda: self.sea_point(*SEA_MID_KM))

        for _ in range(c["transit"]):
            a, b = self.sea_point(*TRANSIT_KM), self.sea_point(*TRANSIT_KM)
            self.add("N", "surface", "neutral", rng.choice(["cargo", "tanker"]), a, rng.uniform(8, 14),
                     Patrol([a, b], jitter_km=1.0, arrive_km=1.0), ais=ais())

        for _ in range(c["neutral_ground"]):
            route, i, p = self.route_point()
            tr = self.add("N", "ground", "neutral", rng.choice(["car", "car", "truck"]), p, rng.uniform(15, 30),
                          Patrol(route, i=i, jitter_km=0.0, arrive_km=GROUND_ARRIVE_KM))
            tr.hdg = tr.course = geo.heading_to(p, route[i])

        for _ in range(c["neutral_bio"]):
            p = self.sea_point(*SEA_MID_KM)
            self.add("N", "subsurface", "neutral", "bio", p, rng.uniform(0.5, 2), self.loiter(p, 1.5),
                     sensor="sonar_active", depth_m=(0, 15))

        for _ in range(c["friend_sea"]):
            pts = [self.sea_point(3, 14) for _ in range(3)]
            self.add("F", "surface", "friend", "patrol", pts[0], rng.uniform(12, 20), Patrol(pts), ais=True)

        for _ in range(c["friend_air"]):
            p = self.sea_point(2, 15, clear_zone=False)
            self.add("F", "air", "friend", "helicopter", p, rng.uniform(90, 120), self.loiter(p, 4.0), alt_m=round(rng.uniform(200, 600)))

        for _ in range(c["friend_ground"]):
            route, i, p = self.route_point()
            tr = self.add("F", "ground", "friend", "truck", p, rng.uniform(18, 26),
                          Patrol(route, i=i, jitter_km=0.0, arrive_km=GROUND_ARRIVE_KM))
            tr.hdg = tr.course = geo.heading_to(p, route[i])

        # Противник тримається групами далеко в морі й повільно: на карті це щільні скупчення,
        # які адаптивний шар не має права згрупувати.
        self.groups(c["hostile_sea"], (3, 8), lambda ctr: self.add(
            "H", "surface", "hostile", rng.choice(["boat", "boat", "warship"]), self.near(ctr, 0.8, "surface"),
            rng.uniform(4, 10), self.loiter(ctr, 2.5), ais=False), lambda: self.sea_point(*SEA_FAR_KM))
        self.groups(c["hostile_air"], (3, 6), lambda ctr: self.add(
            "H", "air", "hostile", "uav", self.near(ctr, 0.8, "air"), rng.uniform(80, 100), self.loiter(ctr, 3.0),
            alt_m=round(rng.uniform(150, 500))), lambda: self.sea_point(*SEA_FAR_KM))
        for _ in range(c["hostile_sub"]):
            p = self.sea_point(*SEA_FAR_KM)
            self.add("H", "subsurface", "hostile", "submarine", p, rng.uniform(3, 6), self.loiter(p, 4.0),
                     sensor="sonar_passive", depth_m=(15, 30), span_km=(-3.0, 3.0))

        self.groups(c["unknown_sea"], (1, 6), lambda ctr: self.add(
            "U", "surface", "unknown", rng.choice(["small", "small", "boat"]), self.near(ctr, 1.0, "surface"),
            rng.uniform(3, 8), self.loiter(ctr, 2.0), ais=False), lambda: self.sea_point(*SEA_MID_KM))
        for _ in range(c["unknown_air"]):
            p = self.sea_point(*SEA_MID_KM)
            self.add("U", "air", "unknown", "uav_recon", p, rng.uniform(60, 80), self.loiter(p, 4.0), alt_m=round(rng.uniform(1200, 2500)))
        for i in range(c["unknown_sub"]):
            p = self.sea_point(*SEA_MID_KM)
            if i % 5 == 0:  # кожен пʼятий — лише пеленг (пасивна ГАС), решта — точне положення
                self.add("U", "subsurface", "unknown", "uuv", p, rng.uniform(2, 4), self.loiter(p, 2.0),
                         sensor="sonar_passive", depth_m=(6, 14), span_km=(-1.0, 1.4))
            else:
                self.add("U", "subsurface", "unknown", "uuv", p, rng.uniform(2, 4), self.loiter(p, 2.0),
                         sensor="sonar_active", depth_m=(6, 14))

        return self.tracks


def background_tracks(n: int, seed: int) -> list[Track]:
    """n фонових цілей (0…LOAD_MAX) для заданого seed. Нумерація — від LOAD_ID_START за префіксом."""
    n = max(0, min(LOAD_MAX, int(n)))
    if not n:
        return []
    ids = {p: LOAD_ID_START for p in "HUFN"}

    def next_id(prefix: str) -> str:
        ids[prefix] += 1
        return f"{prefix}-{ids[prefix]}"

    return LoadBuilder(random.Random(f"load:{seed}:{n}"), next_id).build(n)


def load_rng(seed: int) -> random.Random:
    """Окремий генератор для руху фонових цілей, щоб не зсувати випадковість основного сценарію."""
    return random.Random(f"load-motion:{seed}")

