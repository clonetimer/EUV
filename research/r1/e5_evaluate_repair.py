"""R1 E5 frozen development comparison; path evidence restricted to observable segments."""
import csv,hashlib,json,sys,time
from pathlib import Path
import numpy as np
from sklearn.linear_model import LogisticRegression,Ridge
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.model_selection import GroupKFold
from sklearn.metrics import f1_score,precision_score,recall_score
from sklearn.base import clone
from scipy.special import expit,logit
from scipy.optimize import minimize_scalar
from e5_common import *
D=Path(sys.argv[1]);O=Path(sys.argv[2]);O.mkdir(exist_ok=True,parents=True)
records=[]; groups={}; hashes={}; prefixes={}
for g,role in enumerate(ROLES):
    p=D/f"r1-e5-data-{g}"
    m=json.loads((p/"manifest.json").read_text())
    assert [tuple(r["roots"]) for r in m]==list(VAL if role=="val" else SOURCE)
    assert all(r["group"]==g and r["role"]==role and r["seed"]==202611280+g and r["device_count"]==14 and r["ticks"]==600 and r["base"]=="00375be72c91a86f9b0b10625e3e4e8f72d397ba" for r in m)
    assert len({r["profile_hash"] for r in m})==1;groups[g]=m[0]["profile_hash"]
    for r in m:
        f=p/r["file"]; assert f.resolve().is_relative_to(p.resolve())
        h=hashlib.sha256(f.read_bytes()).hexdigest();assert h==r["sha256"]
        assert hashes.setdefault(h,g)==g,"cross-group identical observable data"
        with f.open() as fh:
            rd=csv.reader(fh);assert tuple(next(rd))==("time_s",)+CHANNELS
            raw=np.array([[float(v) if v else np.nan for v in row] for row in rd])
        assert raw.shape==(600,9) and np.allclose(raw[:,0],np.arange(1,601)*DT,atol=1e-8)
        a=raw[:,1:]/np.asarray(SCALE)
        if g not in prefixes:prefixes[g]=a[:150]
        else:assert np.allclose(prefixes[g],a[:150],rtol=1e-9,atol=1e-10,equal_nan=True),"pre-fault mismatch"
        # Fixed observation window and causal missing-value handling. No future fill.
        obs=a[74:550,:7].copy()  # CHG005A: uniformly exclude future-stamped diameter channel
        missing=~np.isfinite(obs)
        assert np.all(np.isfinite(obs[:76]).sum(0)>0),"no valid pre-window"
        # impute only from own pre-window medians and last valid sample.
        v=np.nanmedian(obs[:76],axis=0)
        for k in range(len(obs)):
            v=np.where(np.isfinite(obs[k]),obs[k],v);obs[k]=v
        records.append(dict(meta=r,x=obs,missing=missing.mean(0)))
assert len(records)==111 and len(set(groups.values()))==16
assert sum(r["meta"]["role"]=="train" for r in records)==48
def trans(x):
    z=x.copy()
    z[:,0]=x[:,0]-x[:,1]  # PP tracking
    z[:,2]=x[:,2]-x[:,3]  # MP tracking
    z[:,4]=x[:,4]-x[:,5]  # dose tracking
    # nominal first-order vacuum residual, using fixed 0.5m3 / 0.5m3/s, running gas load.
    z[:,6]=np.gradient(x[:,6],DT)-(1.02-x[:,6])
    return z
def summary(x,temporal):
    pre=x[:76]; x=x-np.median(pre,axis=0)
    # Four equal-size segments, pooling removes time order in static ablation.
    blocks=np.array_split(x[76:],4)
    def stat(v):return np.r_[np.mean(v,axis=0),np.std(v,axis=0)]
    if temporal:return np.concatenate([stat(b) for b in blocks])
    return np.tile(stat(x[76:]),4)
def feature(rec,physics,temporal):
    return np.r_[summary(trans(rec["x"]) if physics else rec["x"],temporal),rec["missing"]]
def lab(r):return [int(n in r["meta"]["roots"]) for n in ROOTS[:3]]
def subset(role):return [r for r in records if r["meta"]["role"]==role]
T,C,V=(subset(r) for r in ("train","cal","val"))
y,c,Y=(np.array([lab(r) for r in a]) for a in (T,C,V))
g=np.array([r["meta"]["group"] for r in T]);G=np.array([r["meta"]["group"] for r in V])
unknown=np.array(["CO" in r["meta"]["roots"] for r in V])
unseen=np.array([set(r["meta"]["roots"])=={"PP","MET"} for r in V])
assert unknown.sum()==10 and unseen.sum()==5
cv=list(GroupKFold(4).split(T,y,g))
def model(k):
    if k.startswith("lr"):return make_pipeline(StandardScaler(),LogisticRegression(C=float(k[2:]),max_iter=2000))
    return RandomForestClassifier(n_estimators=100,max_depth=5 if k=="rf5" else None,random_state=17,n_jobs=1)
