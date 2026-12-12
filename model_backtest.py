"""Independent, retrospective model-selection audit; NEVER changes operational model weights.
Previous Runs fields are fixed offsets for each valid time, not a single issued daily run.
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import json
import time
import numpy as np
import pandas as pd
import requests
from engine import MODELS, VARIABLES, LEADS, LIMITS, LAT, LON, ELEV, TZ, hourly_frame, quality_control, scores
from collect import write_json, read_json
from research_cache import ROOT, cached_station_history, read_frame, save_frame

CANDIDATES = {
    "ukmo_global_deterministic_10km":("UK Met Office Global","UKMO"),
    "jma_gsm":("JMA GSM","JMA"),
    "cma_grapes_global":("CMA GRAPES","CMA"),
    "meteofrance_arpege_world":("ARPEGE Global","MF"),
}
ALL_MODELS = {**MODELS,**CANDIDATES}
BASE = list(MODELS)
START = pd.Timestamp("2026-04-17",tz="UTC")
URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
DAY = pd.Timedelta(days=1)
HOUR = pd.Timedelta(hours=1)


def query(model,start,end,fields):
    params = {"latitude":LAT,"longitude":LON,"elevation":ELEV,"models":model,
              "start_date":str(start.date()),"end_date":str(end.date()),"timezone":"GMT",
              "hourly":",".join(fields),"wind_speed_unit":"kmh","precipitation_unit":"mm",
              "temperature_unit":"celsius"}
    for attempt in range(2):
        try:
            r = requests.get(URL,params=params,timeout=(8,35),headers={"User-Agent":"AjuricabaWeatherPRO/backtest-research"})
            r.raise_for_status()
            data = r.json()
            if isinstance(data,list):
                if len(data)!=1:
                    raise ValueError("Resposta inesperada")
                data=data[0]
            return hourly_frame(data,model,fields)
        except requests.RequestException as e:
            status=e.response.status_code if e.response is not None else None
            if attempt or status in (400,401,403,404,429):
                raise
            time.sleep(2)
    raise RuntimeError("Sem resposta")


def batch(model,start,end):
    fields=[f"{v}_previous_day{lead}" for v in VARIABLES for lead in LEADS]
    try:
        return query(model,start,end,fields),[]
    except requests.HTTPError as e:
        if e.response is None or e.response.status_code!=400:
            raise
    parts,errors=[],[]
    for v in VARIABLES:
        cols=[f"{v}_previous_day{lead}" for lead in LEADS]
        try:
            parts.append(query(model,start,end,cols))
        except Exception as e:
            errors.append(f"{v}: {str(e)[:220]}")
            if isinstance(e,requests.HTTPError) and e.response is not None and e.response.status_code in (401,403,429):
                break
    return (pd.concat(parts,axis=1) if parts else pd.DataFrame()),errors


def cached_batch(model,start,end):
    directory=ROOT/"archive"/model
    key=f"{start.date()}_{end.date()}"
    path=directory/(key+".csv.gz")
    meta_path=directory/(key+".json")
    old=read_frame(path)
    meta=read_json(meta_path)
    if not old.empty and meta.get("complete") is True:
        return old,[],True
    try:
        df,errors=batch(model,start,end)
        if not df.empty and df.notna().any().any():
            merged=df.combine_first(old).sort_index()
            save_frame(path,merged)
            write_json(meta_path,{"complete":not errors,"fetched_utc":pd.Timestamp.now(tz="UTC").isoformat()})
            return merged,errors,False
        if not old.empty:
            return old,errors+["Sem dados novos; cache preservado"],True
        return df,errors,False
    except Exception as e:
        if not old.empty:
            return old,["Cache preservado: "+str(e)[:260]],True
        raise


def load_archive(obs):
    parts={m:[] for m in ALL_MODELS}
    diag=[]
    begin,last=obs.index.min().floor("D"),obs.index.max().floor("D")
    cur=begin
    while cur<=last:
        stop=min(cur+pd.Timedelta(days=20),last)
        record={"start":str(cur.date()),"end":str(stop.date()),"models":{}}
        with ThreadPoolExecutor(max_workers=3) as ex:
            jobs={ex.submit(cached_batch,m,cur,stop):m for m in ALL_MODELS}
            for job in as_completed(jobs):
                m=jobs[job]
                try:
                    df,errors,cached=job.result()
                    if not df.empty and df.notna().any().any():
                        parts[m].append(df)
                    record["models"][m]={"valid":int(df.notna().sum().sum()),"errors":errors,"cache":cached}
                except Exception as e:
                    record["models"][m]={"valid":0,"errors":[str(e)[:300]]}
        diag.append(record)
        print(json.dumps(record,ensure_ascii=False),flush=True)
        # Honor free API limits. Do not repeatedly hit an exhausted quota.
        if any("429" in " ".join(x["errors"]) for x in record["models"].values()):
            break
        cur=stop+DAY
    archive={m:pd.concat(p).sort_index().loc[lambda x:~x.index.duplicated(keep="last")]
             for m,p in parts.items() if p}
    return archive,diag


def family_frame(x,models):
    groups=sorted({ALL_MODELS[m][1] for m in models})
    return pd.DataFrame({f:x[[m for m in models if ALL_MODELS[m][1]==f]].mean(axis=1)
                         for f in groups},index=x.index)


def consensus(x,models,method="mean"):
    f=family_frame(x,models)
    pred=f.median(axis=1) if method=="median" else f.mean(axis=1)
    return pred.where(f.notna().sum(axis=1)>=2)


def rain_days(z):
    """Require exactly 24 complete hourly accumulations per local day.
    Fixed-lead time series aggregation, not a claim about a single model run.
    """
    if z.empty:
        return z
    date=(z.index.tz_convert(TZ)-HOUR).normalize()
    sums=z.groupby(date).sum(min_count=24)
    counts=z.groupby(date).count()
    return sums.where(counts.eq(24)).dropna()


def event_metrics(y,p,threshold):
    hit=int(((y>=threshold)&(p>=threshold)).sum())
    miss=int(((y>=threshold)&(p<threshold)).sum())
    false=int(((y<threshold)&(p>=threshold)).sum())
    return {"events":hit+miss,"hits":hit,"misses":miss,"false_alarms":false,
            "CSI":hit/(hit+miss+false) if hit+miss+false else None,
            "recall":hit/(hit+miss) if hit+miss else None}


def error_metrics(z,v,daily=False):
    if z.empty:
        return {"n":0}
    if not daily:
        return scores(z.y,z.p,v)
    d=z.p-z.y
    return {"n":int(len(z)),"MAE":float(d.abs().mean()),"RMSE":float(np.sqrt((d*d).mean())),
            "bias":float(d.mean()),"events":{str(k):event_metrics(z.y,z.p,k) for k in (1,10,25,50)}}


def pair_data(y,ref,p):
    return pd.concat([y.rename("y"),ref.rename("ref"),p.rename("p")],axis=1).dropna()


def bootstrap_ci(z):
    """Resample non-overlapping calendar-week blocks, not individual correlated hours."""
    if z.empty:
        return None
    delta=(z.p-z.y).abs()-(z.ref-z.y).abs()
    local=delta.index.tz_convert(TZ)
    weeks=(local.normalize()-pd.to_timedelta(local.weekday,unit="D")).date
    blocks=delta.groupby(weeks).agg(["sum","count"])
    if len(blocks)<6:
        return None
    rng=np.random.default_rng(843)
    ids=rng.integers(0,len(blocks),size=(1500,len(blocks)))
    means=blocks["sum"].to_numpy()[ids].sum(axis=1)/blocks["count"].to_numpy()[ids].sum(axis=1)
    return [float(x) for x in np.quantile(means,[.025,.975])]


def pair_metrics(z,v):
    def compare(q,daily=False):
        b=error_metrics(q[["y","ref"]].rename(columns={"ref":"p"}),v,daily)
        c=error_metrics(q[["y","p"]],v,daily)
        n=len(q)
        base=b.get("MAE")
        return {"n":n,"days":int(q.index.tz_convert(TZ).normalize().nunique()),
                "baseline":b,"candidate":c,
                "improvement_pct":float(100*(base-c["MAE"])/base) if base is not None and base>0 else None,
                "delta_mae_ci95":bootstrap_ci(q)}
    out={"hourly":compare(z)}
    if v=="precipitation":
        out["daily"]=compare(rain_days(z),True)
    return out


def periods(y):
    # Variable-specific split: do not discard wind because the station stopped reporting it earlier.
    if y.empty or y.index.max()-y.index.min()<pd.Timedelta(days=60):
        return None
    cut=(y.index.min()+(y.index.max()-y.index.min())*.60).floor("D")
    return cut,cut+pd.Timedelta(days=7)


def matched_group(x):
    # Coverage-based only, never rank models on different valid hours.
    cols=[m for m in ALL_MODELS if m in x and x[m].notna().sum()>=120]
    while len(cols)>=2:
        z=x[["y"]+cols].dropna()
        if len(z)>=200 and z.index.normalize().nunique()>=10 and len(z)>=.4*len(x):
            return cols,z
        # Remove the model with the least coverage; deterministic tie break.
        cols.remove(min(cols,key=lambda m:(int(x[m].notna().sum()),m)))
    return [],x.iloc[:0]


def summarize_group(x,v):
    cols,z=matched_group(x)
    if not cols:
        return {"models":[],"n":0,"scores":{}}
    ranked={m:error_metrics(z[["y",m]].rename(columns={m:"p"}),v) for m in cols}
    return {"models":cols,"n":int(len(z)),"days":int(z.index.normalize().nunique()),
            "coverage":float(len(z)/len(x)),"scores":ranked}


def audit(archive,obs):
    obs=quality_control(obs)
    result={"method":"fixed-lead model-selection-v1","station":"B843","models":ALL_MODELS,
            "operational_models":BASE,"candidate_models":list(CANDIDATES),"groups":{},
            "notice":"Exploratory retrospective comparisons. No automatic activation/removal. Previous Runs offsets are not exact issue-time snapshots."}
    for v in VARIABLES:
        y=obs[v].dropna()
        split=periods(y)
        if split is None:
            continue
        cut,test_start=split
        for lead in LEADS:
            field=f"{v}_previous_day{lead}"
            lo,hi=LIMITS[v]
            x=pd.DataFrame(index=y.index)
            for m in ALL_MODELS:
                if m in archive and field in archive[m]:
                    q=archive[m][field]
                    x[m]=q.where(q.between(lo,hi)).reindex(y.index)
                else:
                    x[m]=np.nan
            x["y"]=y
            va=x.loc[x.index<=cut]
            te=x.loc[x.index>=test_start]
            cov={m:{"validation":int(va[m].notna().sum()),"test":int(te[m].notna().sum())} for m in ALL_MODELS}
            g={"validation_end":cut.isoformat(),"test_start":test_start.isoformat(),"test_end":y.index.max().isoformat(),
               "observed_validation":len(va),"observed_test":len(te),"coverage":cov,
               "common_ranking":summarize_group(te,v),"contrasts":{}}
            base=consensus(x,BASE)
            candidates={}
            for m in BASE:
                # Remove one model only on hours where it actually contributes.
                candidates["remove:"+m]=consensus(x,[k for k in BASE if k!=m]).where(x[m].notna())
            for m in CANDIDATES:
                candidates["add:"+m]=consensus(x,BASE+[m]).where(x[m].notna())
            candidates["median"]=consensus(x,BASE,"median")
            for name,p in candidates.items():
                z=pair_data(y,base,p)
                val=pair_metrics(z.loc[z.index<=cut],v)
                test=pair_metrics(z.loc[z.index>=test_start],v)
                primary="daily" if v=="precipitation" else "hourly"
                a,b=val[primary],test[primary]
                ci=b["delta_mae_ci95"]
                gain=a["improvement_pct"]; gain_test=b["improvement_pct"]
                enough=(a["n"]>=20 and b["n"]>=20 if primary=="daily" else a["n"]>=300 and b["n"]>=300)
                enough=enough and a["days"]>=20 and b["days"]>=20 and ci is not None
                consistent=bool(enough and gain is not None and gain_test is not None and gain>=2 and gain_test>=2 and ci[1]<0)
                if v=="precipitation" and consistent:
                    # No apparent loss in hourly event detection or daily >=25mm recall.
                    hv=test["hourly"]; c0=hv["baseline"].get("CSI"); c1=hv["candidate"].get("CSI")
                    e0=b["baseline"]["events"]["25"]; e1=b["candidate"]["events"]["25"]
                    consistent=bool(c0 is not None and c1 is not None and c1>=c0 and e0["events"]>=5
                                    and e1["recall"]>=e0["recall"])
                g["contrasts"][name]={"validation":val,"test":test,"primary":primary,
                    "signal":"Benefício retrospectivo; confirmar prospectivamente" if consistent else "Inconclusivo ou sem benefício consistente"}
            result["groups"][f"{lead}:{v}"]=g
    return result


def main():
    now=pd.Timestamp.now(tz="UTC")
    end=now.floor("D")-HOUR
    obs,issues,sources=cached_station_history(START,end)
    meta={"generated_utc":now.isoformat(),"station":"B843","observation_sources":sources,"observation_issues":issues,
          "observation_rows":int(len(obs)),"observations":{v:int(obs[v].notna().sum()) for v in VARIABLES}}
    if obs.empty:
        write_json("data/model_backtest_diagnostics.json",{**meta,"state":"Sem observações; nenhum ranking novo"})
        return
    archive,diag=load_archive(obs)
    meta["archive_batches"]=diag
    report=audit(archive,obs)
    report.update(meta)
    write_json("data/model_backtest_diagnostics.json",{**meta,"state":"Concluído" if archive else "Sem histórico dos modelos"})
    if archive and any(g["common_ranking"]["n"] for g in report["groups"].values()):
        # Preserve previous valid report if upstream sources fail entirely.
        write_json("data/model_backtest.json",report)
    print("Completed model-selection audit:",len(report["groups"]),"groups;",len(archive),"models")


if __name__=="__main__":
    main()
