"""Result plotting for a run bundle (matplotlib, single PNG)."""
from __future__ import annotations

import numpy as np


def plot_run(bundle, path: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    pulses = bundle.ctx.state["pulses"]
    fired = [p for p in pulses if p["fired"]]
    t_fire = np.array([p["t_mainpulse"] for p in fired])
    e_if = np.array([p["E_IF"] for p in fired])
    ce = np.array([p["ce"] for p in fired])
    meas = np.array([p["meas_E"] for p in fired])

    fig, axes = plt.subplots(3, 2, figsize=(13, 11))
    fig.suptitle("EUV LPP source L1 co-simulation — "
                 + bundle.archiver.run_metadata.get("scenario", ""), fontsize=13)

    # 1) vacuum pump-down
    ax = axes[0, 0]
    st_ = bundle.archiver.slow_t
    p_ch = bundle.archiver.slow_series.get("PRESSURE_ZONES", [])
    if st_ and len(p_ch) == len(st_):
        ax.semilogy(st_, np.maximum(p_ch, 1e-12))
    ax.set_xlabel("time [s]"); ax.set_ylabel("source-chamber pressure [Pa]")
    ax.set_title("Vacuum pump-down")

    # 2) state timeline
    ax = axes[0, 1]
    hist = bundle.sched.by_id["LE-12"].history
    if hist:
        ts = [0.0] + [t for t, _ in hist]
        ss = [0] + [s for _, s in hist]
        ax.step(ts + [bundle.sched.t_end], ss + [ss[-1]], where="post")
    ax.set_xlabel("time [s]"); ax.set_ylabel("state")
    ax.set_yticks(range(8))
    ax.set_yticklabels(["OFF", "SAFE", "PUMP", "READY", "RUN",
                        "DEGRADED", "FAULT", "MAINT"])
    ax.set_title("Source operating state machine")

    # 3) IF pulse energy + dose setpoint
    ax = axes[1, 0]
    ax.plot(t_fire, e_if * 1e3, ".", ms=2, label="IF in-band energy")
    ax.plot(t_fire, meas * 1e3, ",", ms=1, alpha=0.5, label="metrology")
    sched_sp = bundle.ctx.state.get("dose_setpoints")
    sp0 = bundle.ctx.params["LE-12"]["E_if_sp_J"]
    if sched_sp:
        step_t, step_v = sched_sp[0]
        ax.axhline(sp0 * 1e3, color="grey", ls="--", lw=1)
        ax.axvline(step_t, color="red", ls=":", lw=1)
        ax.axhline(step_v * 1e3, color="red", ls="--", lw=1, label="setpoint step")
    else:
        ax.axhline(sp0 * 1e3, color="red", ls="--", lw=1, label="setpoint")
    ax.set_xlabel("time [s]"); ax.set_ylabel("IF in-band energy [mJ]")
    ax.set_title("Dose control"); ax.legend(fontsize=8)

    # 4) conversion efficiency
    ax = axes[1, 1]
    ax.plot(t_fire, ce * 100, ".", ms=2)
    ax.set_xlabel("time [s]"); ax.set_ylabel("CE [%]")
    ax.set_title("Laser→in-band conversion efficiency")

    # 5) collector contamination / reflectance
    ax = axes[2, 0]
    r_rel = bundle.archiver.slow_series.get("COLL_R_REL", [])
    if st_ and len(r_rel) == len(st_):
        ax.plot(st_, r_rel)
    ax.set_xlabel("time [s]"); ax.set_ylabel("relative reflectance")
    ax.set_title("Collector mirror health")

    # 6) energy balance partition
    ax = axes[2, 1]
    c = bundle.sched.by_id["LE-07"].cum
    if c["in"] > 0:
        labels = ["in-band\nEUV", "out-of-band", "kinetic", "back-refl",
                  "transmitted", "heat"]
        vals = [c["IB"], c["OOB"], c["KE"], c["REF"], c["TRANS"], c["HEAT"]]
        vals = [v / c["in"] * 100 for v in vals]
        ax.bar(labels, vals)
        ax.set_ylabel("fraction of laser energy [%]")
        ax.set_title("Energy partition (sums to 100%)")
        for i, v in enumerate(vals):
            ax.text(i, v, f"{v:.1f}", ha="center", va="bottom", fontsize=7)

    fig.tight_layout(rect=[0, 0, 1, 0.97])
    fig.savefig(path, dpi=130)
    plt.close(fig)
