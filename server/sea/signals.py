"""Синтез сигналів для спектрограм. Сигнатури — ті самі, що в макеті UI.

Значення інтенсивності нормовані в [0, 1]; колірну шкалу обирає клієнт.
Шум детермінований і привʼязаний до номера відліку, тому потік безшовний:
кожен новий стовпчик чи рядок продовжує попередні, а не перемальовує їх.
"""

from __future__ import annotations

import math

# Доплерівська спектрограма надводної, повітряної чи наземної цілі: стовпчик = 0,1 с.
# Рядок — доплерівський зсув частоти відбитого сигналу РЛС, f = 2·v/λ, де v — радіальна
# швидкість (плюс — ціль наближається до РЛС). Лінія корпусу стоїть на справжній радіальній
# швидкості цілі, навколо неї — мікродоплер (хитавиця, лопаті, колеса).
RADAR_GHZ = 9.4  # морська РЛС X-діапазону, λ ≈ 3,2 см
DOPPLER_HZ_PER_MS = 2 * RADAR_GHZ * 1e9 / 299_792_458  # ≈ 62,7 Гц на 1 м/с
DOPPLER_VMAX = 40.0  # м/с (±2,5 кГц): шкала для надводних і наземних цілей
# Швидкі повітряні цілі не вмістилися б у ±40 м/с: для них шкала ширша.
DOPPLER_VMAX_KIND = {"fighter": 320.0, "helicopter": 90.0, "uav": 80.0, "uav_recon": 80.0}
DOPPLER_BINS = 96  # від +vmax (індекс 0) до −vmax (останній)
DOPPLER_COL_S = 0.1

# LOFAR підводного контакту: рядок = 2 с, частота від 0 до FMAX.
LOFAR_FMAX = 500.0  # Гц
LOFAR_BINS = 96
LOFAR_ROW_S = 2.0

# Водоспад пеленгів ГАС (BTR): сектор моря 0…200°.
BTR_AZ0 = 0.0
BTR_STEP = 5.0
BTR_BINS = 40
BTR_ROW_S = 5.0

# Яку доплерівську сигнатуру має тип цілі.
DOPPLER_SIGNATURE = {
    "warship": "ship", "cargo": "ship", "tanker": "ship",
    "boat": "boat", "patrol": "boat", "fishing": "boat",
    "usv": "usv",
    "small": "clutter",
    "fighter": "jet", "helicopter": "heli", "uav": "prop", "uav_recon": "prop",
    "sam": "wheels", "truck": "wheels", "apc": "wheels", "car": "wheels",
}
# Яку сигнатуру LOFAR має підводний контакт (і надводні судна як джерела шуму).
LOFAR_SIGNATURE = {
    "submarine": "sub", "uuv": "uuv", "bio": "bio", "mine": "silent",
}
# Гучність джерела для ГАС (0..1) і чи шум переривчастий.
SONAR_LEVEL = {
    "cargo": 0.95, "tanker": 0.85, "warship": 0.7, "boat": 0.55, "patrol": 0.5, "fishing": 0.4,
    "usv": 0.45, "small": 0.0, "submarine": 0.36, "uuv": 0.5, "bio": 0.62, "mine": 0.0,
}


def _noise(a: float, b: float, k: int) -> float:
    x = math.sin(a * 12.9898 + b * 78.233 + k * 37.719) * 43758.5453
    return x - math.floor(x)


def _g(x: float, mu: float, s: float) -> float:
    return math.exp(-((x - mu) ** 2) / (2 * s * s))


def _r(v: float) -> float:
    return round(min(1.0, max(0.0, v)), 3)


def _smooth(t: float, period: float, seed: int, k: int) -> float:
    """Плавний випадковий процес 0..1: нові значення кожні period відліків, між ними — плавний перехід."""
    u = t / period
    i = math.floor(u)
    w = (1 - math.cos(math.pi * (u - i))) / 2
    a = _noise(i, seed * 13.0 + k, 11)
    return a + (_noise(i + 1, seed * 13.0 + k, 11) - a) * w


def _band(v: float, lo: float, hi: float, soft: float) -> float:
    """≈1 між lo і hi, плавно спадає до 0 за краями."""
    return 1 / (1 + math.exp(-(v - lo) / soft)) / (1 + math.exp((v - hi) / soft))


