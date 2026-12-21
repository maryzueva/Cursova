"""Ціль (трек) і моделі її руху."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Optional

from . import geo

Point = geo.Point


@dataclass(frozen=True)
class Motion:
    """Характер руху типу цілі: наскільки швидко вона повертає й наскільки «блукає»."""

    turn_deg_s: float  # найбільша швидкість повороту, °/с
    drift_deg: float  # типове відхилення курсу від заданого (СКВ), °
    drift_tau_s: float  # як довго тримається відхилення курсу, с
    speed_frac: float  # типове відхилення швидкості від номінальної (частка)
    speed_tau_s: float  # як довго тримається відхилення швидкості, с


MOTION: dict[str, Motion] = {
    "warship": Motion(1.5, 4, 90, 0.05, 120),
    "submarine": Motion(1.0, 3, 120, 0.06, 150),
    "cargo": Motion(0.8, 2.5, 120, 0.04, 180),
    "tanker": Motion(0.6, 2, 150, 0.04, 180),
    "patrol": Motion(2.5, 5, 60, 0.08, 90),
    "boat": Motion(4.0, 8, 30, 0.12, 40),
    "usv": Motion(6.0, 10, 20, 0.12, 30),
    "small": Motion(5.0, 12, 20, 0.2, 30),
    "fishing": Motion(2.0, 15, 60, 0.3, 60),
    "uuv": Motion(3.0, 4, 40, 0.08, 60),
    "bio": Motion(3.0, 25, 30, 0.35, 40),
    # повітряні
    "fighter": Motion(3.0, 3, 60, 0.03, 120),
    "helicopter": Motion(6.0, 6, 40, 0.08, 60),
    "uav": Motion(5.0, 4, 30, 0.05, 60),
    "uav_recon": Motion(4.0, 8, 40, 0.1, 60),
    # наземні: їдуть дорогами, тож курс блукає мало, а швидкість — помітно
    "sam": Motion(10.0, 3, 30, 0.15, 40),
    "truck": Motion(10.0, 3, 30, 0.15, 40),
    "apc": Motion(10.0, 4, 30, 0.2, 40),
    "car": Motion(12.0, 4, 30, 0.25, 30),
}
DEFAULT_MOTION = Motion(2.0, 5, 60, 0.1, 60)
SPEED_K_RANGE = (0.5, 1.4)  # межі множника швидкості, щоб ціль не зупинялась і не «летіла»


def _ou(x: float, mean: float, sigma: float, tau: float, dt: float, rng: random.Random) -> float:
    """Крок процесу Орнштейна–Уленбека: випадкове блукання, що повертається до mean."""
    return x + (mean - x) * dt / tau + sigma * math.sqrt(2 * dt / tau) * rng.gauss(0, 1)


def _wrap180(a: float) -> float:
    return (a + 180) % 360 - 180


class Behavior:
    """Модель руху. step() задає бажаний курс (tr.course); повертає й рухає ціль сам трек."""

    def step(self, tr: "Track", dt: float, rng: random.Random) -> None:  # pragma: no cover - інтерфейс
        pass


@dataclass
class Static(Behavior):
    def step(self, tr: "Track", dt: float, rng: random.Random) -> None:
        tr.kn = tr.base_kn = 0.0


@dataclass
class Straight(Behavior):
    """Прямий хід заданим курсом; ціль прибирається, коли вийде за межі району."""

    def step(self, tr: "Track", dt: float, rng: random.Random) -> None:
        pass


@dataclass
class Goto(Behavior):
    """Рух до точки. Після прибуття: 'remove' — прибрати, 'stop' — зупинитися, або інша модель."""

    dst: Point
    arrive_km: float = 0.4
    then: object = "remove"

    def step(self, tr: "Track", dt: float, rng: random.Random) -> None:
        if geo.dist((tr.x, tr.y), self.dst) <= self.arrive_km:
            tr.arrived = True
            if self.then == "remove":
                tr.remove_reason = "arrived"
            elif self.then == "stop":
                tr.behavior = Static()
                tr.kn = tr.base_kn = 0.0
            elif isinstance(self.then, Behavior):
                tr.behavior = self.then
            return
        tr.course = geo.heading_to((tr.x, tr.y), self.dst)


@dataclass
class Loiter(Behavior):
    """Барражування (рибалки, катер у зоні, біошум): повільні зміни курсу в межах кола."""

    center: Point
    radius_km: float
    turn_every_s: float = 60.0
    _next: float = 0.0

    def step(self, tr: "Track", dt: float, rng: random.Random) -> None:
        self._next -= dt
        if geo.dist((tr.x, tr.y), self.center) > self.radius_km:
            tr.course = geo.heading_to((tr.x, tr.y), self.center)
            self._next = self.turn_every_s
        elif self._next <= 0:
            tr.course = (tr.course + rng.uniform(-70, 70)) % 360
            self._next = self.turn_every_s * rng.uniform(0.6, 1.4)


@dataclass
class Patrol(Behavior):
    """Патрулювання по колу точок. Щоразу точка трохи зсувається, тож кола не повторюються.

    arrive_km — коли точку вважати пройденою: для швидких цілей (літак) більше за радіус розвороту.
    """

    waypoints: list[Point]
    i: int = 0
    jitter_km: float = 0.8
    arrive_km: float = 0.5
    _wp: Optional[Point] = None

    def step(self, tr: "Track", dt: float, rng: random.Random) -> None:
        if self._wp is None or geo.dist((tr.x, tr.y), self._wp) < self.arrive_km:
            if self._wp is not None:
                self.i = (self.i + 1) % len(self.waypoints)
            self._wp = self._near(self.waypoints[self.i], tr.layer, rng)
        tr.course = geo.heading_to((tr.x, tr.y), self._wp)

    def _near(self, p: Point, layer: str, rng: random.Random) -> Point:
        for _ in range(8):
            q = (p[0] + rng.uniform(-self.jitter_km, self.jitter_km), p[1] + rng.uniform(-self.jitter_km, self.jitter_km))
            if fits(layer, q):
                return q
        return p


def fits(layer: str, p: Point) -> bool:
    """Чи може ціль цього шару перебувати в точці p."""
    if layer == "air":
        return True
    if layer == "ground":
        return geo.drivable(p)
    return geo.at_sea(p, geo.COAST_MARGIN_KM)


@dataclass
class Fleeting(Behavior):
    """Коротка відмітка (мала ціль або хибна ціль від хвиль): зникає через lifetime секунд."""

    lifetime_s: float
    age: float = 0.0

    def step(self, tr: "Track", dt: float, rng: random.Random) -> None:
        self.age += dt
        if self.age >= self.lifetime_s:
            tr.remove_reason = "faded"


@dataclass
class Track:
    id: str
    layer: str  # 'surface' | 'subsurface'
    aff: str  # friend | hostile | neutral | unknown
    kind: str
    x: float
    y: float
    hdg: float
    kn: float
    behavior: Behavior
    first_seen: float  # секунди часу даних від старту
    ais: Optional[bool] = None
    sensor: str = "radar"  # radar | sonar_passive | sonar_active
    depth_m: Optional[tuple[float, float]] = None
    span_km: Optional[tuple[float, float]] = None  # невизначеність дальності для пасивної ГАС (−, +)
    group: Optional[str] = None
    alt_m: Optional[float] = None  # висота повітряної цілі
    seed: int = 0
    background: bool = False  # фонова ціль навантаження (?load=N), див. load.py
    remove_reason: Optional[str] = None
    destroyed_by: Optional[str] = None  # хто уразив ціль (id своєї одиниці)
    arrived: bool = False
    flags: set[str] = field(default_factory=set)
    course: Optional[float] = None  # бажаний курс від моделі руху; None — тримати поточний
    base_kn: Optional[float] = None  # номінальна швидкість; фактична блукає навколо неї
    _drift: float = 0.0  # поточне відхилення курсу, °
    _speed_k: float = 1.0  # поточний множник швидкості

    def __post_init__(self) -> None:
        if self.course is None:
            self.course = self.hdg
        if self.base_kn is None:
            self.base_kn = self.kn

    def steer(self, dt: float, rng: random.Random) -> None:
        """Повернути до бажаного курсу з обмеженою швидкістю повороту й випадковим блуканням."""
        if not self.base_kn:
            self.kn = 0.0
            return
        m = MOTION.get(self.kind, DEFAULT_MOTION)
        self._drift = _ou(self._drift, 0.0, m.drift_deg, m.drift_tau_s, dt, rng)
        self._speed_k = min(max(_ou(self._speed_k, 1.0, m.speed_frac, m.speed_tau_s, dt, rng), SPEED_K_RANGE[0]), SPEED_K_RANGE[1])
        turn = _wrap180(self.course + self._drift - self.hdg)
        step = m.turn_deg_s * dt
        self.hdg = (self.hdg + max(-step, min(step, turn))) % 360
        self.kn = self.base_kn * self._speed_k

    @property
    def pos(self) -> Point:
        return (self.x, self.y)

    def move(self, dt: float) -> None:
        """Зрушити ціль за dt секунд.

        Судна не заходять на суходіл і в прибережну смугу, наземна техніка — у воду (море й лимани).
        Наткнувшись на межу, ціль розвертається. Повітряні летять куди завгодно.
        """
        if self.kn <= 0:
            return
        vx, vy = geo.velocity_km_s(self.hdg, self.kn)
        nxt = (self.x + vx * dt, self.y + vy * dt)
        if self.layer != "air" and not self._can_enter(nxt):
            self.hdg = self.course = (self.hdg + 180) % 360
            return
        self.x, self.y = nxt

    def _can_enter(self, nxt: Point) -> bool:
        if self.layer == "ground":
            return geo.drivable(nxt, geo.GROUND_HARD_MARGIN_KM)
        if geo.on_land(nxt):
            # Підхід до причалу: останні сотні метрів біля самого берега.
            return isinstance(self.behavior, Goto) and geo.dist(nxt, self.behavior.dst) <= self.behavior.arrive_km + 0.3
        if geo.at_sea(nxt, geo.COAST_MARGIN_KM) or not geo.at_sea(self.pos, geo.COAST_MARGIN_KM):
            return True  # поза прибережною смугою, або вже в ній (порт, фарватер) — лише не на сушу
        return isinstance(self.behavior, Goto) and geo.dist(nxt, self.behavior.dst) <= 3.0

    @property
    def range_km(self) -> float:
        return math.hypot(self.x, self.y)

    @property
    def bearing(self) -> float:
        return geo.bearing_deg(self.x, self.y)
