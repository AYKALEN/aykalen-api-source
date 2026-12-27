"""Divisional charts D1-D60 for the mobile app, with how long each rising sign holds.

Signs only: the app already has the exact D1 positions, and houses follow from the rising sign
(whole signs). Runs in the same worker process as app_calculation. Birth data is never logged or
stored; exceptions carry no input values.
"""
from __future__ import annotations

from pathlib import Path

import swisseph as swe

import app_calculation
from app_calculation import MAX_ABS_LATITUDE, SIGNS, CalculationUnavailable, engine_calculate, engine_local_time
from astro_engine.api import _LOCK  # app_calculation put vendor/ on the path
from astro_engine.core import ChartData

CONTRACT = "aykalen-vargas-1"
BODIES = ("AS", "SU", "MO", "MA", "ME", "JU", "VE", "SA", "RA", "KE")
# Public name -> the engine's calculation. D2 is the Parashara hora.
CHARTS = {f"D{n}": f"D{n}" for n in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 16, 20, 24, 27, 30, 40, 45, 60)}
CHARTS["D2"] = "D2_parashara"

# The rising sign is followed this far from the birth time. In one step it crosses at most a few D60 parts,
# even near 66 degrees of latitude: never the twelve after which the same sign would return unnoticed.
LIMIT_MINUTES = 120
STEP_SECONDS = 10


def _rising_signs(chart: ChartData, jd: float, lat: float, lng: float) -> dict:
    """The rising sign of every chart at one instant, by the engine's own formula and tables."""
    longitude = (swe.houses(jd, lat, lng, b"P")[0][0] - swe.get_ayanamsa_ut(jd)) % 360
    charts = chart.calculate_all_divisionals_from_detailed({"AS": {"position_degrees_exact": longitude}})
    return {name: chart.ZODIAC_SIGNS[int(longitude // 30)] if name == "D1" else charts[source]["AS"]["zodiac_sign"]
            for name, source in CHARTS.items()}


def _held_minutes(chart: ChartData, jd: float, lat: float, lng: float, direction: int) -> dict:
    """Whole minutes each rising sign holds before (-1) or after (+1) the birth time; None beyond the limit."""
    start = _rising_signs(chart, jd, lat, lng)
    held, open_charts = {}, set(CHARTS)
    for step in range(1, LIMIT_MINUTES * 60 // STEP_SECONDS + 1):
        now = _rising_signs(chart, jd + direction * step * STEP_SECONDS / 86400, lat, lng)
        for name in [n for n in open_charts if now[n] != start[n]]:
            held[name] = (step - 1) * STEP_SECONDS // 60
            open_charts.discard(name)
        if not open_charts:
            break
    return {name: held.get(name) for name in CHARTS}


def compute(date: str, time: str, tz_name: str, lat: float, lng: float) -> dict:
    if abs(lat) > MAX_ABS_LATITUDE:
        raise CalculationUnavailable("latitude outside the supported range")
    date, time, tz_name = engine_local_time(date, time, tz_name)
    request = app_calculation._engine_request(date, time, tz_name, lat, lng, None)
    request["allowed_vargas"] = list(CHARTS.values())
    try:
        raw = engine_calculate(request)
    except (ValueError, KeyError) as exc:
        raise CalculationUnavailable(type(exc).__name__) from None
    if raw["schema_version"] != "astro-data-1" or raw["engine_version"] != "0.5.2":
        raise ValueError("Unreviewed engine version")
    natal = raw["natal"]
    with _LOCK:
        swe.set_ephe_path(str(Path(app_calculation._VENDOR) / "astro_engine" / "ephemeris"))
        swe.set_sid_mode(swe.SIDM_LAHIRI)
        chart = ChartData(full_name="", date=date, real_time=time, latitude=lat, longitude=lng, timezone=tz_name)
        earlier = _held_minutes(chart, natal["jd_ut"], lat, lng, -1)
        later = _held_minutes(chart, natal["jd_ut"], lat, lng, 1)
    return {
        "schema_version": CONTRACT, "engine_version": raw["engine_version"], "limit_minutes": LIMIT_MINUTES,
        "charts": {name: {
            "signs": {code: SIGNS[natal["charts"][source]["positions"][code]["zodiac_sign"]] for code in BODIES},
            "rising_holds": {"earlier_minutes": earlier[name], "later_minutes": later[name]},
        } for name, source in CHARTS.items()},
    }
