"""Synthetic environmental series for the coursework dashboard."""

from math import cos, pi, sin


def demo_environment() -> dict:
    coastal_profile = [
        [round(i * 0.25, 2), round(2.1 + i * 0.64 + 0.65 * sin(i * 0.43), 2)]
        for i in range(33)
    ]
    channel_section = [
        [offset, round(5.2 + 5.9 * (1 - min(1, abs(offset) / 300)) ** 0.7, 2)]
        for offset in range(-500, 501, 25)
    ]
    conditions = []
    for hour in range(25):
        level = 0.21 * sin(2 * pi * hour / 12.4) + 0.06 * cos(hour / 4)
        wind = 5.8 + 2.4 * sin(hour / 4.1) + 0.8 * cos(hour * 0.9)
        waves = 0.62 + 0.22 * sin((hour - 2) / 4.1)
        conditions.append([hour, round(level, 2), round(wind, 2), round(waves, 2)])
    return {
        "synthetic": True,
        "coastal_profile": coastal_profile,
        "channel_section": channel_section,
        "conditions": conditions,
    }