def doppler_span(kind: str) -> float:
    """Межа шкали доплерівської спектрограми для типу цілі, м/с (шкала від +vmax до −vmax)."""
    return DOPPLER_VMAX_KIND.get(kind, DOPPLER_VMAX)


def doppler_column(kind: str, t: int, seed: int = 0, v_r: float = 0.0, level: float = 1.0) -> list[float]:
    """Один стовпчик доплерівської спектрограми для відліку t (0,1 с).

    v_r — радіальна швидкість цілі, м/с (плюс — наближається до РЛС), level — сила відбиття 0..1
    (менша для далеких цілей). Шкала стовпчика — від +doppler_span(kind) до −doppler_span(kind).
    """
    sig = DOPPLER_SIGNATURE.get(kind, "boat")
    vmax = doppler_span(kind)
    step = 2 * vmax / (DOPPLER_BINS - 1)
    s0 = max(0.7, 0.9 * step)  # ширина тонкої лінії: не вужча за роздільність шкали
    sec = t * DOPPLER_COL_S
    ph = seed * 1.7  # кожна ціль гойдається у своїй фазі

    def sm(period: float, k: int) -> float:
        return _smooth(t, period, seed, k)

    lines: list[tuple[float, float, float]] = []  # (центр м/с, ширина м/с, сила)
    band: tuple[float, float, float] | None = None  # (від, до, сила): смуга від коліс
    clutter = 0.0  # відбиття від моря або землі навколо нуля
    if sig == "ship":
        # Велике судно: сильна рівна лінія корпусу, повільна хитавиця з періодом ~8 с.
        c = v_r + 0.35 * math.sin(2 * math.pi * sec / 8.5 + ph) * (0.6 + 0.8 * sm(80, 1))
        a = level * (0.85 + 0.15 * sm(15, 2))
        lines += [(c, s0, a), (c, 1.6, 0.18 * a)]
        clutter = 0.14
    elif sig in ("boat", "usv"):
        # Катер і БЕК: лінія корпусу гойдається на хвилях; коли ніс бʼється об хвилю, лінія
        # ненадовго розмивається на кілька м/с довкола себе. Мотор працює рівно, тож
        # смуг на всю висоту немає. БЕК менший: слабше й нерівніше відбиття, частіші удари.
        period, swing, rcs, slam_every = (3.6, 1.0, 0.95, 6) if sig == "boat" else (2.2, 1.6, 0.75, 4)
        c = v_r + swing * math.sin(2 * math.pi * sec / period + ph) * (0.5 + sm(50, 1))
        a = level * rcs * (0.6 + 0.4 * sm(10, 2))
        slam = max(0.0, sm(slam_every, 3) - 0.7) / 0.3
        lines += [(c, s0, a), (c + 0.8, 2.5, 0.4 * slam * a)]
        clutter = 0.14
    elif sig == "clutter":
        # Відбиття від гребенів хвиль: стабільної лінії немає, слабка пляма біля нуля то є, то зникає.
        on = max(0.0, sm(9, 1) - 0.35) / 0.65
        lines.append((0.3 + 2.4 * (sm(40, 2) - 0.5), 1.4, 0.55 * on * level))
        clutter = 0.14
    elif sig == "jet":
        # Винищувач: корпус і симетричні лінії від лопаток компресора двигуна (JEM).
        c = v_r + 0.4 * math.sin(sec / 3 + ph)
        a = level * (0.8 + 0.2 * sm(8, 2))
        lines += [(c, s0, a), (c + 70, s0, 0.32 * a), (c - 70, s0, 0.32 * a),
                  (c + 140, s0, 0.15 * a), (c - 140, s0, 0.15 * a)]
    elif sig == "heli":
        # Гелікоптер: корпус, втулка гвинта довкола нього і широка мерехтлива смуга від лопатей
        # несного гвинта (кінці лопатей рухаються швидше, ніж уміщує шкала).
        c = v_r + 0.8 * math.sin(2 * math.pi * sec / 5 + ph)
        a = level * (0.85 + 0.15 * sm(10, 2))
        lines += [(c, s0, a), (c, 6.0, 0.3 * a), (c, 70.0, 0.2 * a * (0.6 + 0.4 * _noise(t, seed, 6)))]
    elif sig == "prop":
        # БпЛА з гвинтом: слабкий корпус і бічні лінії від лопатей гвинта на сталій відстані.
        c = v_r + 0.6 * math.sin(2 * math.pi * sec / 4 + ph)
        a = level * (0.55 + 0.35 * sm(8, 2))
        d = 24 + 1.5 * (sm(30, 3) - 0.5)
        lines += [(c, s0, a), (c + d, s0, 0.35 * a), (c - d, s0, 0.35 * a),
                  (c + 2 * d, s0, 0.15 * a), (c - 2 * d, s0, 0.15 * a)]
    elif sig == "wheels":
        # Техніка на колесах: корпус і смуга від коліс — верх колеса рухається вдвічі швидше
        # за машину, низ стоїть, тож відбиття розмазане від 0 до подвоєної швидкості.
        c = v_r + 0.3 * math.sin(2 * math.pi * sec / 2.5 + ph)
        a = level * (0.75 + 0.25 * sm(12, 2))
        lines.append((c, s0, a))
        band = (min(0.0, 2 * v_r), max(0.0, 2 * v_r), 0.2 * a)
        clutter = 0.3
    sea = sig in ("ship", "boat", "usv", "clutter")  # море хвилюється: відбиття не точно на нулі
    clutter_c = 0.4 + 1.0 * (sm(70, 8) - 0.5) if sea else 0.0
    clutter_w = 1.3 if sea else s0
    clutter *= 0.7 + 0.3 * sm(40, 7)
    out = []
    for j in range(DOPPLER_BINS):
        v = vmax - step * j
        i = clutter * _g(v, clutter_c, clutter_w)
        for center, width, strength in lines:
            i += strength * _g(v, center, width)
        if band:
            i += band[2] * (0.7 + 0.3 * _noise(t + seed * 1000.0, j, 2)) * _band(v, band[0], band[1], s0)
        out.append(_r(0.04 + 0.07 * _noise(t + seed * 1000.0, j, 1) + 0.92 * i))
    return out


