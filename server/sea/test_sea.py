"""Перевірки генератора морської обстановки.

Запуск з кореня репозиторію:  python -m unittest server.sea.test_sea -v
"""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone

from collections import Counter

from . import geo, load, scenario, signals
from .simulator import SeaSimulator

START = datetime(2026, 12, 13, 14, 30, 0, tzinfo=timezone.utc)


class SeaGeneratorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.sim = SeaSimulator(seed=7, speed=10, start=START)

    def run_for(self, seconds: int) -> list[dict]:
        out: list[dict] = []
        for _ in range(seconds):
            out.extend(self.sim.step(1.0))
        return out

    def test_start_scenario(self) -> None:
        ids = {t["id"] for t in self.sim.snapshot()["tracks"]}
        self.assertEqual(len(ids), 31)
        self.assertTrue({"H-21", "H-22", "U-40", "U-44", "U-45", "U-46", "N-21", "H-41", "U-50", "U-61", "F-70", "N-80"} <= ids)
        layers = {t["layer"] for t in self.sim.snapshot()["tracks"]}
        self.assertEqual(layers, {"surface", "subsurface", "air", "ground"})

    def test_clock_runs_with_speed(self) -> None:
        self.assertEqual(self.sim.ts(), "2026-12-13T14:30:00Z")
        msgs = self.run_for(3)
        self.assertEqual(msgs[0]["type"], "delta")
        self.assertEqual(self.sim.ts(), "2026-12-13T14:30:30Z")  # 3 с реального часу × 10

    def test_tracks_stay_in_their_medium_for_an_hour(self) -> None:
        """Судна — лише на воді, наземна техніка — лише на суші (не в морі й не в лимані)."""
        for _ in range(360):  # 360 с × 10 = 1 година даних
            delta = self.sim.step(1.0)[0]
            for tr in delta["upsert"]:
                p = geo.to_xy(tr["lat"], tr["lon"])
                if tr["layer"] in ("surface", "subsurface"):
                    self.assertFalse(geo.on_land(p), tr["id"])
                elif tr["layer"] == "ground":
                    self.assertFalse(geo.is_water(p), tr["id"])

    def test_ground_routes_are_on_land(self) -> None:
        for route in (scenario.ROUTE_SOUTH, scenario.ROUTE_NORTH, scenario.ROUTE_CONVOY):
            for a, b in zip(route, route[1:] + route[:1]):
                for i in range(41):
                    p = (a[0] + (b[0] - a[0]) * i / 40, a[1] + (b[1] - a[1]) * i / 40)
                    self.assertTrue(geo.drivable(p, geo.SHORE_MARGIN_KM), p)

    def test_air_targets(self) -> None:
        f31 = next(t for t in self.sim.snapshot()["tracks"] if t["id"] == "F-31")
        self.assertEqual((f31["layer"], f31["kind"], f31["alt_m"]), ("air", "fighter", 7000))
        msgs = self.run_for(360)
        texts = [m["text"] for m in msgs if m["type"] == "event"]
        self.assertTrue(any("ударних БпЛА" in t or "БпЛА" in t for t in texts))
        heli = self.sim.select("F-32")[0]
        self.assertEqual(heli["type"], "doppler")

    def test_new_targets_keep_coming(self) -> None:
        self.run_for(360)
        self.assertGreater(len(self.sim.tracks), 8)
        self.assertTrue(any(tid.endswith(("101", "102", "103")) for tid in self.sim.tracks) or self.sim._ids["N"] > 105)

    def test_events_cover_threats_and_zone(self) -> None:
        texts = [m["text"] for m in self.run_for(120) if m["type"] == "event"]
        self.assertTrue(any("Рій БЕК U-40…U-44" in t for t in texts))
        self.assertTrue(any("U-45" in t and "зоні обмеження" in t for t in texts))
        self.assertTrue(any("U-50" in t and "пеленгу" in t for t in texts))

    def test_analysis_fields(self) -> None:
        u40 = next(t for t in self.sim.snapshot()["tracks"] if t["id"] == "U-40")
        self.assertEqual(u40["analysis"]["threat_level"], "danger")
        self.assertLess(u40["analysis"]["cpa_km"], 1.0)
        h41 = next(t for t in self.sim.snapshot()["tracks"] if t["id"] == "H-41")
        self.assertIn("range_span_km", h41)
        self.assertIn("cpa_span_km", h41["analysis"])
        self.assertEqual(h41["depth_m"], [15, 25])

    def test_btr_rows_flow(self) -> None:
        hist = self.sim.btr_history()
        self.assertEqual(len(hist["rows"]), 72)
        self.assertEqual(len(hist["rows"][0]), signals.BTR_BINS)
        rows = [r for m in self.run_for(5) if m["type"] == "btr" for r in m["rows"]]
        self.assertEqual(len(rows), 10)  # 50 с даних / 5 с на рядок

    def test_selected_signal_streams(self) -> None:
        hist = self.sim.select("U-40")[0]
        self.assertEqual((hist["type"], len(hist["cols"]), len(hist["cols"][0])), ("doppler", 100, signals.DOPPLER_BINS))
        live = [m for m in self.run_for(2) if m["type"] == "doppler"]
        self.assertEqual(sum(len(m["cols"]) for m in live), 20)
        lofar = self.sim.select("H-41")[0]
        self.assertEqual((lofar["type"], len(lofar["rows"][0])), ("lofar", signals.LOFAR_BINS))

    def test_doppler_line_at_radial_speed(self) -> None:
        # Найяскравіший рядок — корпус: він стоїть на радіальній швидкості цілі (± хитавиця).
        step = 2 * signals.DOPPLER_VMAX / (signals.DOPPLER_BINS - 1)
        for kind, v_r in (("cargo", 6.0), ("boat", 14.0), ("usv", -12.0), ("truck", 9.0)):
            for t in range(0, 300, 37):
                col = signals.doppler_column(kind, t, 3, v_r)
                peak = signals.DOPPLER_VMAX - step * col.index(max(col))
                self.assertLess(abs(peak - v_r), 3.0, (kind, t, peak))
        hist = self.sim.select("U-40")[0]
        self.assertEqual(hist["vmax_ms"], signals.DOPPLER_VMAX)
        self.assertEqual(self.sim.select("F-31")[0]["vmax_ms"], signals.doppler_span("fighter"))

    def test_boat_doppler_has_no_full_height_flashes(self) -> None:
        # Мотор катера працює рівно: жоден стовпчик не світиться на більшу частину висоти.
        for kind in ("boat", "usv", "patrol", "fishing", "cargo"):
            for t in range(1200):
                col = signals.doppler_column(kind, t, 9, 10.0)
                self.assertLess(sum(v > 0.3 for v in col) / len(col), 0.2, (kind, t))

    def test_signal_is_seamless(self) -> None:
        # Той самий відлік дає той самий стовпчик: спектрограма прокручується, а не перемальовується.
        self.assertEqual(signals.doppler_column("usv", 123, 5), signals.doppler_column("usv", 123, 5))

    def test_messages_are_json(self) -> None:
        msgs = [self.sim.hello(), self.sim.snapshot(), self.sim.btr_history(), *self.run_for(10)]
        for m in msgs:
            self.assertIn("t", m)
            json.dumps(m)


