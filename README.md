# mirage_scan: scanning stage for the MIRAGE radio observatory

Finds the AM and FM broadcast stations a receiver can actually hear, and writes
a `recording_list.csv` for the recording stage.

It combines your two methods. Each feeds the same verification step:

```
 reference list (FCC / CSV) ──► listed channels ──┐
                                                  ├──► probe each channel ──► catalogue ──► recording_list.csv
 band sweep (whole AM/FM band) ──► candidates ────┘     (is it a real station?)
```

* **Method 1, list-driven:** look up licensed stations near the receiver and tune to each.
* **Method 2, sweep:** measure every channel on the band raster and keep anything above the noise.
* **Probe (verification):** a sweep sees *energy*, not stations. Each candidate is
  tuned individually and checked for evidence of a broadcast:
  * **FM:** the 19 kHz stereo pilot, RDS at 57 kHz, or clean programme audio
    after demodulation. This rejects spill-over from strong neighbours,
    especially HD Radio sidebands, which light up the channels ±200 kHz from a
    digital station.
  * **AM:** a carrier exactly on the channel (within ±36 Hz), clearly above
    its surroundings, *and* carrying audio modulation. This rejects
    electrical-noise spurs, which are common in cities and often unmodulated or
    off-frequency.

## Statuses in `catalog.csv`

| status | meaning |
| --- | --- |
| `confirmed` | listed and verified on air |
| `unlisted_signal` | verified on air but not in the reference list: a distant station, a missing translator/LPFM, an intermod product (see `notes`), or unlicensed |
| `listed_weak` | listed, some energy, but failed verification |
| `listed_not_heard` | listed, nothing there (off air, too far, blocked, or antenna/direction) |
| `rejected` | sweep candidate that failed verification (usually neighbour leakage) |

`record = True` means verified **and** CNR ≥ 20 dB (configurable). Only those rows
go into `recording_list.csv`.

## Install on the Pi 5

```bash
sudo apt install rtl-sdr python3-numpy python3-scipy python3-matplotlib python3-venv
cd mirage_scan
python3 -m venv --system-site-packages .venv && source .venv/bin/activate
pip install pyrtlsdr pytest
python -m pytest -q          # 6 tests; a test-only fake radio stands in for the dongle
```

Layout:

```
mirage_scan.py     driver: the only module your pipeline imports
scanlib/           internals (band plans, SDR access, DSP, sweep, probe, catalogue)
tests/             test suite (includes fake_radio.py, used only by the tests)
tools/             plot_run.py
```

Copy `mirage_scan.py` and `scanlib/` next to your main pipeline script, or add
this folder to `PYTHONPATH`.

Only one program can use the dongle at a time. Stop `rtl_tcp`, OpenWebRX or
SDR++ first, e.g. `sudo systemctl stop rtl_tcp`.

If `import rtlsdr` fails with an error mentioning `rtlsdr_set_dithering`, your
system librtlsdr is older than the pyrtlsdr wrapper expects. Either install the
RTL-SDR Blog driver build, or pin an older wrapper: `pip install "pyrtlsdr<0.3"`.

## Usage

From your main pipeline:

```python
import logging
import mirage_scan

logging.basicConfig(level=logging.INFO)   # scan progress goes to the "mirage_scan" logger

# 1. Reference list: licensed stations within 120 km of central Ann Arbor (needs internet).
#    Save it once and reuse the CSV for later runs.
stations = mirage_scan.fetch_station_list(42.2808, -83.7430, radius_km=120, save_to="stations.csv")
# stations = mirage_scan.load_station_list("stations.csv")

# 2. Scan (both methods, both bands)
result = mirage_scan.run_scan(stations=stations,
                              location="Ann Arbor, 3rd floor window",
                              antenna="V3 dipole, 75 cm elements")

# 3. Hand off to the recording stage
for ch in result.recording_list:
    print(ch["band"], ch["freq_hz"], ch["callsign"], ch["cnr_db"])
```

Common variations:

```python
cfg = mirage_scan.ScanConfig(gain_db=20.0, record_min_cnr_fm_db=25)   # change any setting
mirage_scan.run_scan(stations="stations.csv", bands=["FM"], method="sweep", config=cfg)
mirage_scan.run_scan(stations="stations.csv", fast=True)                # shorter captures, quick check

# Reuse one open dongle for scanning and recording (run_scan leaves it open)
sdr = mirage_scan.open_sdr()
result = mirage_scan.run_scan(stations=stations, source=sdr)
# ... recording stage uses `sdr` ...
sdr.close()
```

`run_scan` returns a `ScanResult`:

| attribute | contents |
| --- | --- |
| `recording_list` | channels to record: band, freq_hz, callsign, status, cnr_db, stereo, notes |
| `catalog` | every listed or detected channel with all measurements and its status |
| `channels(band, status)` | filter helper, e.g. `result.channels("FM", "unlisted_signal")` |
| `sweep_rows`, `spectra` | per-band sweep measurements and stitched spectrum |
| `summary` | per-band counts by status |
| `run_dir` | output folder (None when `save=False`) |

On real hardware a full scan takes roughly 1–2 minutes (13 FM hops, one probe
per candidate, one long AM capture). To plot what it saw:
`python tools/plot_run.py runs/<timestamp>`.

With `save=True` (the default), each run also writes a timestamped folder:

| file | contents |
| --- | --- |
| `recording_list.csv` | channels to record: frequency, callsign, CNR, stereo |
| `catalog.csv` | every listed or detected channel with all measurements and its status |
| `sweep_FM.csv`, `sweep_AM.csv` | per-channel sweep measurements on the full raster |
| `spectrum_*.npz` | the stitched raw spectrum (for plots and later analysis) |
| `run.json` | time, location, antenna, every threshold used, summary counts |

## Settings that matter (`ScanConfig`, defined in `scanlib/config.py`)

| setting | default | when to change |
| --- | --- | --- |
| `gain_db` | 29.7 | Lower it (`ScanConfig(gain_db=20)`) if you see `possible intermod` notes or many unlisted signals near strong locals. |
| `detect_cnr_db` | 6 | Lower to catch weaker stations (more probes, more rejects). |
| `record_min_cnr_fm_db` / `_am_db` | 20 | Set from listening tests (see below). |
| `am_min_mod_index` | 0.05 | Raise if spurs still pass; a silent station can briefly fail. |
| `region` | americas | `ScanConfig(region="intl")` for 87.5–108 MHz / 100 kHz and AM 9 kHz (e.g. Europe, Malaysia); `"japan"` |

## Station lists outside the US

The FCC query covers US stations only, and many Canadian stations near Detroit
won't appear. For other countries, export a list from a national regulator or
FMLIST and save it with these columns:

```
band,freq_hz,callsign,service,status,distance_km,source
FM,91700000,WUOM,FM,LIC,3.2,manual
```

## Known limitations

* **FCC endpoint:** the downloader targets `transition.fcc.gov/fcc-bin/fmq|amq`
  with pipe-delimited output. It parses fields by pattern, but it was not tested
  live against the FCC. If it errors, it prints the query URL to check in a browser.
* **AM on the V3** uses direct sampling, which is noisy and has no front-end
  filtering. Use a long-wire antenna outdoors or near a window. Expect strong
  stations to create images elsewhere on the band.
* **Time dependence:** AM coverage changes completely after sunset (skywave), and
  FM can vary with weather and tropospheric conditions. One scan is a snapshot.
* **Heuristics:** the HD Radio flag and the AM modulation test are heuristics,
  validated on synthetic signals so far.
