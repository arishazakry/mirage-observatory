"""Channel plans for AM and FM broadcast bands.

Each region preset says where the channels are, how far apart they are,
and how the RTL-SDR V3 must be configured to receive them.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class BandPlan:
    band: str              # "FM" or "AM"
    first_hz: float        # lowest channel centre
    last_hz: float         # highest channel centre
    spacing_hz: float      # channel raster
    measure_bw_hz: float   # FM: width of the "core" window used for CNR
                           # AM: noise bandwidth used to normalise carrier CNR
    direct_sampling: int   # 0 = quadrature (tuner), 2 = Q-branch direct sampling (V3, <24 MHz)

    
    def channels(self) -> np.ndarray:
        """Return the channel centres as a 1D array of Hz.

        Used for the sweep and for the station list. The RTL-SDR V3 can only tune to these centres.
        """
        n = int(round((self.last_hz - self.first_hz) / self.spacing_hz)) + 1
        return self.first_hz + self.spacing_hz * np.arange(n)

    def snap_between_channels(self, f_hz: float) -> float:
        """Move a tuning centre to the midpoint between two channels.

        The RTL-SDR has a DC spike at the tuned centre; keeping it between
        channels stops it from looking like (or masking) a station.
        """
        k = np.floor((f_hz - self.first_hz) / self.spacing_hz)
        return float(self.first_hz + self.spacing_hz * (k + 0.5))


REGIONS: dict[str, dict[str, BandPlan]] = {
    # ITU Region 2 (US, Canada, Latin America): FM on odd tenths, AM on 10 kHz.
    "americas": {
        "FM": BandPlan("FM", 87.9e6, 107.9e6, 200e3, 120e3, 0),
        "AM": BandPlan("AM", 530e3, 1700e3, 10e3, 9e3, 2),
    },
    # japan is different than most of Asia and rest of the world, with FM starting at 76 MHz and AM on 9 kHz spacing.
    "japan": {
        "FM": BandPlan("FM", 76.0e6, 95.0e6, 100e3, 80e3, 0),
        "AM": BandPlan("AM", 531e3, 1602e3, 9e3, 8e3, 2),
    },
    "brazil": {
        "FM": BandPlan("FM", 76.0e6, 107.9e6, 200e3, 120e3, 0),
        "AM": BandPlan("AM", 530e3, 1700e3, 10e3, 9e3, 2),
    },
    # Most of Europe, Africa, Middle East, Asia-Pacific (incl. Malaysia).
    "intl": {
        "FM": BandPlan("FM", 87.5e6, 108.0e6, 100e3, 80e3, 0),
        "AM": BandPlan("AM", 531e3, 1602e3, 9e3, 8e3, 2),
    },
}


def get_plan(region: str, band: str) -> BandPlan:
    try:
        return REGIONS[region][band.upper()]
    except KeyError as exc:
        raise ValueError(f"unknown region/band {region}/{band}; regions: {list(REGIONS)}") from exc
