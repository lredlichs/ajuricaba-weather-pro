"""Forward-only shadow forecast trial. Does not modify engine.MODELS or production.
Archive real-time API responses, with the time they were retrieved (not model run time).
"""
from __future__ import annotations
import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import numpy as np
import pandas as pd
from engine import MODELS, VARIABLES, LEADS, TZ, fetch_model, quality_control
from collect import read_json, write_json
from model_backtest import consensus, pair_metrics
from research_cache import cached_station_history
from engine import fetch_inmet
from station_live import read_observations

DATA = Path("data")
ARCHIVE = DATA/"prospective"
HOUR = pd.Timedelta(hours=1)
DAY = pd.Timedelta(days=1)
UK = "ukmo_global_deterministic_10km"
JP = "jma_gsm"
GEM = "cmc_gem_gdps"
BASE = list(MODELS)
TRIAL = BASE+[UK,JP]
FIELDS = list(VARIABLES)
VERSION = 1
# Prespecified contrasts. Rain is exploratory only; no change to operational weights.
PLANS = {
    "temperature_2m":[("add_ukmo",[1])],
    "relative_humidity_2m":[("add_ukmo",[1])],
    "wind_speed_10m":[("add_jma",list(LEADS)),("remove_gem",[1]),("add_jma_remove_gem",[1])],
    "wind_gusts_10m":[("add_ukmo",[1,3,5])],
    "precipitation":[("add_ukmo",list(LEADS)),("add_jma",list(LEADS)),("median",list(LEADS))],
}
LABELS = {"add_ukmo":"Adicionar UKMO","add_jma":"Adicionar JMA","remove_gem":"Retirar GEM",
          "add_jma_remove_gem":"Adicionar JMA e retirar GEM","median":"Mediana por família"}


def capture(data,issued,started=None,errors=None):
    # Precipitation and gusts can describe the preceding hour. Only wholly future hours.
    index=pd.date_range(issued.ceil("h")+HOUR,periods=174,freq="h",name="time")
    rows={}
    for m,df in data.items():
        if m not in TRIAL:
            continue
        x=quality_control(df).reindex(index)
        if x.notna().any().any():
            rows[m]=json.loads(x.to_json(orient="values",double_precision=5))
    return {"schema":VERSION,"station":"B843","issued_utc":issued.isoformat(),
            "started_utc":(started if started is not None else issued).isoformat(),
            "run_id":os.getenv("GITHUB_RUN_ID"),"code_sha":os.getenv("GITHUB_SHA"),
            "fields":FIELDS,"times":[t.isoformat() for t in index],"models":rows,"errors":errors or {}}