class LoadTest(unittest.TestCase):
    """Навантаження ?load=N: фонові цілі живі, у своєму середовищі й не змінюють основний сценарій."""

    def test_load_size_and_mix(self) -> None:
        sim = SeaSimulator(seed=7, speed=10, start=START, load=load.LOAD_MAX)
        bg = [tr for tr in sim.tracks.values() if tr.background]
        self.assertEqual(len(bg), load.LOAD_MAX)
        self.assertEqual(len({tr.id for tr in bg}), load.LOAD_MAX)
        self.assertEqual(sim.hello()["load"], load.LOAD_MAX)
        affs = Counter(tr.aff for tr in bg)
        self.assertEqual(set(affs), {"friend", "hostile", "neutral", "unknown"})
        self.assertEqual({tr.layer for tr in bg}, {"surface", "subsurface", "air", "ground"})
        self.assertEqual(sum(load.counts(1234).values()), 1234)
        # фонові цілі не «нові»: позначка «нова» лише для справжніх нових цілей сценарію
        self.assertTrue(all(tr.first_seen < -60 for tr in bg))

    def test_load_is_clamped(self) -> None:
        self.assertEqual(SeaSimulator(seed=1, load=-5).load, 0)
        self.assertEqual(SeaSimulator(seed=1, load=99999).load, load.LOAD_MAX)

    def test_load_stays_in_area_and_medium(self) -> None:
        sim = SeaSimulator(seed=3, speed=10, start=START, load=300)
        bg_ids = {tr.id for tr in sim.tracks.values() if tr.background}
        for _ in range(360):  # година даних
            delta = sim.step(1.0)[0]
            for tr in delta["upsert"]:
                if tr["id"] not in bg_ids:
                    continue
                p = geo.to_xy(tr["lat"], tr["lon"])
                if tr["layer"] in ("surface", "subsurface"):
                    self.assertFalse(geo.on_land(p), tr["id"])
                elif tr["layer"] == "ground":
                    self.assertFalse(geo.is_water(p), tr["id"])
        self.assertEqual(bg_ids, {tr.id for tr in sim.tracks.values() if tr.background})  # жодна не зникла

    def test_load_does_not_change_main_scenario(self) -> None:
        plain = SeaSimulator(seed=7, speed=10, start=START)
        loaded = SeaSimulator(seed=7, speed=10, start=START, load=400)
        bg = {tr.id for tr in loaded.tracks.values() if tr.background}
        for _ in range(60):
            a, b = plain.step(1.0), loaded.step(1.0)
            self.assertEqual([m["text"] for m in a if m["type"] == "event"],
                             [m["text"] for m in b if m["type"] == "event" and m["obj"] not in bg])
        for tid, tr in plain.tracks.items():
            self.assertEqual(plain.track_json(tr), loaded.track_json(loaded.tracks[tid]))

    def test_land_cache_is_exact(self) -> None:
        import math
        import random
        rng = random.Random(5)
        for _ in range(20000):
            p = (rng.uniform(-40, 40), rng.uniform(-40, 40))
            exact = geo._inside(p, geo._LAND)
            self.assertEqual(geo.on_land(p), exact, p)
            m = 0.6
            ring = any(geo._inside((p[0] + math.cos(k * math.pi / 4) * m, p[1] + math.sin(k * math.pi / 4) * m), geo._LAND) for k in range(8))
            self.assertEqual(geo.at_sea(p, m), not exact and not ring, p)


if __name__ == "__main__":
    unittest.main()
