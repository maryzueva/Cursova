"""Геометрія району Одеси.

Усі розрахунки симуляції йдуть у локальних кілометрах від РЛС в одеському порту:
x — на схід, y — на північ. Назовні (у повідомленнях) — широта й довгота WGS-84.
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence

Point = tuple[float, float]

# Точка відліку: РЛС і ГАС в одеському порту.
ORIGIN_LAT = 46.484
ORIGIN_LON = 30.748
KM_PER_DEG_LAT = 111.2
KM_PER_DEG_LON = 111.32 * math.cos(math.radians(ORIGIN_LAT))

KNOT_KM_H = 1.852

# Обʼєкт охорони (порт) і ворота порту.
PORT: Point = (0.4, 0.6)
PORT_GATE: Point = (1.9, 0.4)
# Підхідний канал: від воріт порту у відкрите море.
FAIRWAY: tuple[Point, Point] = (PORT_GATE, (15.0, -4.0))
FAIRWAY_HALF_WIDTH_KM = 0.8
# Зона обмеження судноплавства перед портом.
RESTRICTED_CENTER: Point = (3.5, 1.0)
RESTRICTED_RADIUS_KM = 2.0
# Донна антена ГАС: гідрофони вздовж азимута 100°.
HYDROPHONE_BEARING = 100.0
HYDROPHONE_RANGES_KM = (0.9, 1.4, 1.9, 2.4, 2.9, 3.4)
# Межа району: цілі далі цього прибираються.
AREA_RADIUS_KM = 32.0

# Берегова лінія (стилізована за реальними обрисами): від Затоки й Санжійки на південному заході
# через Чорноморськ, Великий Фонтан, Аркадію, Ланжерон, порт, Пересип, Лузанівку до Григорівки,
# порту Південний, Тилігульського лиману й Очакова на сході. Суходіл — на північ і захід від лінії.
COASTLINE: list[Point] = [
    (-34, -64), (-28, -56), (-24.5, -50.5), (-21.3, -46.0), (-18.5, -42.8), (-15.2, -39.4), (-13.6, -36.0),
    (-11.3, -31.6), (-9.4, -27.1), (-7.9, -22.7), (-6.7, -20.6), (-6.4, -19.3), (-5.2, -18.4), (-3.7, -17.1),
    (-2.0, -14.3), (-1.0, -12.6), (-0.2, -11.2), (0.9, -8.8), (1.8, -6.1), (1.8, -3.6), (1.3, -2.4), (0.8, -1.1),
    (0.3, -0.7), (-0.3, 0.7), (-0.8, 2.3), (-0.5, 4.0), (0.5, 5.7), (1.8, 7.1), (3.2, 8.4), (4.8, 9.0),
    (8.2, 9.6), (10.2, 11.0), (11.7, 12.6), (13.4, 14.2), (14.7, 15.7), (16.6, 15.4), (18.5, 14.9), (20.1, 14.6),
    (21.4, 14.7), (24, 15.4), (27, 16.2), (29.4, 16.6), (30.8, 16.7), (34.6, 16.2), (40, 15.6), (46, 15.0),
    (52, 14.8), (58, 15.0), (61.5, 15.1), (64, 14),
]
_LAND: list[Point] = [(-120, -120), (-40, -120), *COASTLINE, (120, 14), (120, 120), (-120, 120)]
# Лимани — вода на суходолі: наземна техніка їх обʼїжджає (ті самі обриси, що на схемі UI).
LIMANS: list[list[Point]] = [
    # Куяльницький і Хаджибейський
    [(-1.1, 5.6), (-0.7, 8), (-1.0, 12), (-1.7, 16), (-2.3, 21), (-3.1, 21), (-2.6, 15.5), (-2.0, 11), (-1.9, 7.6)],
    [(-4.6, 5.2), (-5.4, 9), (-6.9, 13), (-8.4, 18), (-9.8, 22.5), (-11, 22), (-9.6, 16.5), (-8.1, 11.5), (-6.4, 7.4), (-5.4, 5)],
    # Сухий лиман (Чорноморськ)
    [(-6.6, -19.0), (-6.1, -19.6), (-8.4, -17.8), (-10.4, -15.8), (-12.0, -13.9), (-12.6, -14.6), (-10.8, -16.6), (-8.7, -18.6)],
    # Дністровський (Затока)
    [(-21.3, -46.0), (-24.5, -50.5), (-29.2, -47.4), (-33.2, -40.2), (-36.2, -33), (-34.2, -28.6), (-31.4, -30.4), (-28.2, -36.4), (-24.4, -42.2)],
    # Аджалицький (порт Південний) і Тилігульський
    [(20.1, 14.6), (21.4, 14.7), (21.6, 17), (21.2, 20), (20.9, 23), (20.2, 23), (20.4, 19.5), (20.6, 17)],
    [(29.4, 16.6), (30.8, 16.7), (31.5, 20), (31.0, 25), (32.5, 30), (33.0, 36), (32.0, 42), (31.0, 42), (30.8, 36), (29.6, 30), (29.9, 25), (29.6, 20)],
]
# Судна тримаються не ближче за цю відстань від берега (крім підходу до причалу): обриси берега
# в моделі наближені, а на супутниковій карті ціль біля самого берега виглядала б на суходолі.
COAST_MARGIN_KM = 0.6
# Маршрути наземної техніки прокладено не ближче за SHORE_MARGIN_KM до води; під час руху
# техніка не підʼїжджає до води ближче за GROUND_HARD_MARGIN_KM (запас на блукання курсу).
SHORE_MARGIN_KM = 0.4
GROUND_HARD_MARGIN_KM = 0.15


# --- Перетворення координат -----------------------------------------------------------------

def to_latlon(x: float, y: float) -> tuple[float, float]:
    return ORIGIN_LAT + y / KM_PER_DEG_LAT, ORIGIN_LON + x / KM_PER_DEG_LON


def to_xy(lat: float, lon: float) -> Point:
    return (lon - ORIGIN_LON) * KM_PER_DEG_LON, (lat - ORIGIN_LAT) * KM_PER_DEG_LAT


def from_polar(bearing_deg: float, range_km: float) -> Point:
    a = math.radians(bearing_deg)
    return math.sin(a) * range_km, math.cos(a) * range_km


def bearing_deg(x: float, y: float) -> float:
    """Азимут від РЛС/ГАС, градуси за годинниковою стрілкою від півночі."""
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def heading_to(src: Point, dst: Point) -> float:
    return bearing_deg(dst[0] - src[0], dst[1] - src[1])


def dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def velocity_km_s(hdg_deg: float, spd_kn: float) -> Point:
    v = spd_kn * KNOT_KM_H / 3600.0
    a = math.radians(hdg_deg)
    return math.sin(a) * v, math.cos(a) * v


# --- Суходіл і море --------------------------------------------------------------------------

def _inside(p: Point, poly: Sequence[Point]) -> bool:
    x, y = p
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


# Кеш «суходіл чи море» на сітці: для кожної клітинки один раз рахуємо, чи її центр на суходолі,
# і відстань від центру до берегової лінії. Якщо берег далі за півдіагональ клітинки, уся клітинка
# лежить по один бік берега, і точний тест «точка в полігоні» не потрібен. Біля берега тест точний.
# Результат той самий, що й без кешу; це лише прискорення (сотні й тисячі цілей під навантаженням).
LAND_CELL_KM = 0.25
_HALF_DIAG_KM = LAND_CELL_KM * math.sqrt(2) / 2
_LAND_EDGES = list(zip(_LAND, _LAND[1:] + _LAND[:1]))
_land_cells: dict[tuple[int, int], tuple[bool, float]] = {}


def _segment_dist(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    ll = dx * dx + dy * dy
    s = 0.0 if ll == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / ll))
    return math.hypot(p[0] - a[0] - s * dx, p[1] - a[1] - s * dy)


def _land_cell(p: Point) -> tuple[bool, float]:
    key = (math.floor(p[0] / LAND_CELL_KM), math.floor(p[1] / LAND_CELL_KM))
    info = _land_cells.get(key)
    if info is None:
        c = ((key[0] + 0.5) * LAND_CELL_KM, (key[1] + 0.5) * LAND_CELL_KM)
        info = _land_cells[key] = (_inside(c, _LAND), min(_segment_dist(c, a, b) for a, b in _LAND_EDGES))
    return info


def on_land(p: Point) -> bool:
    land, coast_km = _land_cell(p)
    if coast_km > _HALF_DIAG_KM:
        return land
    return _inside(p, _LAND)


def at_sea(p: Point, margin_km: float = 0.0) -> bool:
    """Точка в морі; з margin — ще й не ближче за margin до берега (перевірка по колу точок)."""
    land, coast_km = _land_cell(p)
    if not land and coast_km - _HALF_DIAG_KM > margin_km:
        return True  # уся клітинка в морі й далі за margin від берега
    if on_land(p):
        return False
    if margin_km <= 0:
        return True
    for k in range(8):
        a = k * math.pi / 4
        if on_land((p[0] + math.cos(a) * margin_km, p[1] + math.sin(a) * margin_km)):
            return False
    return True


def _ring_points(p: Point, r: float) -> list[Point]:
    return [(p[0] + math.cos(k * math.pi / 4) * r, p[1] + math.sin(k * math.pi / 4) * r) for k in range(8)]


def in_liman(p: Point) -> bool:
    return any(_inside(p, poly) for poly in LIMANS)


def is_water(p: Point) -> bool:
    """Море або лиман."""
    return not on_land(p) or in_liman(p)


def drivable(p: Point, margin_km: float = SHORE_MARGIN_KM) -> bool:
    """Наземна техніка може тут бути: суходіл, не лиман і не ближче за margin до води."""
    if is_water(p):
        return False
    return not any(is_water(q) for q in _ring_points(p, margin_km)) if margin_km > 0 else True


# --- Зони ------------------------------------------------------------------------------------

def in_restricted_zone(p: Point) -> bool:
    return dist(p, RESTRICTED_CENTER) <= RESTRICTED_RADIUS_KM


def _circle(center: Point, r: float, n: int = 48) -> list[Point]:
    return [(center[0] + math.cos(2 * math.pi * k / n) * r, center[1] + math.sin(2 * math.pi * k / n) * r) for k in range(n)]


def _corridor(a: Point, b: Point, half: float) -> list[Point]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    nx, ny = -dy / n * half, dx / n * half
    return [(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)]


def _ring(points: Iterable[Point]) -> list[list[float]]:
    pts = [[round(lon, 6), round(lat, 6)] for lat, lon in (to_latlon(x, y) for x, y in points)]
    return pts + [pts[0]]


def zones_geojson() -> dict:
    """Зони для карти UI у GeoJSON (координати [lon, lat])."""
    half = 0.8
    port_box = [(PORT[0] - half, PORT[1] - half), (PORT[0] + half, PORT[1] - half), (PORT[0] + half, PORT[1] + half), (PORT[0] - half, PORT[1] + half)]
    lat0, lon0 = to_latlon(0, 0)
    array = [list(reversed(to_latlon(*from_polar(HYDROPHONE_BEARING, r)))) for r in HYDROPHONE_RANGES_KM]
    feature = lambda fid, props, geom: {"type": "Feature", "id": fid, "properties": props, "geometry": geom}  # noqa: E731
    return {
        "type": "FeatureCollection",
        "features": [
            feature("zone-restricted", {"kind": "restricted", "name": "Зона обмеження судноплавства"},
                    {"type": "Polygon", "coordinates": [_ring(_circle(RESTRICTED_CENTER, RESTRICTED_RADIUS_KM))]}),
            feature("zone-protected", {"kind": "protected", "name": "Порт · обʼєкт охорони"},
                    {"type": "Polygon", "coordinates": [_ring(port_box)]}),
            feature("fairway", {"kind": "fairway", "name": "Підхідний канал"},
                    {"type": "Polygon", "coordinates": [_ring(_corridor(*FAIRWAY, FAIRWAY_HALF_WIDTH_KM))]}),
            feature("radar", {"kind": "radar", "name": "РЛС", "ranges_km": [5, 10, 15, 20, 25]},
                    {"type": "Point", "coordinates": [round(lon0, 6), round(lat0, 6)]}),
            feature("sonar", {"kind": "sonar", "name": "Донна антена ГАС"},
                    {"type": "LineString", "coordinates": [[round(a, 6), round(b, 6)] for a, b in array]}),
        ],
    }


# --- Зближення з портом ----------------------------------------------------------------------

def cpa(p: Point, hdg_deg: float, spd_kn: float, target: Point = PORT) -> tuple[float, float]:
    """Найменша відстань до цілі (км) і час до неї (хв). Якщо ціль віддаляється — tcpa < 0."""
    vx, vy = velocity_km_s(hdg_deg, spd_kn)
    rx, ry = p[0] - target[0], p[1] - target[1]
    vv = vx * vx + vy * vy
    if vv < 1e-12:
        return math.hypot(rx, ry), 0.0
    t = -(rx * vx + ry * vy) / vv
    return math.hypot(rx + vx * t, ry + vy * t), t / 60.0