def collect_snapshot():
    started=pd.Timestamp.now(tz="UTC")
    data,errors={},{}
    with ThreadPoolExecutor(max_workers=3) as ex:
        jobs={ex.submit(fetch_model,m):m for m in TRIAL}
        for job in as_completed(jobs):
            m=jobs[job]
            try:
                df,warnings=job.result()
                if not df.empty and df.notna().any().any():
                    data[m]=df
                else:
                    errors[m]="Sem valores válidos"
                if warnings:
                    errors[m]="; ".join(warnings)[:500]
            except Exception as e:
                errors[m]=str(e)[:500]
    issued=pd.Timestamp.now(tz="UTC")
    snapshot=capture(data,issued,started,errors)
    name=issued.strftime("%Y%m%dT%H%M%S%fZ")+".json"
    if snapshot["models"]:
        path=ARCHIVE/name
        if path.exists():
            raise RuntimeError("Não sobrescrever uma previsão arquivada")
        # Compact JSON, immutable by this collector after its creation.
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("x",encoding="utf-8") as f:
            json.dump(snapshot,f,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    status={"generated_utc":issued.isoformat(),"models":list(snapshot["models"]),"errors":errors,
            "coverage":{m:{v:int(sum(row[j] is not None for row in rows)) for j,v in enumerate(FIELDS)} for m,rows in snapshot["models"].items()},
            "state":"Previsão arquivada" if snapshot["models"] else "Sem previsão futura válida",
            "snapshot":name if snapshot["models"] else None,"snapshot_count":len(list(ARCHIVE.glob("*.json")))}
    write_json(DATA/"prospective_status.json",status)
    print(json.dumps(status,ensure_ascii=False),flush=True)


def read_snapshots():
    out=[]
    for path in sorted(ARCHIVE.glob("*.json")):
        d=read_json(path)
        if d.get("schema")!=VERSION or d.get("station")!="B843" or d.get("fields")!=FIELDS:
            continue
        try:
            issued=pd.Timestamp(d["issued_utc"]).tz_convert("UTC")
            idx=pd.DatetimeIndex(pd.to_datetime(d["times"],utc=True),name="time")
            if not len(idx) or not idx.is_unique or not idx.is_monotonic_increasing or (idx<issued+HOUR).any():
                continue
            frames={m:quality_control(pd.DataFrame(rows,index=idx,columns=FIELDS))
                    for m,rows in d["models"].items() if m in TRIAL}
            if frames:
                out.append((issued,idx,frames))
        except (KeyError,ValueError,TypeError):
            continue
    return out


def alternatives(x,name):
    if name=="add_ukmo":
        return consensus(x,BASE+[UK]).where(x[UK].notna())
    if name=="add_jma":
        return consensus(x,BASE+[JP]).where(x[JP].notna())
    if name=="remove_gem":
        return consensus(x,[m for m in BASE if m!=GEM]).where(x[GEM].notna())
    if name=="add_jma_remove_gem":
        return consensus(x,[m for m in BASE if m!=GEM]+[JP]).where(x[JP].notna()&x[GEM].notna())
    if name=="median":
        return consensus(x,BASE,"median")
    raise ValueError("Unknown experimental strategy")


def prediction_frames(snapshot):
    issued,idx,frames=snapshot
    out={}
    for v,plans in PLANS.items():
        x=pd.DataFrame({m:df[v] for m,df in frames.items()},index=idx).reindex(columns=TRIAL)
        z=pd.DataFrame({"ref":consensus(x,BASE)},index=idx)
        for name,_ in plans:
            z[name]=alternatives(x,name)
        out[v]=z
    return out


def hourly_choices(snapshots,cutoff):
    """Closest archived issuance to target lead, selected before looking at missing values/errors.
    One snapshot per valid hour and nominal lead. ±3h, not exact NWP initialization lead.
    """
    selected={}
    for i,(issued,idx,_) in enumerate(snapshots):
        hours=(idx-issued)/HOUR
        for lead in LEADS:
            mask=(abs(hours-lead*24)<=3)&(idx<=cutoff)
            for t,h in zip(idx[mask],hours[mask]):
                key=(lead,t)
                rank=(abs(float(h)-lead*24),issued)
                if key not in selected or rank<selected[key][0]:
                    selected[key]=(rank,i)
    return {k:v[1] for k,v in selected.items()}


def daily_choices(snapshots,cutoff):
    """One issuance for each complete local day; lead is from retrieval to midnight
    at END of the day. Select by time only, ±3h. All 24 hours from that SAME snapshot.
    """
    selected={}
    for i,(issued,idx,_) in enumerate(snapshots):
        local=(idx.tz_convert(TZ)-HOUR).normalize()
        for day in local.unique():
            ends=pd.date_range(day+HOUR,periods=24,freq="h").tz_convert("UTC")
            if ends[-1]>cutoff or day.tz_convert("UTC")<issued or not ends.isin(idx).all():
                continue
            hours=(ends[-1]-issued)/HOUR
            for lead in LEADS:
                if abs(hours-lead*24)>3:
                    continue
                key=(lead,day)
                rank=(abs(float(hours)-lead*24),issued)
                if key not in selected or rank<selected[key][0]:
                    selected[key]=(rank,i,ends)
    return {k:(v[1],v[2]) for k,v in selected.items()}


def evaluate(snapshots,obs,now):
    # Exclude very recent observations to allow delayed reporting and avoid partial hours.
    cutoff=now.floor("h")-24*HOUR
    obs=quality_control(obs).loc[:cutoff]
    hourly=hourly_choices(snapshots,cutoff)
    daily=daily_choices(snapshots,cutoff)
    frames=[prediction_frames(s) for s in snapshots]
    report={"schema":VERSION,"generated_utc":now.isoformat(),"station":"B843",
            "snapshot_count":len(snapshots),"lead_window_hours":3,"daily_lead_reference":"end_of_local_day",
            "first_issue":min(s[0] for s in snapshots).isoformat() if snapshots else None,
            "last_issue":max(s[0] for s in snapshots).isoformat() if snapshots else None,
            "observation_last":obs.dropna(how="all").index.max().isoformat() if not obs.dropna(how="all").empty else None,
            "groups":[],"notice":"Shadow trial only. Baseline is raw consensus of available original families, not the calibrated panel. No automatic promotion."}
    for v,plans in PLANS.items():
        for name,leads in plans:
            for lead in leads:
                records=[]
                keys=sorted((t,i) for (d,t),i in hourly.items() if d==lead)
                for t,i in keys:
                    row=frames[i][v].loc[t]
                    records.append((t,obs[v].get(t,np.nan),row["ref"],row[name]))
                h=pd.DataFrame(records,columns=["time","y","ref","p"]).set_index("time")
                h.index=pd.DatetimeIndex(pd.to_datetime(h.index,utc=True),name="time")
                paired=h.dropna()
                metrics=pair_metrics(paired,v)["hourly"]
                metric=metrics
                eligible=len(h)
                kind="hourly"
                if v=="precipitation":
                    # Daily rain totals are never assembled from different issue times.
                    rec=[]
                    for (d,day),(i,ends) in sorted(daily.items()):
                        if d!=lead:
                            continue
                        x=frames[i][v].reindex(ends)
                        y=obs[v].reindex(ends)
                        rec.append((day.tz_convert("UTC"),y.sum(min_count=24),
                                    x["ref"].sum(min_count=24),x[name].sum(min_count=24)))
                    dd=pd.DataFrame(rec,columns=["time","y","ref","p"]).set_index("time")
                    dd.index=pd.DatetimeIndex(pd.to_datetime(dd.index,utc=True),name="time")
                    # Use same daily scoring and weekly blocks as the historical audit.
                    from model_backtest import error_metrics, bootstrap_ci
                    z=dd.dropna()
                    b=error_metrics(z[["y","ref"]].rename(columns={"ref":"p"}),v,True)
                    c=error_metrics(z[["y","p"]],v,True)
                    base=b.get("MAE")
                    metric={"n":len(z),"days":len(z),"baseline":b,"candidate":c,
                            "improvement_pct":100*(base-c["MAE"])/base if base is not None and base>0 else None,
                            "delta_mae_ci95":bootstrap_ci(z)}
                    kind="daily"
                    eligible=len(dd)
                ci=metric.get("delta_mae_ci95")
                gain=metric.get("improvement_pct")
                # Screening only: six distinct weekly blocks, coverage, minimum samples.
                n=metric["n"]
                sufficient=(n>=30 if kind=="daily" else n>=500 and metric["days"]>=30)
                sufficient=bool(sufficient and eligible>0 and n/eligible>=.50 and ci is not None)
                signal="Amostra insuficiente"
                if sufficient:
                    signal="Ganho em acompanhamento" if gain is not None and gain>=2 and ci[1]<0 else "Sem ganho consistente"
                    if kind=="daily":
                        b=metric["baseline"]["events"]["25"];c=metric["candidate"]["events"]["25"]
                        if b["events"]<5:
                            signal="Poucos eventos de chuva forte"
                        elif c["recall"]<b["recall"]:
                            signal="Piora na detecção de chuva forte"
                report["groups"].append({"variable":v,"strategy":name,"label":LABELS[name],
                    "lead_days":lead,"kind":kind,"eligible":eligible,"matched":n,
                    "metrics":metric,"hourly_metrics":metrics,"signal":signal})
    return report


def run_evaluation():
    now=pd.Timestamp.now(tz="UTC")
    snapshots=read_snapshots()
    empty=pd.DataFrame(index=pd.DatetimeIndex([],tz="UTC",name="time"))
    obs,issues,sources=empty,[],[]
    if snapshots:
        begin=min(s[1][0] for s in snapshots).floor("D")
        end=now.floor("h")-24*HOUR
        if begin<=end:
            # For research stability use official ZIP; attempt recent API if the archive lags.
            obs,issues,sources=cached_station_history(begin,end)
            hourly_archive=read_observations(begin,end)
            if not hourly_archive.empty:
                obs=quality_control(hourly_archive.combine_first(obs)).loc[begin:end]
                sources.append("Arquivo de observações horárias INMET B843")
            recent_start=max(begin,obs.index.max()+HOUR) if not obs.empty else begin
            if recent_start<=end and end-recent_start>=DAY:
                recent,errors=fetch_inmet(str(recent_start.date()),str(end.date()))
                issues.extend(errors)
                if not recent.dropna(how="all").empty:
                    obs=quality_control(obs.combine_first(recent)).loc[begin:end]
                    sources.append("API INMET B843 (complemento recente)")
    report=evaluate(snapshots,obs,now)
    report["observation_sources"]=sources
    report["observation_issues"]=issues
    write_json(DATA/"prospective_report.json",report)
    print("Shadow trial:",len(snapshots),"snapshots;",len(obs),"observations;",sum(g["matched"] for g in report["groups"]),"paired scores (across contrasts)")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--evaluate",action="store_true")
    if parser.parse_args().evaluate:
        run_evaluation()
    else:
        collect_snapshot()
