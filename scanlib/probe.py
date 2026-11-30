"""Method 1 / verification: tune to individual channels and check for a real station.

Used for both listed stations (from the internet) and sweep candidates.
"""
from __future__ import annotations

import numpy as np

from . import dsp
from .bandplan import BandPlan
from .config import ScanConfig


def probe_fm(source, plan: BandPlan, freqs, cfg: ScanConfig, floor: float | None = None, log=print):
    fs = cfg.sample_rate
    source.configure(fs, plan.direct_sampling, cfg.gain_db)
    n = int(cfg.probe_fm_seconds * fs)
    out = {}
    for i, fc in enumerate(sorted(freqs)):
        log(f"  probe FM {fc / 1e6:.1f} MHz ({i + 1}/{len(freqs)})")
        centre = fc - cfg.fm_probe_offset_hz
        x = source.capture(centre, n)
        f, p = dsp.psd(x, fs, cfg.fm_nfft)
        f_abs = f + centre
        fl = floor
        if fl is None:
            usable = np.abs(f) < 0.8e6
            fl = float(np.percentile(p[usable], cfg.floor_percentile))
        m = dsp.fm_channel_metrics(f_abs, p, fc, plan.measure_bw_hz, fl)
        m["hd_radio"] = bool(dsp.fm_hd_sidebands(f_abs, p, fc, fl))
        m.update(dsp.fm_demod_metrics(x, fs, cfg.fm_probe_offset_hz))
        m["verified"], m["reason"] = verify_fm(m, cfg)
        out[float(fc)] = m
    return out


def verify_fm(m, cfg: ScanConfig):
    if m["cnr_db"] < cfg.detect_cnr_db:
        return False, "below_detection"
    if m["pilot_db"] >= cfg.fm_pilot_db:
        return True, "stereo_pilot"
    if m["rds_db"] >= cfg.fm_rds_db:
        return True, "rds"
    if m["audio_snr_db"] >= cfg.fm_audio_snr_db:
        return True, "mono_audio"
    return False, "no_programme_detected"


def probe_am(source, plan: BandPlan, freqs, cfg: ScanConfig, log=print):
    """One long capture covers the whole AM band, so every channel is probed at once."""
    from .sweep import hop_centres

    fs = cfg.sample_rate
    source.configure(fs, plan.direct_sampling, cfg.gain_db)
    centres = hop_centres(plan, cfg.am_hop_step_hz)
    n = int(cfg.probe_am_seconds * fs)
    out = {}
    for c in centres:
        todo = [fc for fc in freqs if abs(fc - c) <= cfg.am_hop_step_hz / 2]
        if not todo:
            continue
        log(f"  probe AM: {len(todo)} channels in one {cfg.probe_am_seconds:.0f} s capture @ {c / 1e3:.0f} kHz")
        x = source.capture(c, n)
        f, p = dsp.psd(x, fs, cfg.am_nfft)
        inband = (np.abs(f) <= cfg.am_hop_step_hz / 2) & (np.abs(f) > cfg.dc_guard_hz)
        floor = float(np.percentile(p[inband], cfg.floor_percentile))
        for fc in sorted(todo):
            m = dsp.am_carrier_metrics(f + c, p, fc, plan.measure_bw_hz, floor, cfg.am_freq_tol_hz)
            m["mod_index"] = dsp.am_mod_index(x, fs, fc - c)
            m["verified"], m["reason"] = verify_am(m, cfg)
            out[float(fc)] = m
    return out


def verify_am(m, cfg: ScanConfig):
    if not np.isfinite(m["cnr_db"]) or m["cnr_db"] < cfg.detect_cnr_db:
        return False, "below_detection"
    if abs(m["freq_err_hz"]) > cfg.am_freq_tol_hz * 0.9:
        return False, "off_frequency"
    if m["prominence_db"] < cfg.am_min_prominence_db:
        return False, "no_distinct_carrier"
    if m["mod_index"] < cfg.am_min_mod_index:
        return False, "unmodulated_carrier"
    return True, "carrier_with_audio"
