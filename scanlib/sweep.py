"""Method 2: sweep a whole band and measure every channel on the raster.

The sweep is fast and cheap. It produces *candidates*; the probe stage
confirms them.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import dsp
from .bandplan import BandPlan
from .config import ScanConfig


@dataclass
class Spectrum:
    band: str
    freq_hz: np.ndarray      # absolute frequency of each bin (sorted)
    density: np.ndarray      # linear PSD
    floor: float             # noise-floor density estimate
    bin_hz: float


def hop_centres(plan: BandPlan, step_hz: float) -> list[float]:
    """Evenly spaced tuning centres that cover the band, DC kept between channels."""
    lo = plan.first_hz - plan.spacing_hz
    hi = plan.last_hz + plan.spacing_hz
    n = int(np.ceil((hi - lo) / step_hz))
    start = (lo + hi) / 2 - (n - 1) * step_hz / 2
    return [plan.snap_between_channels(start + k * step_hz) for k in range(n)]


def sweep_band(source, plan: BandPlan, cfg: ScanConfig, log=print) -> Spectrum:
    fs = cfg.sample_rate
    if plan.band == "FM":
        nfft, n, step = cfg.fm_nfft, cfg.fm_hop_samples, cfg.fm_hop_step_hz
    else:
        nfft, n, step = cfg.am_nfft, cfg.am_sweep_samples, cfg.am_hop_step_hz
    source.configure(fs, plan.direct_sampling, cfg.gain_db)

    fs_all, ps_all = [], []
    centres = hop_centres(plan, step)
    for i, c in enumerate(centres):
        log(f"  {plan.band} hop {i + 1}/{len(centres)} @ {c / 1e6:.4f} MHz")
        x = source.capture(c, n)
        f, p = dsp.psd(x, fs, nfft)
        # keep the flat middle of the passband, drop the DC bins
        keep = (np.abs(f) <= step / 2 + 1) & (np.abs(f) > cfg.dc_guard_hz)
        fs_all.append(f[keep] + c)
        ps_all.append(p[keep])

    f = np.concatenate(fs_all)
    p = np.concatenate(ps_all)
    order = np.argsort(f)
    f, p = f[order], p[order]
    inband = (f >= plan.first_hz - plan.spacing_hz / 2) & (f <= plan.last_hz + plan.spacing_hz / 2)
    floor = float(np.percentile(p[inband], cfg.floor_percentile))
    return Spectrum(plan.band, f, p, floor, fs / nfft)


def measure_channels(spec: Spectrum, plan: BandPlan, cfg: ScanConfig) -> list[dict]:
    """One row per channel on the raster, with a `candidate` verdict."""
    rows = []
    for fc in plan.channels():
        if plan.band == "FM":
            m = dsp.fm_channel_metrics(spec.freq_hz, spec.density, fc, plan.measure_bw_hz, spec.floor)
        else:
            m = dsp.am_carrier_metrics(spec.freq_hz, spec.density, fc, plan.measure_bw_hz,
                                       spec.floor, cfg.am_freq_tol_hz)
        rows.append({"band": plan.band, "freq_hz": float(fc), **m, "flags": []})

    cnr = np.array([r["cnr_db"] for r in rows])
    for i, r in enumerate(rows):
        r["candidate"] = bool(np.isfinite(r["cnr_db"]) and r["cnr_db"] >= cfg.detect_cnr_db)
        if not r["candidate"]:
            continue
        if plan.band == "FM":
            if abs(r["asym_db"]) > cfg.fm_max_asym_db:
                r["flags"].append("one_sided_energy")      # likely neighbour/HD leakage
            if plan.spacing_hz < 150e3:
                # 100 kHz rasters: one station lights up 2-3 channels; keep the peak.
                nb = [cnr[j] for j in (i - 1, i + 1) if 0 <= j < len(rows)]
                if nb and r["cnr_db"] < max(nb):
                    r["candidate"] = False
                    r["flags"].append("not_local_max")
        else:
            if abs(r["freq_err_hz"]) > cfg.am_freq_tol_hz * 0.9:
                r["flags"].append("off_frequency")
            if r["prominence_db"] < cfg.am_min_prominence_db:
                r["flags"].append("no_distinct_carrier")
    return rows