def fit(k,X,y):return [model(k).fit(X,y[:,i]) for i in range(3)]
def proba(m,x):return np.stack([a.predict_proba(x)[:,1] for a in m],axis=1)
def metrics(pred,mask):
    yy=Y[mask]; pp=pred[mask]
    if len(yy)==0:return {}
    inter=(yy&pp).sum(1);union=(yy|pp).sum(1)
    return dict(n=int(mask.sum()),exact=float(np.all(yy==pp,axis=1).mean()),jaccard=float(np.divide(inter,union,out=np.ones(len(yy),float),where=union>0).mean()),macro_f1=float(f1_score(yy,pp,average="macro",zero_division=0)),micro_f1=float(f1_score(yy,pp,average="micro",zero_division=0)),miss=int((yy*(1-pp)).sum()),extra=int(((1-yy)*pp).sum()),cost=int(5*(yy*(1-pp)).sum()+((1-yy)*pp).sum()))
def output(pred,rej=None):
    known=~unknown
    if rej is None:rej=np.zeros(len(Y),bool)
    accepted=known&~rej
    return dict(known=metrics(pred,known),held_combo=metrics(pred,unseen),by_group={str(i):metrics(pred,known&(G==i)) for i in sorted(set(G))},rejection=dict(coverage=float((~rej).mean()),unknown_recall=float(rej[unknown].mean()),known_false_reject=float(rej[known].mean()),known_accepted=metrics(pred,accepted),known_unresolved_roots=int(Y[known&rej].sum()),unknown_accepted=int((unknown&~rej).sum()),assumed_known_cost=float(metrics(pred,accepted).get("cost",0)+.75*(known&rej).sum())),prediction=pred.tolist(),rejected=rej.tolist())
def novelty(A,B,W):
    sc=StandardScaler().fit(A)
    a,b,w=(sc.transform(z) for z in (A,B,W))
    def dist(z):return np.sqrt(((z[:,None]-a[None])**2).mean(2)).min(1)
    threshold=float(np.max(dist(b))) # CAL known max, not a distribution-free guarantee
    return dist(w)>threshold,threshold
def temperature(p,labels):
    logits=logit(np.clip(p,1e-6,1-1e-6))
    def loss(t):
        q=expit(logits/t)
        return -np.mean(labels*np.log(np.maximum(q,1e-12))+(1-labels)*np.log(np.maximum(1-q,1e-12)))
    a=minimize_scalar(loss,bounds=(.25,8),method="bounded")
    return float(a.x) if a.fun<loss(1) else 1.
# Coarse observable nodes (scaled): prepulse tracking, pressure, dose tracking, MP command.
def nodes(rec):
    x=rec["x"]
    return np.c_[x[:,0]-x[:,1],x[:,6],x[:,4]-x[:,5],x[:,3]]
def node_events(rec):
    x=nodes(rec);pre=x[:76];center=np.median(pre,axis=0);sd=np.maximum(np.std(pre,axis=0),[.015,.02,.025,.02])
    # require two consecutive 0.5 s block excursions; earliest detected block.
    z=np.array([np.abs(np.mean(a,axis=0)-center)/sd for a in np.array_split(x[76:],16)])
    first=np.full(4,99)
    for j in range(4):
        idx=np.flatnonzero((z[:-1,j]>3)&(z[1:,j]>3))
        if len(idx):first[j]=idx[0]
    return first,z.max(0)
# Static graph score, early ordering, and source-normal AR residual baseline.
# thresholds for individual scores fit only to TRAIN normal; calibration data not used for labels.
normal=[r for r in T if not r["meta"]["roots"]]
def graph_score(rec,kind):
    first,z=node_events(rec)
    if kind=="earliest":
        # Detect no more than two earliest local symptoms; if no root-local signal, abstain.
        score=np.where(first[:3]<99,16-first[:3],0.)
    else:score=z[:3]
    return score
results={};preds={}
for mode in ("earliest","static_graph"):
    A=np.array([graph_score(r,mode) for r in normal]);B=np.array([graph_score(r,mode) for r in V])
    pred=(B>np.max(A,axis=0)).astype(int)
    if mode=="earliest":
        for i,row in enumerate(pred):
            if row.sum()>2:row[np.argmin(B[i])]=0
    results[mode]=output(pred);preds[mode]=pred
# multivariate lag-1 normal model, residuals instead of claiming full DBN.
AR_X=np.concatenate([nodes(r)[:-1] for r in normal]);AR_Y=np.concatenate([nodes(r)[1:] for r in normal])
def fit_ar(rr):
    nn=[r for r in rr if not r["meta"]["roots"]]
    ax=np.concatenate([nodes(r)[:-1] for r in nn]);ay=np.concatenate([nodes(r)[1:] for r in nn])
    return make_pipeline(StandardScaler(),Ridge(alpha=1.)).fit(ax,ay)
ar=fit_ar(T)
def arfeat(r,ar=ar):
    x=nodes(r); d=x[1:]-ar.predict(x[:-1])
    return np.r_[np.mean(d[76:],axis=0),np.std(d[76:],axis=0),np.max(np.abs(d[76:]),axis=0)]
