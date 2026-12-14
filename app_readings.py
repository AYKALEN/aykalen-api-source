"""Personal written readings for the mobile app (D.38): lookup by chart configuration.

The app sends only calculated facts (sign and house of each body in the birth and annual charts,
and the order of chapter and subchapter lords), never birth date, time, place or degrees. The
facts are reduced to a key (SHA-256 of their canonical JSON); prepared readings are stored as
``<key>.json`` in READINGS_DIR, a host directory mounted read-only into the container and kept
out of the image and the public source mirror. Nothing here logs or stores the request.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

KEY_VERSION = "readings-key-1"
READINGS_DIR = Path(os.getenv("APP_READINGS_DIR", "/data/readings"))
MAX_FILE_BYTES = 512 * 1024

BODIES = ("AS", "SU", "MO", "MA", "ME", "JU", "VE", "SA", "RA", "KE")
Lord = Literal["SU", "MO", "MA", "ME", "JU", "VE", "SA", "RA"]
Body = Literal["AS", "SU", "MO", "MA", "ME", "JU", "VE", "SA", "RA", "KE"]
Sign = Literal["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
               "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"]
House = Annotated[StrictInt, Field(ge=1, le=12)]
Placement = tuple[Body, Sign, House]


class ReadingsFacts(BaseModel):
    # JSON arrays arrive as lists, so tuples are not strict; houses are StrictInt.
    model_config = ConfigDict(extra="forbid")

    key_version: Literal["readings-key-1"]
    natal: Annotated[list[Placement], Field(min_length=10, max_length=10)]
    annual: Annotated[list[Placement], Field(min_length=10, max_length=10)]
    periods: Annotated[list[tuple[Lord, Annotated[list[Lord], Field(min_length=1, max_length=9)]]],
                       Field(min_length=1, max_length=12)]

    @model_validator(mode="after")
    def _body_order(self):
        for chart in (self.natal, self.annual):
            if tuple(p[0] for p in chart) != BODIES:
                raise ValueError("bodies must be listed once, in the fixed order")
        return self


def readings_key(facts: ReadingsFacts) -> str:
    """Stable key for one configuration (the same in tools that prepare readings)."""
    canonical = json.dumps(facts.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def facts_from_calculation(calculation: dict) -> ReadingsFacts:
    """The facts the app derives from its calculation (aykalen-calculation-1)."""
    def chart(positions: dict) -> list:
        return [[body, positions[body]["sign"], positions[body]["house"]] for body in BODIES]
    annual = calculation["annual"]
    return ReadingsFacts.model_validate({
        "key_version": KEY_VERSION,
        "natal": chart(calculation["natal"]["positions"]),
        "annual": chart(annual["chart"]["positions"]),
        "periods": [[p["lord"], [s["lord"] for s in p["antardashas"]]] for p in annual["tithi_ashtottari"]["periods"]],
    })


def lookup(key: str, directory: Path | None = None) -> dict | None:
    """Prepared readings for this key, or None. Only ``<64 hex>.json`` directly in the directory."""
    if not re.fullmatch(r"[0-9a-f]{64}", key):
        return None
    path = (directory or READINGS_DIR) / f"{key}.json"
    try:
        if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) and isinstance(value.get("edition"), str) else None
