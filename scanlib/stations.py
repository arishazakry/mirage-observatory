"""Reference station lists (method 1 input).

Two sources:
  * FCC AM/FM Query (US): stations licensed within a radius of a lat/lon.
  * Any CSV with the columns in FIELDS, for other countries or hand-made lists
    (e.g. exported from FMLIST / FMSCAN or a national regulator).
"""
from __future__ import annotations

import csv
import re
import urllib.parse
import urllib.request

FIELDS = ["band", "freq_hz", "callsign", "service", "status", "distance_km", "source"]

FCC_BASE = "https://transition.fcc.gov/fcc-bin/"
FCC_FM_SERVICES = {"FM", "FL", "FX", "FB"}   # full power, LPFM, translator, booster
FCC_AM_SERVICES = {"AM"}


def _dms(value: float):
    v = abs(value)
    d = int(v)
    m = int((v - d) * 60)
    s = round(((v - d) * 60 - m) * 60, 1)
    return d, m, s


def fcc_url(band: str, lat: float, lon: float, radius_km: float) -> str:
    dlat, mlat, slat = _dms(lat)
    dlon, mlon, slon = _dms(lon)
    if band == "FM":
        script, lo, hi = "fmq", "87.9", "107.9"
    else:
        script, lo, hi = "amq", "530", "1700"
    params = {
        "call": "", "arn": "", "state": "", "city": "", "freq": lo, "fre2": hi,
        "serv": "", "vac": "", "facid": "", "asrn": "", "dkt": "",
        "list": "4",                       # pipe-delimited text output
        "dist": f"{radius_km:g}", "dlat2": dlat, "mlat2": mlat, "slat2": slat,
        "NS": "N" if lat >= 0 else "S", "dlon2": dlon, "mlon2": mlon, "slon2": slon,
        "EW": "W" if lon < 0 else "E", "size": "9",
    }
    return FCC_BASE + script + "?" + urllib.parse.urlencode(params)


_FREQ = re.compile(r"^(\d+(?:\.\d+)?)\s*(MHz|kHz)$", re.I)
_KM = re.compile(r"^(\d+(?:\.\d+)?)\s*km$", re.I)
_STATUS = {"LIC", "CP", "APP", "STA", "LIC/STA"}


def parse_fcc_text(text: str, band: str, licensed_only: bool = True) -> list[dict]:
    """Parse FCC pipe-delimited output.

    Fields are located by pattern rather than by column number so small
    layout changes on the FCC side do not silently shift values.
    """
    rows = {}
    services = FCC_FM_SERVICES if band == "FM" else FCC_AM_SERVICES
    for line in text.splitlines():
        if line.count("|") < 5:
            continue
        cells = [c.strip() for c in line.split("|")]
        nonempty = [c for c in cells if c]
        if not nonempty:
            continue
        callsign = nonempty[0]
        freq_i = next((i for i, c in enumerate(cells) if _FREQ.match(c)), None)
        if freq_i is None:
            continue
        val, unit = _FREQ.match(cells[freq_i]).groups()
        freq_hz = float(val) * (1e6 if unit.lower() == "mhz" else 1e3)
        service = cells[freq_i + 1] if freq_i + 1 < len(cells) else ""
        status = next((c for c in cells if c in _STATUS), "")
        km = next((float(_KM.match(c).group(1)) for c in cells if _KM.match(c)), None)
        if services and service and service not in services:
            continue
        if licensed_only and "LIC" not in status:
            continue
        key = (callsign, round(freq_hz))
        row = {"band": band, "freq_hz": freq_hz, "callsign": callsign, "service": service,
               "status": status, "distance_km": km, "source": "FCC"}
        if key not in rows or (km is not None and (rows[key]["distance_km"] or 1e9) > km):
            rows[key] = row
    return sorted(rows.values(), key=lambda r: r["freq_hz"])


def fetch_fcc(band: str, lat: float, lon: float, radius_km: float, timeout=60) -> list[dict]:
    url = fcc_url(band, lat, lon, radius_km)
    req = urllib.request.Request(url, headers={"User-Agent": "mirage-scan/0.1 (research)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        text = resp.read().decode("latin-1")
    rows = parse_fcc_text(text, band)
    if not rows:
        raise RuntimeError(
            f"FCC returned no parsable {band} records. The query format may have changed; "
            f"open this URL in a browser to check:\n{url}")
    return rows


def save_csv(rows: list[dict], path: str):
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def load_csv(path: str) -> list[dict]:
    with open(path, newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r["freq_hz"] = float(r["freq_hz"])
        r["band"] = r["band"].upper()
        r["distance_km"] = float(r["distance_km"]) if r.get("distance_km") not in (None, "") else None
    return rows
