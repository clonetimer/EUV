"""HDF5 run archiver (manual appendix C layout).

Layout written per run::

    /run_metadata            attrs: run_id, start_time, recipe_hash,
                                    model_hashes, random_seed
    /time/slow               periodic time axis
    /time/events             event timestamps, EVENT_SEQ, DROP_ID
    /devices/LE-xx/{inputs,states,outputs}/<signal>
    /pulses/<DROP_ID>/droplet_state | pre_pulse | target_state | main_pulse
                      euv_source | collector_if | measurements | quality_flags
    /alarms
    /energy_balance
    /mass_balance
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np


class Archiver:
    def __init__(self, path: str, run_metadata: Optional[Dict[str, Any]] = None):
        self.path = path
        self.run_metadata = run_metadata or {}
        self.slow_t: List[float] = []
        self.slow_series: Dict[str, List[float]] = {}   # signal -> values
        self.slow_quality: Dict[str, List[int]] = {}   # native quality bitmask
        self.slow_usable: Dict[str, List[bool]] = {}   # native Sample.usable
        self.events: List[Dict[str, Any]] = []
        self.pulses: Dict[int, Dict[str, Dict[str, Any]]] = {}

    # -- slow channels ------------------------------------------------------
    def track_signal(self, name: str) -> None:
        self.slow_series.setdefault(name, [])
        self.slow_quality.setdefault(name, [])
        self.slow_usable.setdefault(name, [])

    def record_slow(self, t: float, bus) -> None:
        self.slow_t.append(t)
        for name in self.slow_series:
            s = bus.read(name)
            v = s.value if s is not None else np.nan
            try:
                self.slow_series[name].append(float(v))
            except (TypeError, ValueError):
                self.slow_series[name].append(np.nan)
            self.slow_quality[name].append(int(s.quality) if s is not None else 0)
            self.slow_usable[name].append(bool(s.usable) if s is not None else False)

    # -- event channel ------------------------------------------------------
    def record_event(self, t_s: float, seq: int, kind: str,
                     drop_id: Optional[int]) -> None:
        self.events.append({"t_ns": int(round(t_s * 1e9)), "seq": seq,
                            "kind": kind, "drop_id": -1 if drop_id is None else drop_id})

    # -- per-droplet records --------------------------------------------------
    def pulse_section(self, drop_id: int, section: str) -> Dict[str, Any]:
        return self.pulses.setdefault(drop_id, {}).setdefault(section, {})

    # -- finalisation ---------------------------------------------------------
    def finalize(self, devices, ctx) -> None:
        import os
        if not self.path or self.path == os.devnull:
            return
        import h5py
        with h5py.File(self.path, "w") as f:
            meta = f.create_group("run_metadata")
            for k, v in self.run_metadata.items():
                meta.attrs[k] = v

            tg = f.create_group("time")
            tg.create_dataset("slow", data=np.asarray(self.slow_t, dtype=np.float64))
            if self.events:
                ev_dtype = np.dtype([("t_ns", "u8"), ("seq", "u8"),
                                     ("drop_id", "i8"), ("kind", "S24")])
                arr = np.array([(e["t_ns"], e["seq"], e["drop_id"], e["kind"])
                                for e in self.events], dtype=ev_dtype)
                tg.create_dataset("events", data=arr)

            # Keep all three per-signal arrays aligned to /time/slow.
            # Create parent groups explicitly so HDF5 layout is deterministic.
            slow_group = f.require_group("devices/slow")
            quality_group = f.require_group("devices/slow_quality")
            usable_group = f.require_group("devices/slow_usable")
            expected_count = len(self.slow_t)
            for name, values in self.slow_series.items():
                quality = self.slow_quality[name]
                usable = self.slow_usable[name]
                if not (len(values) == len(quality) == len(usable) == expected_count):
                    raise ValueError(
                        f"slow signal archive length mismatch for {name}: "
                        f"values={len(values)}, quality={len(quality)}, "
                        f"usable={len(usable)}, time={expected_count}"
                    )
                slow_group.create_dataset(name, data=np.asarray(values, dtype=np.float64))
                quality_group.create_dataset(name, data=np.asarray(quality, dtype=np.uint16))
                usable_group.create_dataset(name, data=np.asarray(usable, dtype=np.bool_))

            pg = f.create_group("pulses")
            for drop_id in sorted(self.pulses):
                g = pg.create_group(str(drop_id))
                for section, fields in self.pulses[drop_id].items():
                    s = g.create_group(section)
                    for k, v in fields.items():
                        try:
                            s.create_dataset(k, data=np.asarray(v))
                        except TypeError:
                            s.attrs[k] = str(v)

            # alarms
            if ctx.log:
                al_dtype = np.dtype([("time_s", "f8"), ("le_id", "S8"),
                                     ("severity", "i2"), ("code", "S16"),
                                     ("drop_id", "i8")])
                arr = np.array([(a["time_s"], a["le_id"], a["severity"],
                                 a["code"], -1 if a["drop_id"] is None else a["drop_id"])
                                for a in ctx.log], dtype=al_dtype)
                f.create_dataset("alarms", data=arr)

            # balances reported by devices
            eb: Dict[str, float] = {}
            mb: Dict[str, float] = {}
            for d in devices:
                rep = getattr(d, "balance_report", None)
                if callable(rep):
                    e, m = rep()
                    eb.update(e or {})
                    mb.update(m or {})
            # run-level tin mass balance kept in shared state
            for k, v in (ctx.state.get("mass") or {}).items():
                mb[f"tin_{k}_kg"] = float(v)
            if eb:
                f.create_dataset("energy_balance",
                                 data=np.array(list(eb.values())),
                                 dtype=np.float64)
                f["energy_balance"].attrs["names"] = list(eb.keys())
            if mb:
                f.create_dataset("mass_balance",
                                 data=np.array(list(mb.values())),
                                 dtype=np.float64)
                f["mass_balance"].attrs["names"] = list(mb.keys())
