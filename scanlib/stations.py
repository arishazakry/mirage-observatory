"""Reference station list (method 1 input), supplied by the user as a CSV.

Required columns:  band, freq_hz
Optional columns:  callsign, service, status, distance_km, source  (any others are kept)

    band,freq_hz,callsign,service,status,distance_km,source
    FM,91700000,WUOM,FM,LIC,3.2,manual
    AM,760000,WJR,AM,LIC,60,manual

Frequencies are in Hz (91.7 MHz -> 91700000, 760 kHz -> 760000).
"""
from __future__ import annotations

import csv

REQUIRED = ["band", "freq_hz"]
OPTIONAL = ["callsign", "service", "status", "distance_km", "source"]

# Generous limits that cover every region preset (incl. Japan's 76-95 MHz FM).
_LIMITS = {"FM": (64e6, 108.1e6), "AM": (520e3, 1710e3)}


class StationListError(ValueError):
    """The station CSV is missing a column or has a value that can't be used."""


def load_csv(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        cols = [c.strip().lower() for c in (reader.fieldnames or [])]
        missing = [c for c in REQUIRED if c not in cols]
        if missing:
            raise StationListError(
                f"{path}: missing column(s) {missing}; found {cols}. Required: {REQUIRED}")
        rows = []
        for line, raw in enumerate(reader, start=2):
            r = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
            if not any(r.values()):
                continue                                  # blank line
            rows.append(_clean(r, path, line))
    return rows


def _clean(r: dict, path: str, line: int) -> dict:
    where = f"{path} line {line}"
    band = r["band"].upper()
    if band not in _LIMITS:
        raise StationListError(f"{where}: band must be FM or AM, got {r['band']!r}")
    try:
        f = float(r["freq_hz"])
    except ValueError:
        raise StationListError(f"{where}: freq_hz must be a number, got {r['freq_hz']!r}") from None
    lo, hi = _LIMITS[band]
    if not lo <= f <= hi:
        hint = ""
        if band == "FM" and 64 <= f <= 108.1:
            hint = f" (looks like MHz; use {f * 1e6:.0f})"
        elif band == "AM" and 520 <= f <= 1710:
            hint = f" (looks like kHz; use {f * 1e3:.0f})"
        raise StationListError(f"{where}: {band} freq_hz {r['freq_hz']} is out of range{hint}")
    dist = r.get("distance_km", "")
    try:
        dist = float(dist) if dist else None
    except ValueError:
        raise StationListError(f"{where}: distance_km must be a number or empty, got {dist!r}") from None
    out = dict(r)
    out.update({"band": band, "freq_hz": f, "distance_km": dist})
    for k in OPTIONAL:
        out.setdefault(k, "")
    if out["distance_km"] == "":
        out["distance_km"] = None
    return out
