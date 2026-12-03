"""Command-line scenario runner.

Usage:
    euv-sim --scenario SCN-002 --out runs/scn002.h5 [--plot]
"""
from __future__ import annotations

import argparse
from pathlib import Path

from .. import scenarios
from ..sim import run_scenario


TRACK_SLOW = ["PRESSURE_ZONES", "VAC_READY", "PERMIT_LASER", "SOURCE_STATE",
              "MP_ENERGY_SP", "E_IF_SETPOINT", "COLL_R_REL", "COLL_SN_THICK",
              "COLL_LIFE_RUL", "TIN_CAPTURED", "SOURCE_HEALTH", "EUV_GAS_TRANS"]


def main(argv=None):
    ap = argparse.ArgumentParser(description="EUV LPP source L1 co-simulation")
    ap.add_argument("--scenario", default="SCN-002")
    ap.add_argument("--out", type=Path, help="output HDF5 path")
    ap.add_argument("--list-scenarios", action="store_true", help="list available scenarios")
    ap.add_argument("--plot", action="store_true")
    ap.add_argument("--no-check", action="store_true",
                    help="skip the acceptance assertions")
    args = ap.parse_args(argv)

    if args.list_scenarios:
        for name, scenario in sorted(scenarios.REGISTRY.items()):
            print(f"{name}  {scenario.description}")
        return 0
    try:
        scen = scenarios.get(args.scenario)
    except KeyError as error:
        ap.error(error.args[0])
    out = args.out or Path("runs") / f"{scen.name}.h5"
    out.parent.mkdir(parents=True, exist_ok=True)

    print(f"[{scen.name}] {scen.description}")
    print(f"  t_end={scen.t_end}s  dt={scen.dt_macro}s  warm_start={scen.warm_start}")
    bundle = run_scenario(scen, out_h5=str(out), check=not args.no_check,
                          track_slow=TRACK_SLOW)

    from .export_deliverables import export_deliverables
    export_deliverables(bundle, str(out.with_name(f"{out.stem}-deliverables")))

    pulses = bundle.ctx.state["pulses"]
    fired = [p for p in pulses if p["fired"]]
    print(f"  droplets={len(pulses)}  fired={len(fired)}")
    if fired:
        import statistics as st
        eif = [p["E_IF"] for p in fired if p["E_IF"] > 0]
        if eif:
            mu = st.mean(eif)
            print(f"  E_IF mean={mu:.3e} J  3sigma={300*st.pstdev(eif)/mu:.2f}%")
    print(f"  archived -> {out}")

    if args.plot:
        from .make_plots import plot_run
        png = str(out.with_name(f"{out.stem}_plots.png"))
        plot_run(bundle, png)
        print(f"  plots    -> {png}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
