"""Signal measurements shared by the sweep and the probe."""
from __future__ import annotations

import numpy as np
from scipy.signal import resample_poly


def psd(x: np.ndarray, fs: float, nfft: int) -> tuple[np.ndarray, np.ndarray]:
    """Averaged Hann-windowed periodogram (power spectral density, linear units/Hz).

    Returns (freq offsets from centre in Hz, density), fft-shifted.
    """
    x = x - np.mean(x)                      # removes most of the dongle's DC offset
    nseg = len(x) // nfft
    if nseg < 1:
        raise ValueError("capture shorter than one FFT")
    w = np.hanning(nfft).astype(np.float32)
    segs = x[: nseg * nfft].reshape(nseg, nfft) * w
    spec = np.fft.fftshift(np.fft.fft(segs, axis=1), axes=1)
    dens = (np.abs(spec) ** 2).mean(axis=0) / (fs * np.sum(w ** 2))
    f = np.fft.fftshift(np.fft.fftfreq(nfft, 1 / fs))
    return f, dens


def db(x):
    return 10 * np.log10(np.maximum(x, 1e-30))


def window_mean(f, p, lo, hi):
    i0, i1 = np.searchsorted(f, [lo, hi])
    return float(np.mean(p[i0:i1])) if i1 > i0 else np.nan


# --------------------------------------------------------------------------- FM

def fm_channel_metrics(f, p, fc, measure_bw, floor):
    """Carrier-to-noise ratio and spectral symmetry of one FM channel.

    cnr_db   mean density in the core window over the noise-floor density.
    asym_db  lower half vs upper half of the core. A real FM station is close to
             symmetric; energy leaking from a neighbour (e.g. HD Radio sidebands
             at 129-198 kHz) fills only one side.
    """
    half = measure_bw / 2
    core = window_mean(f, p, fc - half, fc + half)
    lo = window_mean(f, p, fc - half, fc)
    hi = window_mean(f, p, fc, fc + half)
    return {"cnr_db": db(core / floor), "asym_db": db(lo / hi)}


def fm_hd_sidebands(f, p, fc, floor):
    """True if both IBOC (HD Radio) sideband regions are lit and bounded at ~198 kHz."""
    sides = []
    for s in (-1, 1):
        lo, hi = sorted((fc + s * 135e3, fc + s * 190e3))
        level = window_mean(f, p, lo, hi)
        blo, bhi = sorted((fc + s * 205e3, fc + s * 225e3))
        beyond = window_mean(f, p, blo, bhi)
        sides.append(db(level / floor) >= 6 and db(level / beyond) >= 3)
    return all(sides)


def fm_demod_metrics(x, fs, f_offset):
    """Demodulate one FM station and measure what is inside its multiplex.

    x         complex capture at `fs`
    f_offset  station frequency minus capture centre (Hz)

    pilot_db      19 kHz stereo pilot over the 16-22 kHz guard band
    rds_db        57 kHz RDS band over a nearby empty band
    audio_snr_db  0.2-15 kHz programme audio over the guard band (a quieting proxy;
                  reads low during silence)
    """
    n = np.arange(len(x))
    bb = x * np.exp(-2j * np.pi * f_offset * n / fs).astype(np.complex64)
    dec = int(round(fs / 300e3))
    bb = resample_poly(bb, 1, dec)
    fs2 = fs / dec
    mpx = np.angle(bb[1:] * np.conj(bb[:-1]))
    f2, p2 = psd(mpx.astype(np.float32), fs2, 8192)
    pos = f2 >= 0
    f2, p2 = f2[pos], p2[pos]

    def band(lo, hi):
        return window_mean(f2, p2, lo, hi)

    i0, i1 = np.searchsorted(f2, [18.95e3, 19.05e3])
    pilot_peak = float(np.max(p2[i0:i1]))
    guard = np.concatenate([p2[(f2 > 16e3) & (f2 < 18.5e3)], p2[(f2 > 19.5e3) & (f2 < 22e3)]])
    guard_level = float(np.median(guard))
    return {
        "pilot_db": db(pilot_peak / guard_level),
        "rds_db": db(band(55.5e3, 58.5e3) / band(59.5e3, 62.5e3)),
        "audio_snr_db": db(band(200, 15e3) / guard_level),
    }


# --------------------------------------------------------------------------- AM

def am_carrier_metrics(f, p, fc, measure_bw, floor, tol_hz=40.0):
    """Look for an AM carrier at a channel centre.

    cnr_db         carrier power over noise power in `measure_bw` (comparable to
                   the CNR a receiver would see in a 9-10 kHz channel)
    freq_err_hz    carrier offset from the channel centre (stations are within
                   a few Hz; electrical-noise spurs usually are not)
    prominence_db  carrier peak over the median of the surrounding channel,
                   separates a real carrier from broadband hash
    """
    df = f[1] - f[0]
    i0, i1 = np.searchsorted(f, [fc - tol_hz, fc + tol_hz])
    if i1 <= i0:
        return {"cnr_db": np.nan, "freq_err_hz": np.nan, "prominence_db": np.nan}
    k = i0 + int(np.argmax(p[i0:i1]))
    carrier = float(np.sum(p[max(k - 2, 0): k + 3]) * df)
    noise = floor * measure_bw
    ring = np.abs(f - fc)
    sel = (ring > 300) & (ring < measure_bw / 2)
    return {
        "cnr_db": db(carrier / noise),
        "freq_err_hz": float(f[k] - fc),
        "prominence_db": db(p[k] / np.median(p[sel])),
    }


def am_mod_index(x, fs, f_offset):
    """Noise-corrected modulation depth of an AM channel.

    The signal is rotated so the carrier sits on the real axis. AM programme audio
    then lives only in the in-phase (I) part, while receiver noise is split evenly
    between I and Q. So var(I) - var(Q) measures the modulation alone.

    About 0 for an unmodulated carrier (typical of interference spurs) whatever
    the noise level; roughly 0.1-0.6 for a station carrying programme audio.
    """
    n = np.arange(len(x))
    bb = x * np.exp(-2j * np.pi * f_offset * n / fs).astype(np.complex64)
    bb = resample_poly(bb, 1, int(round(fs / 48e3)))   # -> ~48 kS/s
    bb = resample_poly(bb, 1, 4)                         # -> ~12 kS/s, ~4.5 kHz audio
    fs2 = fs / int(round(fs / 48e3)) / 4
    k = int(0.05 * fs2)                                  # 50 ms carrier-phase tracker
    carrier = np.convolve(bb, np.ones(k) / k, mode="same")
    rot = bb * np.conj(carrier) / (np.abs(carrier) + 1e-12)
    rot = rot[k:-k]
    i, q = rot.real, rot.imag
    return float(np.sqrt(max(np.var(i) - np.var(q), 0.0)) / np.mean(i))
