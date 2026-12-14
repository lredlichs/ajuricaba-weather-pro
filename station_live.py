"""INMET B843 observations; hourly API, daily official historical ZIP fallback.
Never substitute forecast, reanalysis or another station for observations.
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import requests
from engine import VARIABLES, TZ, LAT, LON, ELEV, parse_inmet, quality_control
from collect import read_json, write_json, frame_payload
from research_cache import partial_annual

DATA=Path("data")
ARCHIVE=DATA/"station_observations"
STATUS=DATA/"station_latest.json"
STATION="B843"
HOUR=pd.Timedelta(hours=1)
DAY=pd.Timedelta(days=1)
API="https://apitempo.inmet.gov.br/estacao"


def empty():
    return quality_control(pd.DataFrame(index=pd.DatetimeIndex([],tz="UTC",name="time")))


def checked(df,now):
    df=quality_control(df)
    df=df.loc[(df.index<=now.floor("h")) & (df.index==df.index.floor("h"))]
    return df.dropna(how="all")


def fetch_recent(now):
    start=(now-3*DAY).floor("D")
    url=f"{API}/{start.date()}/{now.date()}/{STATION}"
    r=requests.get(url,timeout=(8,25),headers={"User-Agent":"AjuricabaWeatherPRO/observations"})
    r.raise_for_status()
    if r.status_code==204 or not r.content:
        return empty(),f"HTTP {r.status_code}: resposta sem observações"
    body=r.json()
    if not isinstance(body,list):
        raise ValueError("Resposta INMET não é uma lista de medições")
    if not body:
        return empty(),"Lista sem observações"
    if not all(isinstance(row,dict) and str(row.get("CD_ESTACAO","")).upper()==STATION for row in body):
        raise ValueError("Não foi possível confirmar a identidade B843")
    df=checked(parse_inmet(body),now).loc[start:]
    return df,("Dados recebidos" if not df.empty else "Nenhuma leitura válida")


def parse_sertao_csv(text, now):
    """Parse public INMET CSV mirror, strictly checking station and UTC hours."""
    import csv
    import io
    import re
    lines = text.lstrip("\ufeff").splitlines()
    header = next((i for i, line in enumerate(lines) if line.startswith("Data Medicao;Hora Medicao;")), None)
    if header is None or not any(re.fullmatch(r"Codigo Estacao:\s*B843\s*", line, re.I) for line in lines[:header]):
        raise ValueError("CSV sem identidade B843 ou cabeçalho esperado")
    fields = {
        "TEM_INS": "TEMPERATURA DO AR - BULBO SECO, HORARIA",
        "CHUVA": "PRECIPITACAO TOTAL, HORARIO",
        "UMD_INS": "UMIDADE RELATIVA DO AR, HORARIA",
        "VEN_VEL": "VENTO, VELOCIDADE HORARIA",
        "VEN_RAJ": "VENTO, RAJADA MAXIMA",
    }
    reader = csv.DictReader(io.StringIO("\n".join(lines[header:])), delimiter=";")
    names = {key: next((col for col in reader.fieldnames or [] if col.startswith(prefix)), None) for key, prefix in fields.items()}
    if any(names[k] is None for k in ("TEM_INS", "CHUVA", "UMD_INS")):
        raise ValueError("CSV sem colunas essenciais")
    rows = []
    for row in reader:
        entry = {"CD_ESTACAO": STATION, "DT_MEDICAO": row.get("Data Medicao"), "HR_MEDICAO": row.get("Hora Medicao")}
        entry.update({key: row.get(col) if col else None for key, col in names.items()})
        rows.append(entry)
    return checked(parse_inmet(rows), now)


def fetch_sertao(now):
    url = "https://agenciasertao.com/tempo/stations-api.php"
    r = requests.get(url, params={"path": "csv/automaticas/B843.csv"}, timeout=(8, 20),
                     headers={"User-Agent": "AjuricabaWeatherPRO/observations", "Referer": "https://agenciasertao.com/tempo/estacao-b843/"})
    r.raise_for_status()
    if len(r.content) > 10_000_000:
        raise ValueError("CSV excede limite")
    return parse_sertao_csv(r.content.decode("utf-8-sig"), now)


def read_month(path):
    payload=read_json(path)
    if payload.get("station")!=STATION:
        return empty()
    try:
        rows=payload.get("rows",[])
        if not rows:
            return empty()
        frame=pd.DataFrame(rows)
        frame.index=pd.DatetimeIndex(pd.to_datetime(frame.pop("time"),utc=True),name="time")
        return quality_control(frame).dropna(how="all")
    except (KeyError,ValueError,TypeError):
        return empty()


def read_observations(begin=None,end=None):
    frames=[]
    for path in sorted(ARCHIVE.glob("????-??.json")):
        if begin is not None and path.stem < begin.strftime("%Y-%m"):
            continue
        if end is not None and path.stem > end.strftime("%Y-%m"):
            continue
        f=read_month(path)
        if not f.empty:
            frames.append(f)
    if not frames:
        return empty()
    result=quality_control(pd.concat(frames)).dropna(how="all")
    return result.loc[begin:end]


def archive_observations(df,source,now):
    df=checked(df,now)
    for month,part in df.groupby(df.index.strftime("%Y-%m")):
        path=ARCHIVE/f"{month}.json"
        old=read_json(path)
        previous=read_month(path)
        # Prefer current valid readings and retain valid older readings in gaps.
        combined=quality_control(part.combine_first(previous)).dropna(how="all")
        sources=sorted(set(old.get("sources",[])+[source]))
        payload={"station":STATION,"month_utc":month,"sources":sources,
                 "rows":frame_payload(combined)}
        if payload!=old:
            write_json(path,payload)


def number(x):
    return float(x) if pd.notna(x) else None


def summarize(obs,now):
    obs=checked(obs,now)
    last=obs.index.max() if not obs.empty else None
    age=(now-last)/HOUR if last is not None else None
    state="Sem medições" if age is None else ("Recente" if age<=3 else "Atrasada" if age<=6 else "Sem dados recentes")
    row=obs.loc[last] if last is not None else pd.Series(dtype=float)
    local_midnight=now.tz_convert(TZ).normalize().tz_convert("UTC")
    # Rain reported at the END of each accumulation. Exclude midnight's previous-day rain.
    # Do not sum an incomplete day as zero. End at latest observed timestamp, never future.
    end=min(now.floor("h"),last) if last is not None else local_midnight
    expected=max(0,int((end-local_midnight)/HOUR))
    hours=pd.date_range(local_midnight+HOUR,periods=expected,freq="h")
    rain=obs["precipitation"].reindex(hours)
    valid=int(rain.notna().sum())
    total=number(rain.sum()) if expected>0 and valid==expected else None
    latest_per_variable={}
    for v in VARIABLES:
        q=obs[v].dropna()
        latest_per_variable[v]={"time":q.index[-1].isoformat(),"value":number(q.iloc[-1])} if len(q) else None
    return {"station":STATION,"location":{"name":"Ajuricaba / RS","lat":LAT,"lon":LON,"elevation":ELEV},
            "generated_utc":now.isoformat(),"last_observed_utc":last.isoformat() if last is not None else None,
            "age_hours":float(age) if age is not None else None,"state":state,
            "latest":{v:number(row.get(v,np.nan)) for v in VARIABLES},
            "latest_per_variable":latest_per_variable,
            "today_rain":{"date":now.tz_convert(TZ).strftime("%Y-%m-%d"),
                          "mm":total,"valid_hours":valid,"expected_hours":expected,
                          "through_utc":end.isoformat() if expected>0 else None}}


def main():
    now=pd.Timestamp.now(tz="UTC")
    old=read_json(STATUS)
    issues=[]
    api_status="Não consultada"
    zip_attempt=old.get("last_zip_attempt_utc")
    zip_success=old.get("last_zip_success_utc")
    sources=[]
    try:
        obs,api_status=fetch_recent(now)
        if not obs.empty:
            archive_observations(obs,"API oficial INMET",now)
            sources.append("API oficial INMET")
    except Exception as e:
        api_status="Falha de acesso"
        issues.append("API INMET: "+str(e)[:400])
    # Daily fallback for historical data. Never download the national ZIP hourly.
    try:
        due=not zip_attempt or now-pd.Timestamp(zip_attempt)>=DAY
    except (TypeError,ValueError):
        due=True
    if due:
        zip_attempt=now.isoformat()
        years={now.year,(now-35*DAY).year}
        for year in sorted(years):
            try:
                df=checked(partial_annual(year),now)
                if not df.empty:
                    archive_observations(df,f"INMET ZIP {year}",now)
                    zip_success=now.isoformat()
                    sources.append(f"INMET ZIP {year}")
            except Exception as e:
                issues.append(f"INMET ZIP {year}: "+str(e)[:400])
    obs=read_observations()
    result=summarize(obs,pd.Timestamp.now(tz="UTC"))
    result.update(api_status=api_status,last_zip_attempt_utc=zip_attempt,last_zip_success_utc=zip_success,
                  sources_this_check=sources,issues=issues,archive_months=len(list(ARCHIVE.glob("????-??.json"))))
    write_json(STATUS,result)
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))


if __name__=="__main__":
    main()
