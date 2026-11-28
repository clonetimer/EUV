"""Execute native 14-device EUV without modifying its physical models."""
import csv,hashlib,json,sys,time
from pathlib import Path
import numpy as np
from euv_sim.sim import build_sim,run
from euv_sim.scenarios.base import Scenario
from euv_sim.core.scheduler import FaultSpec
from e5_common import *
BASE="00375be72c91a86f9b0b10625e3e4e8f72d397ba"
g=int(sys.argv[1]); out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=False)
role=ROLES[g]; seed=202611280+g
rng=np.random.default_rng(202612000+g)
# Local sensitivity profiles; not device tolerances. Every run in group shares params.
scale=rng.uniform(.95,1.05,6)
over={"LE-01":{"d_droplet_nom_m":30e-6*scale[0]},
      "LE-03":{"eta_ext":.8*scale[1]},
      "LE-10":{"S_eff_m3s":.5*scale[2],"volume_m3":.5*scale[3]},
      "LE-11":{"K_cal0":scale[4],"noise_rel":.01*scale[5]}}
starts=dict(zip(ROOTS,rng.permutation([4.,4.7,5.4,6.1]).tolist()))
manifest=[]
for i,roots in enumerate(VAL if role=="val" else SOURCE):
    faults=[FaultSpec(*FAULTS[r],starts[r],11.8) for r in roots]
    sid=f"g{g:02}_c{i:02}"
    s=Scenario(sid,"R1 E5",12.,dt_macro=DT,warm_start=True,param_overrides=over,faults=faults,seed=seed)
    params=s.build_params()
    profile=hashlib.sha256(json.dumps(params,sort_keys=True).encode()).hexdigest()
    b=build_sim(s.t_end,s.dt_macro,s.seed,params=params,scenario_name=sid,faults=s.faults)
    assert len(b.devices)==14 and len(b.links)>0
    data={}
    def record(t,bus):
        k=round(t/DT)
        if k<1 or k>600 or abs(t-k*DT)>1e-7:return
        row=[]
        for name in CHANNELS:
            x=bus.read(name)
            # Numerical monitor readings and held commands; no fault/quality codes.
            # No future-stamped event, and no arbitrarily old event sample.
            max_age=.12 if name in ("PP_ENERGY_ACT","MP_ENERGY_ACT","MEAS_E_INBAND","MEAS_DROP_DIAM") else .1
            valid=x is not None and -1e-8<=t-x.time_ns*1e-9<=max_age and isinstance(x.value,(int,float,np.number)) and np.isfinite(x.value)
            row.append(float(x.value) if valid else None)
        data[k]=row
    b.archiver.record_slow=record
    t0=time.perf_counter();run(b);elapsed=time.perf_counter()-t0
    assert set(data)==set(range(1,601))
    a=np.array([[np.nan if x is None else x for x in data[k]] for k in range(1,601)])
    path=out/(sid+".csv")
    with path.open("w",newline="") as f:
        w=csv.writer(f);w.writerow(("time_s",)+CHANNELS)
        for k in range(1,601):w.writerow([round(k*DT,8)]+["" if x is None else x for x in data[k]])
    pulses=b.ctx.state["pulses"]; fired=sum(bool(p.get("fired")) for p in pulses)
    # Reference audit only, never input to classifier or action choice.
    energy,_=b.sched.by_id["LE-07"].balance_report()
    total=energy["laser_on_target_J"]
    error=abs(total-sum(v for k,v in energy.items() if k!="laser_on_target_J"))
    assert np.isfinite(error) and error<=max(1e-9,1e-10*abs(total))
    assert fired>0
    m=dict(id=sid,group=g,role=role,roots=list(roots),seed=seed,profile_hash=profile,parameter_overrides=over,onsets={r:starts[r] for r in roots},fault_ids=[list(FAULTS[r]) for r in roots],file=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),ticks=len(data),device_count=len(b.devices),icd_links=len(b.links),fired_pulses=fired,energy_closure_error_J=error,finite_fraction=np.isfinite(a).mean(0).tolist(),sim_seconds=elapsed,base=BASE)
    manifest.append(m)
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2,allow_nan=False))
    print(sid,roots,fired,elapsed,flush=True)
