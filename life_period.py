"""The life period a person is in now, for the result page of the site (Vimshottari, from the natal Moon).

The main period (mahadasha) and its sub-period (antardasha, bhukti) at the present moment, the next
sub-period when the current one ends within three months, and the signs of the natal chart the note
about them is written from. The same positions as engine.ChartData (sidereal Lahiri, true node) and
years of 365.25 days, as in the mobile app. Needs an exact birth time: a time of day known only to a
few hours moves the dates by years. Birth data is never logged or stored.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytz
import swisseph as swe

SIGNS = ("Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius",
         "Capricorn", "Aquarius", "Pisces")
NAMES = {"SU": "Sun", "MO": "Moon", "MA": "Mars", "ME": "Mercury", "JU": "Jupiter", "VE": "Venus",
         "SA": "Saturn", "RA": "Rahu", "KE": "Ketu"}
_BODIES = {"SU": swe.SUN, "MO": swe.MOON, "MA": swe.MARS, "ME": swe.MERCURY, "JU": swe.JUPITER,
           "VE": swe.VENUS, "SA": swe.SATURN}
# The order and the years of the main periods; together 120 years.
ORDER = ("KE", "VE", "SU", "MO", "MA", "RA", "JU", "SA", "ME")
YEARS = {"KE": 7, "VE": 20, "SU": 6, "MO": 10, "MA": 7, "RA": 18, "JU": 16, "SA": 19, "ME": 17}
YEAR_DAYS = 365.25
MANSION = 360 / 27
# The current sub-period is "ending" when this much of it or less is left.
ENDING_DAYS = 3 * YEAR_DAYS / 12
# Closer to the Sun than this a planet is combust (degrees); the second value when it is retrograde.
COMBUST = {"MO": (12, 12), "MA": (17, 17), "ME": (14, 12), "JU": (11, 11), "VE": (10, 8), "SA": (15, 15)}


def _periods(moon: float, birth: datetime):
    """(main lord, sub-period lord, start, end) of every sub-period from birth on, without end."""
    main = int(moon // MANSION) % 9
    start = birth - timedelta(days=(moon % MANSION) / MANSION * YEARS[ORDER[main]] * YEAR_DAYS)
    while True:
        lord = ORDER[main]
        for step in range(9):
            sub = ORDER[(main + step) % 9]
            end = start + timedelta(days=YEARS[lord] * YEARS[sub] / 120 * YEAR_DAYS)
            yield lord, sub, start, end
            start = end
        main = (main + 1) % 9


def _period(row) -> dict:
    main, sub, start, end = row
    return {"main": main, "sub": sub, "from": start.strftime("%Y-%m"), "to": end.strftime("%Y-%m")}


def find(date: str, time: str, tz_name: str, lat: float, lng: float, now: datetime | None = None) -> dict:
    """{"current", "next" (or None), "chart"} for a birth at this local time ("HH:MM:SS")."""
    now = now or datetime.now(timezone.utc)
    local = datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M:%S")
    birth = pytz.timezone(tz_name).localize(local).astimezone(timezone.utc)
    if birth > now:
        raise ValueError("birth in the future")
    jd = swe.julday(birth.year, birth.month, birth.day, birth.hour + birth.minute / 60 + birth.second / 3600)
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    ayanamsa = swe.get_ayanamsa_ut(jd)

    def at(body: int) -> tuple[float, bool]:
        position = swe.calc_ut(jd, body, swe.FLG_SWIEPH | swe.FLG_SPEED)[0]
        return (position[0] - ayanamsa) % 360, position[3] < 0

    rising = (swe.houses(jd, lat, lng, b"W")[1][0] - ayanamsa) % 360
    places = {code: at(body) for code, body in _BODIES.items()}
    node = at(swe.TRUE_NODE)[0]
    longitudes = {"AS": rising, **{code: place[0] for code, place in places.items()},
                  "RA": node, "KE": (node + 180) % 360}
    retrograde = [code for code, place in places.items() if place[1]]
    combust = [code for code, limits in COMBUST.items()
               if abs((places[code][0] - places["SU"][0] + 180) % 360 - 180) <= limits[code in retrograde]]

    periods = _periods(places["MO"][0], birth)
    current = next(row for row in periods if row[3] > now)
    following = next(periods)
    ending = current[3] - now <= timedelta(days=ENDING_DAYS)
    return {
        "current": _period(current),
        "next": _period(following) if ending else None,
        "chart": {"signs": {code: SIGNS[int(longitude // 30)] for code, longitude in longitudes.items()},
                  "combust": combust, "retrograde": retrograde},
    }
