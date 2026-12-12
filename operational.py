"""Seven-model operational policy, isolated from five-model historical calibration.
The UKMO/JMA additions are provisional, chosen on retrospective evidence only.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import numpy as np
import pandas as pd
from engine import (MODELS as BASE_MODELS, VARIABLES, LIMITS, LEADS,
                    fetch_model, forecast as base_forecast)

UKMO="ukmo_global_deterministic_10km"
JMA="jma_gsm"
MODELS={**BASE_MODELS,UKMO:("UK Met Office Global","UKMO"),JMA:("JMA GSM","JMA")}
POLICY_VERSION="v3-seven-selective"
# Reuse existing lead bands; <12h and >168h remain on the original consensus.
SPECIALISTS={
    "temperature_2m":(UKMO,(1,)),
    "relative_humidity_2m":(UKMO,(1,)),
    "wind_speed_10m":(JMA,(1,3,5,7)),
    "wind_gusts_10m":(UKMO,(1,3,5)),
}
SPECIALIST_LABELS={
    UKMO:"UKMO",JMA:"JMA",
}


def collect_operational_models():
    data,errors={},{}
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs={pool.submit(fetch_model,m):m for m in MODELS}
        for job in as_completed(jobs):
            m=jobs[job]
            try:
                df,warnings=job.result()
                if not df.empty and df.notna().any().any():
                    data[m]=df
                else:
                    errors[m]="Sem dados válidos"
                if warnings:
                    errors[m]="; ".join(warnings)
            except Exception as e:
                errors[m]=str(e)
    return data,errors


def family_frame(x):
    families=sorted({MODELS[m][1] for m in x})
    return pd.DataFrame({f:x[[m for m in x if MODELS[m][1]==f]].mean(axis=1)
                         for f in families},index=x.index)


def forecast(data,calibration=None,now=None):
    """Keep original calibration/precipitation. Add specialists on tested lead bands.
    Raw comparison matrices retain all models; min/max/count refer to eligible raw sources.
    Existing approved historical adjustment has priority over a provisional addition.
    """
    now=pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    original={m:df for m,df in data.items() if m in BASE_MODELS}
    out,matrices=base_forecast(original,calibration,now)
    for v in VARIABLES:
        raw=pd.DataFrame({m:df[v] for m,df in data.items()
                          if m in MODELS and v in df}).sort_index()
        if raw.empty:
            continue
        raw=raw.loc[raw.index>=now.ceil("h")]
        lo,hi=LIMITS[v]
        raw=raw.where(raw.ge(lo)&raw.le(hi))
        if raw.empty:
            continue
        matrices[v]=raw
        if v not in out:
            # Do not invent a consensus from a candidate alone.
            continue
        f=out[v]
        f["specialist"]=""
        plan=SPECIALISTS.get(v)
        if not plan:
            continue
        candidate,leads=plan
        if candidate not in raw:
            continue
        x=raw.reindex(f.index).reindex(columns=list(BASE_MODELS)+[candidate])
        fam=family_frame(x)
        hours=np.asarray((f.index-now).total_seconds()/3600)
        nearest=np.asarray(LEADS)[np.argmin(np.abs(hours[:,None]-np.asarray(LEADS)[None,:]*24),axis=1)]
        eligible=((hours>=12)&(hours<=168)&np.isin(nearest,leads)&
                  x[candidate].notna().to_numpy()&
                  (f["families"].to_numpy()>=2)&
                  ~f["status"].eq("Ajuste histórico").to_numpy())
        if not eligible.any():
            continue
        f.loc[eligible,"consensus"]=fam.mean(axis=1).loc[eligible]
        f.loc[eligible,"minimum"]=x.min(axis=1).loc[eligible]
        f.loc[eligible,"maximum"]=x.max(axis=1).loc[eligible]
        f.loc[eligible,"models"]=x.notna().sum(axis=1).loc[eligible]
        f.loc[eligible,"families"]=fam.notna().sum(axis=1).loc[eligible]
        f.loc[eligible,"specialist"]=candidate
        f.loc[eligible,"status"]="Consenso especializado provisório"
    return out,matrices


def specialist_usage(output):
    return {v:{m:int(f["specialist"].eq(m).sum()) for m in (UKMO,JMA)
               if "specialist" in f and f["specialist"].eq(m).any()}
            for v,f in output.items()}
