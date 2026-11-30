"""Sample source for the RTL-SDR Blog V3 (via pyrtlsdr).

Any object with these methods can be passed to run_scan(source=...):
    configure(sample_rate, direct_sampling, gain_db)
    capture(center_hz, n_samples) -> complex64 ndarray
"""
from __future__ import annotations

import numpy as np

READ_CHUNK = 256 * 1024          # samples per USB read (must be a multiple of 256)
SETTLE_SAMPLES = 64 * 1024       # discarded after each retune (PLL + AGC settling)


class RtlSdrSource:
    """Thin wrapper around pyrtlsdr for an RTL-SDR Blog V3."""

    def __init__(self, device_index: int = 0, ppm: int = 0):
        from rtlsdr import RtlSdr

        self.sdr = RtlSdr(device_index)
        if ppm:  # setting 0 when it is already 0 raises an error in librtlsdr
            self.sdr.freq_correction = ppm
        self._mode = None

    def configure(self, sample_rate: float, direct_sampling: int, gain_db: float | str):
        # Direct sampling must be chosen before tuning, otherwise the first
        # retune below 24 MHz goes through the R820T tuner and returns noise.
        self.sdr.set_direct_sampling(direct_sampling)
        self.sdr.sample_rate = sample_rate
        if direct_sampling:
            # The tuner (and its RF gain) is bypassed; the RTL2832's own AGC
            # is the only gain control left.
            self.sdr.set_agc_mode(True)
        else:
            self.sdr.set_agc_mode(False)
            # A fixed gain keeps every hop of a sweep on the same scale.
            self.sdr.gain = gain_db
        self._mode = (sample_rate, direct_sampling, gain_db)

    def capture(self, center_hz: float, n_samples: int) -> np.ndarray:
        self.sdr.center_freq = center_hz
        self.sdr.read_samples(SETTLE_SAMPLES)
        n = int(np.ceil(n_samples / 256) * 256)
        out = np.empty(n, dtype=np.complex64)
        pos = 0
        while pos < n:
            k = min(READ_CHUNK, n - pos)
            out[pos:pos + k] = self.sdr.read_samples(k)
            pos += k
        return out[:n_samples]

    def close(self):
        self.sdr.close()
