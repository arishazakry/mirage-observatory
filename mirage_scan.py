"""MIRAGE scanning stage: driver for the scanlib library.

Import this from the main pipeline:

    import mirage_scan

    stations = mirage_scan.fetch_station_list(42.2808, -83.7430, radius_km=120,
                                              save_to="stations.csv")
    result = mirage_scan.run_scan(stations=stations, location="Ann Arbor lab window",
                                  antenna="V3 dipole")
    for ch in result.recording_list:
        record(ch["freq_hz"], ch["band"])      # your recording stage

Everything is a plain function call; nothing here parses command-line arguments.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import logging
import os
import platform
import sys
from dataclasses import dataclass, field

import numpy as np

from scanlib import catalog, probe, stations as stationlib, sweep
from scanlib.bandplan import get_plan
from scanlib.config import ScanConfig
from scanlib.sweep import Spectrum

__all__ = ["ScanConfig", "ScanResult", "fetch_station_list", "load_station_list",
           "open_sdr", "run_scan"]

logger = logging.getLogger("mirage_scan")


@dataclass
class ScanResult:
    """Everything one scan produced. `recording_list` is the hand-off to recording."""
    started: str
    recording_list: list[dict]            # channels to record (verified and strong enough)
    catalog: list[dict]                   # every listed/detected channel with measurements
    sweep_rows: dict[str, list[dict]]     # per band: every channel on the raster
    spectra: dict[str, Spectrum]          # per band: stitched sweep spectrum
    summary: dict[str, dict]              # per band: counts by status
    config: ScanConfig
    run_dir: str | None = None            # folder with CSVs/JSON if save=True
    meta: dict = field(default_factory=dict)

    def channels(self, band: str | None = None, status: str | None = None) -> list[dict]:
        """Filter the catalogue, e.g. result.channels("FM", "unlisted_signal")."""
        return [r for r in self.catalog
                if (band is None or r["band"] == band) and (status is None or r["status"] == status)]


# --------------------------------------------------------------------------- station lists

def fetch_station_list(lat: float, lon: float, radius_km: float = 120,
                       bands=("FM", "AM"), save_to: str | None = None) -> list[dict]:
    """Licensed US stations within `radius_km` of a point, from the FCC (needs internet)."""
    rows = []
    for band in bands:
        got = stationlib.fetch_fcc(band.upper(), lat, lon, radius_km)
        logger.info("FCC: %d licensed %s stations within %g km", len(got), band, radius_km)
        rows += got
    if save_to:
        stationlib.save_csv(rows, save_to)
    return rows


def load_station_list(path: str) -> list[dict]:
    """Load a station CSV (from fetch_station_list(save_to=...) or hand-made)."""
    return stationlib.load_csv(path)


# --------------------------------------------------------------------------- hardware

def open_sdr(device_index: int = 0, ppm: int = 0):
    """Open the RTL-SDR.

    Open it yourself and pass it to run_scan(source=...) if the recording stage
    will reuse the same dongle; run_scan then leaves it open.
    """
    from scanlib.sdr import RtlSdrSource
    return RtlSdrSource(device_index, ppm)


# --------------------------------------------------------------------------- the scan

def run_scan(stations: list[dict] | str | None = None,
             bands=("FM", "AM"),
             method: str = "both",
             config: ScanConfig | None = None,
             source=None,
             device_index: int = 0,
             ppm: int = 0,
             save: bool = True,
             out_dir: str = "runs",
             location: str = "",
             antenna: str = "",
             fast: bool = False) -> ScanResult:
    """Find stations worth recording.

    stations  list of station dicts, a CSV path, or None (sweep only)
    method    "list"  - probe only listed stations (method 1)
              "sweep" - sweep the band and probe what is found (method 2)
              "both"  - union of the two (default)
    config    ScanConfig with thresholds/gain/region; defaults if None
    source    an already-open SDR from open_sdr(); left open afterwards.
              If None, one is opened and closed here.
    save      write catalog.csv, recording_list.csv, sweep CSVs, spectra and
              run.json into out_dir/<timestamp>/
    fast      shorter captures, for quick tests
    """
    cfg = config or ScanConfig()
    if fast:
        cfg.fm_hop_samples, cfg.am_sweep_samples = 2 ** 18, 2 ** 20
        cfg.probe_fm_seconds, cfg.probe_am_seconds = 0.3, 1.0
    if method not in ("list", "sweep", "both"):
        raise ValueError("method must be 'list', 'sweep' or 'both'")
    bands = [b.upper() for b in bands]

    if isinstance(stations, str):
        listed_all = stationlib.load_csv(stations)
    else:
        listed_all = list(stations or [])
    if method in ("list", "both") and not listed_all:
        logger.warning("No station list given; running sweep only.")
        method = "sweep"

    own_source = source is None
    src = open_sdr(device_index, ppm) if own_source else source
    log = logger.info
    started = dt.datetime.now().strftime("%Y%m%d_%H%M%S")

    all_rows, sweep_out, spectra, summary = [], {}, {}, {}
    try:
        for band in bands:
            plan = get_plan(cfg.region, band)
            listed = [s for s in listed_all if s["band"] == band]
            log("=== %s (%s) ===", band, cfg.region)
            sweep_rows, floor, targets = None, None, set()

            if method in ("sweep", "both"):
                spec = sweep.sweep_band(src, plan, cfg, log=log)
                spectra[band], floor = spec, spec.floor
                sweep_rows = sweep.measure_channels(spec, plan, cfg)
                sweep_out[band] = sweep_rows
                cands = {r["freq_hz"] for r in sweep_rows if r["candidate"]}
                log("%s sweep: %d candidate channels", band, len(cands))
                targets |= cands

            if method in ("list", "both"):
                lst = {catalog.snap(s["freq_hz"], plan) for s in listed} - {None}
                log("%s list: %d listed channels", band, len(lst))
                targets |= lst

            if band == "FM":
                pr = probe.probe_fm(src, plan, targets, cfg, floor=floor, log=log)
            else:
                pr = probe.probe_am(src, plan, targets, cfg, log=log)

            rows = catalog.build(plan, cfg, listed, sweep_rows, pr)
            all_rows += rows
            counts = {}
            for r in rows:
                counts[r["status"]] = counts.get(r["status"], 0) + 1
            counts["record"] = sum(r["record"] for r in rows)
            summary[band] = counts
            log("%s result: %s", band, counts)
    finally:
        if own_source:
            src.close()

    rec = catalog.recording_list(all_rows, cfg)
    meta = {
        "started": started, "method": method, "bands": bands,
        "location": location, "antenna": antenna,
        "station_list": stations if isinstance(stations, str) else f"{len(listed_all)} stations in memory",
        "config": cfg.to_dict(), "summary": summary,
        "host": platform.node(), "python": sys.version.split()[0],
    }
    result = ScanResult(started, rec, all_rows, sweep_out, spectra, summary, cfg, meta=meta)
    if save:
        result.run_dir = _save(result, out_dir)
        log("%d channels on the recording list -> %s", len(rec), result.run_dir)
    return result


# --------------------------------------------------------------------------- output

def _write_rows(rows, path):
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items()})


def _save(result: ScanResult, out_dir: str) -> str:
    run_dir = os.path.join(out_dir, result.started)
    os.makedirs(run_dir, exist_ok=True)
    for band, spec in result.spectra.items():
        np.savez_compressed(os.path.join(run_dir, f"spectrum_{band}.npz"),
                            freq_hz=spec.freq_hz, density=spec.density, floor=spec.floor)
    for band, rows in result.sweep_rows.items():
        _write_rows([{**r, "flags": ";".join(r["flags"])} for r in rows],
                    os.path.join(run_dir, f"sweep_{band}.csv"))
    _write_rows(result.catalog, os.path.join(run_dir, "catalog.csv"))
    _write_rows(result.recording_list, os.path.join(run_dir, "recording_list.csv"))
    with open(os.path.join(run_dir, "run.json"), "w") as fh:
        json.dump(result.meta, fh, indent=2)
    return run_dir