def lofar_row(kind: str, a: int, seed: int = 0) -> list[float]:
    """Один рядок LOFAR (усі частоти) для відліку a (2 с)."""
    sig = LOFAR_SIGNATURE.get(kind, "ship")
    out = []
    for i in range(LOFAR_BINS):
        f = (i + 0.5) / LOFAR_BINS * LOFAR_FMAX
        v = 0.22 * math.exp(-f / 140) + 0.06 + 0.06 * _noise(i + seed * 1000.0, a, 1)
        def tonal(fc: float, lvl: float, w: float = 3.0) -> None:
            nonlocal v
            v += lvl * _g(f, fc, w)
        if sig == "sub":
            tonal(22, 0.3); tonal(50, 0.5); tonal(100, 0.4); tonal(150, 0.28)
        elif sig == "uuv":
            tonal(24, 0.3); tonal(160, 0.25); tonal(320, 0.65, 2.5)
        elif sig == "ship":
            for n in range(1, 13):
                tonal(n * 25, 0.85 - 0.055 * n, 3.5)
            v += 0.15 * math.exp(-f / 300)
        elif sig == "bio":
            if (a // 5) % 2 == 0:
                tonal(260 + 120 * math.sin(a / 3), 0.6, 7)
            if a % 7 == 0:
                v += 0.45
        out.append(_r(v))
    return out


def btr_row(sources: list[tuple[float, float, bool]], r: int, port_noise: bool = True) -> list[float]:
    """Рядок водоспаду пеленгів. sources: (пеленг°, гучність 0..1, переривчастий)."""
    on = [not blink or _noise(r, idx + 100, 0) > 0.45 for idx, (_, _, blink) in enumerate(sources)]
    out = []
    for col in range(BTR_BINS):
        brg = BTR_AZ0 + (col + 0.5) * BTR_STEP
        v = 0.1 + 0.08 * _noise(r, col + 1, 0)
        if port_noise and brg < 20:
            v += 0.18 * (1 - brg / 20)
        for idx, (b, level, _) in enumerate(sources):
            if not on[idx] or level <= 0:
                continue
            d = ((brg - b + 180) % 360 - 180) / 3.2
            v += level * math.exp(-d * d)
        out.append(_r(v))
    return out