# All learned models use fixed common candidate budget; no DEV tuning.
for name,fn in [
    ("raw_static",lambda r:feature(r,False,False)),("raw_temporal",lambda r:feature(r,False,True)),
    ("topology_static",lambda r:feature(r,True,False)),("topology_temporal",lambda r:feature(r,True,True)),
    ("ar_residual",arfeat)]:
    start=time.perf_counter()
    A,B,W=(np.array([fn(r) for r in z]) for z in (T,C,V))
    ks=("lr0.1","lr1.0","rf5","rfNone"); scores=[]
    for k in ks:
        oof=np.zeros_like(y)
        for a,b in cv:
            if name=="ar_residual":
                fold_ar=fit_ar([T[i] for i in a]);fa=np.array([arfeat(T[i],fold_ar) for i in a]);fb=np.array([arfeat(T[i],fold_ar) for i in b])
            else:fa,fb=A[a],A[b]
            oof[b]=(proba(fit(k,fa,y[a]),fb)>=.5)
        scores.append(float(f1_score(y,oof,average="macro",zero_division=0)))
    k=ks[int(np.argmax(scores))];m=fit(k,A,y);p,q=proba(m,B),proba(m,W)
    t=temperature(p,c);qq=expit(logit(np.clip(q,1e-6,1-1e-6))/t)
    rejected,threshold=novelty(A,B,W)
    pred=(q>=.5).astype(int);risk=(qq>=1/6).astype(int)
    results[name]=dict(selected=k,source_cv=dict(zip(ks,scores)),temperature=t,novelty_threshold=threshold,seconds=time.perf_counter()-start,probabilities=q.tolist(),calibrated_probabilities=qq.tolist(),threshold_half=output(pred),risk=output(risk),risk_novelty=output(risk,rejected))
    preds[name]=pred
# Paired intervention reference restricted to coarse observable segments.
# Both endpoints must show >= prespecified effect above engineering floors.
# This is an interventional endpoint-effect reference, not edge causality proof.
lookup={(r["meta"]["group"],frozenset(r["meta"]["roots"])):r for r in V}
floor=np.array([.03,.05,.05,.04])
refs=[];pathrows=[]
for i,r in enumerate(V):
    roots=set(r["meta"]["roots"]); group=r["meta"]["group"]
    target=set(); ref_nodes={}
    for root in roots:
        other=lookup[(group,frozenset(roots-{root}))]
        a,b=nodes(r)[300:],nodes(other)[300:]
        change=np.abs(np.mean(a-b,axis=0))>=floor
        ref_nodes[root]=change.tolist()
        for j in TEMPLATES[root]:
            u,v=EDGES[j]
            if change[NODES.index(u)] and change[NODES.index(v)]:target.add(j)
    refs.append(sorted(target))
    first,z=node_events(r)
    for name,p in preds.items():
        pr=set()
        for j,root in enumerate(ROOTS[:3]):
            if p[i,j]:
                for k in TEMPLATES[root]:
                    u,v=map(NODES.index,EDGES[k])
                    if name not in ("earliest","raw_temporal","topology_temporal") or (first[u]<99 and first[v]<99 and first[u]<=first[v]+1):pr.add(k)
        pathrows.append(dict(id=r["meta"]["id"],method=name,reference=sorted(target),predicted=sorted(pr),tp=len(pr&target),fp=len(pr-target),fn=len(target-pr),jaccard=len(pr&target)/len(pr|target) if pr|target else 1.))
path={}
for name in preds:
    rr=[r for r in pathrows if r["method"]==name];tp=sum(r["tp"] for r in rr);fp=sum(r["fp"] for r in rr);fn=sum(r["fn"] for r in rr)
    path[name]=dict(tp=tp,fp=fp,fn=fn,precision=tp/max(tp+fp,1),recall=tp/max(tp+fn,1),jaccard=float(np.mean([r["jaccard"] for r in rr])))
report=dict(scope="exploratory simulation; known root set metrics exclude unknown cases; unknown rejection separately; path endpoint-effect proxy, no edge causal proof",groups=groups,counts={r:len(subset(r)) for r in ("train","cal","val")},file_hash_count=len(hashes),prefix_count=len(prefixes),samples=111*600,channels=CHANNELS[:7],excluded_channels={"MEAS_DROP_DIAM":"future-stamped/unavailable in some pre-windows; globally excluded before any classification outcome"},validation=[r["meta"] for r in V],validation_labels=Y.tolist(),unknown=unknown.tolist(),held_combo=unseen.tolist(),results=results,path_metrics=path,path_rows=pathrows,path_reference_count=sum(map(len,refs)),quality_policy="no fault bits/quality indicators; timestamp freshness only; own pre/last-valid imputation; missing fractions as observation availability")
(O/"results.json").write_text(json.dumps(report,indent=2,allow_nan=False));print(json.dumps({"counts":report["counts"],"path_reference_count":report["path_reference_count"],"metrics":{k:v.get("threshold_half",v)["known"] for k,v in results.items()}},indent=2))
