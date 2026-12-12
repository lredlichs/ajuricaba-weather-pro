"""Optional sky classification; does not change the forecast/calibration engine."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import json
import numpy as np
import pandas as pd
import requests
from engine import LAT,LON,ELEV,TZ,MODELS

def fetch_sky_model(model):
    params = {"latitude":LAT,"longitude":LON,"elevation":ELEV,
              "hourly":"cloud_cover,is_day","timezone":"GMT","forecast_days":8}
    if model != "best_match":
        params["models"] = model
    headers = {"User-Agent":"AjuricabaWeatherPRO/0.4 (non-commercial research)"}
    url = "https://api.open-meteo.com/v1/forecast"
    response = requests.get(url,params=params,timeout=(5,20),headers=headers)
    # Some models may not expose every optional variable.
    if response.status_code == 400:
        params["hourly"] = "cloud_cover"
        response = requests.get(url,params=params,timeout=(5,20),headers=headers)
    if not response.ok:
        raise RuntimeError(f"HTTP {response.status_code}: {response.text[:220]}")
    payload = response.json()
    if isinstance(payload,list):
        if len(payload) != 1:
            raise ValueError("Resposta inesperada para um único modelo")
        payload = payload[0]
    h = payload["hourly"]
    idx = pd.DatetimeIndex(pd.to_datetime(h["time"],utc=True)).tz_convert(TZ)
    idx.name = "Horário"
    out = pd.DataFrame(index=idx)
    for field,lo,hi in [("cloud_cover",0,100),("is_day",0,1)]:
        values = h.get(field,h.get(f"{field}_{model}"))
        if values is not None and len(values) == len(idx):
            v = pd.to_numeric(pd.Series(values,index=idx),errors="coerce")
            out[field] = v.where(v.between(lo,hi))
        else:
            out[field] = np.nan
    if not out["cloud_cover"].notna().any():
        raise ValueError("Modelo sem nebulosidade válida")
    return out.loc[~out.index.duplicated(keep="last")].sort_index()


def astronomical_daylight(idx):
    """Approximate solar elevation using UTC time and solar declination.
    Fallback for icons only; not a sunrise/sunset forecast.
    """
    utc = idx.tz_convert("UTC")
    hour = np.asarray(utc.hour + utc.minute/60,dtype=float)
    gamma = 2*np.pi/365*(np.asarray(utc.dayofyear,dtype=float)-1+(hour-12)/24)
    equation = 229.18*(.000075+.001868*np.cos(gamma)-.032077*np.sin(gamma)
                      -.014615*np.cos(2*gamma)-.040849*np.sin(2*gamma))
    decl = (.006918-.399912*np.cos(gamma)+.070257*np.sin(gamma)
            -.006758*np.cos(2*gamma)+.000907*np.sin(2*gamma)
            -.002697*np.cos(3*gamma)+.00148*np.sin(3*gamma))
    ha = np.deg2rad((hour*60+equation+4*LON)/4-180)
    lat = np.deg2rad(LAT)
    cosz = np.sin(lat)*np.sin(decl)+np.cos(lat)*np.cos(decl)*np.cos(ha)
    return pd.Series((cosz>=np.cos(np.deg2rad(90.833))).astype(float),index=idx)



def collect_sky():
    candidates = ["ecmwf_ifs","ncep_gfs_global","icon_global","cmc_gem_gdps"]
    data,errors = {},{}
    with ThreadPoolExecutor(max_workers=4) as executor:
        tasks = {executor.submit(fetch_sky_model,m):m for m in candidates}
        for task in as_completed(tasks):
            m = tasks[task]
            try:
                data[m] = task.result()
            except Exception as e:
                errors[m] = str(e)[:300]
    cloud = pd.DataFrame({m:d["cloud_cover"] for m,d in data.items()})
    # Reindex to the union of available source times, including missing hours.
    idx = cloud.index if len(cloud) else pd.DatetimeIndex([],tz=TZ,name="Horário")
    out = pd.DataFrame(index=idx)
    count = cloud.notna().sum(axis=1)
    out["families"] = count
    out["cloud_cover"] = cloud.mean(axis=1).where(count>=2)
    out["source"] = np.where(count>=2,"Consenso multimodelos","")
    # Explicitly identified fallback, not counted as an independent model vote.
    fallback_used = False
    if out.empty or out["cloud_cover"].isna().any() or len(out)<168:
        try:
            best = fetch_sky_model("best_match")
            out = out.reindex(out.index.union(best.index))
            fill = out["cloud_cover"].isna() & best["cloud_cover"].reindex(out.index).notna()
            out.loc[fill,"cloud_cover"] = best["cloud_cover"].reindex(out.index).loc[fill]
            out.loc[fill,"source"] = "Open-Meteo Best Match"
            fallback_used = bool(fill.any())
        except Exception as e:
            errors["best_match"] = str(e)[:300]
    # If only one individual model is available, label its coverage as such.
    for m,d in data.items():
        values = d["cloud_cover"].reindex(out.index)
        fill = out["cloud_cover"].isna() & values.notna()
        out.loc[fill,"cloud_cover"] = values.loc[fill]
        out.loc[fill,"source"] = MODELS[m][0]+" (fonte única)"
    if len(out):
        out["is_day"] = astronomical_daylight(out.index)
    else:
        out["is_day"] = pd.Series(dtype=float,index=out.index)
    out["families"] = out["families"].fillna(0).astype(int)
    out.index.name = "Horário"
    return out.sort_index(),list(data)+(["best_match"] if fallback_used else []),pd.Timestamp.now(tz="UTC").isoformat(),errors


def save_snapshot():
    out,models,updated,errors = collect_sky()
    rows = out.reset_index().rename(columns={"Horário":"time"})
    rows["time"] = rows["time"].map(lambda t:t.isoformat())
    result = {"generated_utc":updated,"models":models,"errors":errors,
              "rows":json.loads(rows.to_json(orient="records"))}
    root = Path("data")
    root.mkdir(exist_ok=True)
    valid = int(out["cloud_cover"].notna().sum())
    diagnostics = {"generated_utc":updated,"models":models,"errors":errors,"valid_hours":valid,
                   "source_hours":out.loc[out["cloud_cover"].notna(),"source"].value_counts().to_dict()}
    (root/"sky_diagnostics.json").write_text(json.dumps(diagnostics,ensure_ascii=False,indent=2),encoding="utf-8")
    if valid:
        (root/"sky.json").write_text(json.dumps(result,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    print(json.dumps(diagnostics,ensure_ascii=False,indent=2))


if __name__=="__main__":
    save_snapshot()
