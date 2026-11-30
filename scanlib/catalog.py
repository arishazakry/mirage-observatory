"""Merge the station list, sweep and probe into one catalogue + a recording list."""
from __future__ import annotations

import numpy as np

from .bandplan import BandPlan
from .config import ScanConfig

# status values, in the order they are explained in the README
CONFIRMED = "confirmed"            # listed and verified on air
UNLISTED = "unlisted_signal"       # verified on air but not in the reference list
LISTED_WEAK = "listed_weak"        # listed, some energy, failed verification
LISTED_NOT_HEARD = "listed_not_heard"
REJECTED = "rejected"              # sweep candidate that failed verification


def snap(freq_hz: float, plan: BandPlan):
    ch = plan.channels()
    i = int(np.argmin(np.abs(ch - freq_hz)))
    return float(ch[i]) if abs(ch[i] - freq_hz) <= plan.spacing_hz / 2 else None


def build(plan: BandPlan, cfg: ScanConfig, listed: list[dict], sweep_rows: list[dict] | None,
          probe: dict) -> list[dict]:
    by_ch = {}
    for st in listed:
        ch = snap(st["freq_hz"], plan)
        if ch is not None:
            by_ch.setdefault(ch, []).append(st)
    sweep_by_ch = {r["freq_hz"]: r for r in (sweep_rows or [])}

    rows = []
    for ch in sorted(set(by_ch) | set(probe)):
        sts = sorted(by_ch.get(ch, []), key=lambda s: s.get("distance_km") or 1e9)
        sw = sweep_by_ch.get(ch, {})
        pr = probe.get(ch, {})
        is_listed = bool(sts)
        verified = bool(pr.get("verified"))
        if is_listed and verified:
            status = CONFIRMED
        elif verified:
            status = UNLISTED
        elif is_listed:
            status = LISTED_WEAK if pr.get("cnr_db", -99) >= cfg.detect_cnr_db else LISTED_NOT_HEARD
        else:
            status = REJECTED

        min_cnr = cfg.record_min_cnr_fm_db if plan.band == "FM" else cfg.record_min_cnr_am_db
        row = {
            "band": plan.band,
            "freq_hz": ch,
            "freq_label": f"{ch / 1e6:.1f} MHz" if plan.band == "FM" else f"{ch / 1e3:.0f} kHz",
            "status": status,
            "record": bool(verified and pr.get("cnr_db", -99) >= min_cnr),
            "callsign": sts[0]["callsign"] if sts else "",
            "also_listed": ";".join(s["callsign"] for s in sts[1:]),
            "distance_km": sts[0].get("distance_km") if sts else None,
            "sweep_cnr_db": sw.get("cnr_db"),
            "sweep_flags": ";".join(sw.get("flags", [])),
            "notes": "",
        }
        for k, v in pr.items():
            if k not in ("verified",):
                row["probe_" + k] = v
        rows.append(row)

    _flag_intermod(rows, plan)
    return rows


def _flag_intermod(rows, plan: BandPlan):
    """Mark unlisted FM signals that sit on a 3rd-order product (2a - b) of two strong stations.

    A dongle driven too hard by strong locals creates phantom stations there.
    """
    if plan.band != "FM":
        return
    strong = [r["freq_hz"] for r in rows
              if r["status"] == CONFIRMED and (r.get("probe_cnr_db") or 0) >= 30]
    for r in rows:
        if r["status"] != UNLISTED:
            continue
        for a in strong:
            for b in strong:
                if a != b and abs(2 * a - b - r["freq_hz"]) <= plan.spacing_hz / 2:
                    r["notes"] = f"possible intermod 2x{a / 1e6:.1f}-{b / 1e6:.1f}; retry with lower gain"
                    break
            if r["notes"]:
                break


def recording_list(rows: list[dict], cfg: ScanConfig) -> list[dict]:
    keep = [r for r in rows if r["record"]]
    return [{"band": r["band"], "freq_hz": r["freq_hz"], "freq_label": r["freq_label"],
             "callsign": r["callsign"], "status": r["status"],
             "cnr_db": round(r.get("probe_cnr_db", float("nan")), 1),
             "stereo": bool((r.get("probe_pilot_db") or 0) >= cfg.fm_pilot_db) if r["band"] == "FM" else "",
             "notes": r["notes"]} for r in keep]
