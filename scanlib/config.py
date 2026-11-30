"""All tunable numbers in one place. Every run writes these to run.json."""
from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass
class ScanConfig:
    region: str = "americas"
    sample_rate: float = 2.4e6
    gain_db: float = 29.7            # fixed tuner gain for FM (lower it if you see overload)
    dc_guard_hz: float = 3e3
    floor_percentile: float = 10.0   # noise floor = this percentile of in-band bins

    # FM sweep
    fm_hop_step_hz: float = 1.6e6    # use the flat middle 1.6 MHz of each 2.4 MHz capture
    fm_nfft: int = 4096              # ~586 Hz bins
    fm_hop_samples: int = 2 ** 20    # ~0.44 s per hop, 256 averages
    fm_max_asym_db: float = 6.0

    # AM sweep (one capture covers the whole band in direct sampling)
    am_hop_step_hz: float = 1.6e6
    am_nfft: int = 2 ** 16           # ~37 Hz bins, resolves carriers
    am_sweep_samples: int = 2 ** 22  # ~1.75 s
    am_freq_tol_hz: float = 40.0
    am_min_prominence_db: float = 10.0

    # Detection and verification thresholds
    detect_cnr_db: float = 6.0       # sweep: anything above this gets probed
    fm_pilot_db: float = 10.0
    fm_rds_db: float = 3.0
    fm_audio_snr_db: float = 15.0
    am_min_mod_index: float = 0.05

    # Recording list
    record_min_cnr_fm_db: float = 20.0
    record_min_cnr_am_db: float = 20.0

    # Probe
    probe_fm_seconds: float = 1.0
    probe_am_seconds: float = 3.0
    fm_probe_offset_hz: float = 300e3   # tune off the station so DC stays clear of it

    def to_dict(self):
        return asdict(self)
