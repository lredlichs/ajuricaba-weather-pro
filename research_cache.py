"""Resilient research-only retrieval/cache for public INMET observations.
Cached station data are not used as forecasts or replaced by reanalysis.
"""
from __future__ import annotations
from pathlib import Path
import re
import time
import zipfile
import numpy as np
import pandas as pd
import requests
from collect import download_annual, read_station_csv, read_json, write_json
from engine import fetch_inmet, quality_control, parse_inmet

ROOT = Path(".research_cache")
HOUR = pd.Timedelta(hours=1)


def read_frame(path):
    try:
        df = pd.read_csv(path,compression="gzip",index_col="time")
        df.index = pd.DatetimeIndex(pd.to_datetime(df.index,utc=True,errors="raise"),name="time")
        return df.sort_index().loc[lambda x:~x.index.duplicated(keep="last")]
    except (OSError,ValueError,KeyError,EOFError):
        return pd.DataFrame(index=pd.DatetimeIndex([],tz="UTC",name="time"))


def save_frame(path,df):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+".tmp")
    df.rename_axis("time").to_csv(tmp,compression="gzip")
    tmp.replace(path)


class RemoteZip:
    """Seekable HTTP Range reader; fetch only ZIP directory and requested member.
    Falls back to conventional download if byte ranges are not supported.
    """
    def __init__(self,url,session):
        self.url=url
        self.session=session
        self.pos=0
        with session.get(url,headers={"Range":"bytes=0-0","Accept-Encoding":"identity"},
                         stream=True,timeout=(12,45)) as response:
            if response.status_code!=206:
                raise ValueError(f"Servidor sem acesso parcial: HTTP {response.status_code}")
            match=re.fullmatch(r"bytes 0-0/(\d+)",response.headers.get("Content-Range",""))
            if not match:
                raise ValueError("Content-Range inválido")
            self.size=int(match.group(1))
            if not 0<self.size<=250*1024*1024:
                raise ValueError("Tamanho do ZIP fora do limite")
            etag=response.headers.get("ETag","")
            self.validator=etag if etag and not etag.startswith("W/") else response.headers.get("Last-Modified")
    def tell(self):
        return self.pos
    def seekable(self):
        return True
    def seek(self,offset,whence=0):
        if whence not in (0,1,2):
            raise ValueError("seek inválido")
        target=offset+(self.pos if whence==1 else self.size if whence==2 else 0)
        if target<0:
            raise ValueError("seek negativo")
        self.pos=target
        return target
    def read(self,n=-1):
        n=min(self.size-self.pos,n if n>=0 else self.size-self.pos)
        if n<=0:
            return b""
        if n>20*1024*1024:
            raise ValueError("Intervalo ZIP grande demais")
        first,last=self.pos,self.pos+n-1
        headers={"Range":f"bytes={first}-{last}","Accept-Encoding":"identity"}
        if self.validator:
            headers["If-Range"]=self.validator
        for i in range(3):
            try:
                with self.session.get(self.url,headers=headers,stream=True,timeout=(12,60)) as r:
                    expected=f"bytes {first}-{last}/{self.size}"
                    if r.status_code!=206 or r.headers.get("Content-Range")!=expected:
                        raise ValueError("Servidor alterou o ZIP ou não respeitou o intervalo")
                    data=b"".join(r.iter_content(chunk_size=65536))
                    if len(data)!=n:
                        raise IOError("Intervalo incompleto")
                self.pos+=n
                return data
            except (requests.RequestException,OSError):
                if i==2:
                    raise
                time.sleep(2**i)
        raise IOError("Intervalo indisponível")


def partial_annual(year):
    url=f"https://portal.inmet.gov.br/uploads/dadoshistoricos/{year}.zip"
    with requests.Session() as session:
        remote=RemoteZip(url,session)
        with zipfile.ZipFile(remote) as archive:
            names=[n for n in archive.namelist() if "_B843_" in n.upper() and n.lower().endswith(".csv")]
            if not names:
                raise ValueError("Estação B843 não encontrada no ZIP")
            return quality_control(pd.concat([read_station_csv(archive.read(n)) for n in sorted(names)]))


def cached_station_history(start,end):
    root=ROOT/"station"
    now=pd.Timestamp.now(tz="UTC")
    parts,issues,sources=[],[],[]
    for year in range(start.year,end.year+1):
        path=root/f"B843-{year}.csv.gz"
        meta_path=root/f"B843-{year}.json"
        cached=quality_control(read_frame(path)).dropna(how="all")
        meta=read_json(meta_path)
        fresh=False
        if not cached.empty and meta.get("fetched_utc"):
            try:
                fresh=pd.Timedelta(0)<=now-pd.Timestamp(meta["fetched_utc"])<=pd.Timedelta(days=1)
            except (ValueError,TypeError):
                pass
        if fresh:
            parts.append(cached)
            sources.append(f"INMET ZIP {year} (cache validado)")
            continue
        data=None
        origin=None
        try:
            data=partial_annual(year).dropna(how="all")
            origin=f"INMET ZIP {year} (extração parcial)"
        except Exception as e:
            issues.append(f"{year}: extração parcial: {str(e)[:300]}")
        if data is None or data.empty:
            for attempt in range(3):
                try:
                    data=download_annual(year).dropna(how="all")
                    if data.empty:
                        raise ValueError("CSV sem dados válidos")
                    origin=f"INMET ZIP {year} (download completo)"
                    break
                except Exception as e:
                    issues.append(f"{year}: download {attempt+1}/3: {str(e)[:300]}")
                    if attempt<2:
                        time.sleep(3*(attempt+1))
        if data is not None and not data.empty:
            merged=quality_control(data.combine_first(cached)).dropna(how="all")
            save_frame(path,merged)
            write_json(meta_path,{"fetched_utc":now.isoformat(),"source":origin,"station":"B843",
                                  "rows":len(merged),"first":merged.index.min().isoformat(),"last":merged.index.max().isoformat()})
            parts.append(merged)
            sources.append(origin)
        elif not cached.empty:
            parts.append(cached)
            sources.append(f"INMET ZIP {year} (último cache; atualização falhou)")
    if not parts:
        # Independent official API fallback, never a modeled substitute.
        api,errs=fetch_inmet(str(start.date()),str(end.date()))
        issues.extend(errs)
        if not api.dropna(how="all").empty:
            parts.append(api)
            sources.append("API INMET B843")
    if not parts:
        return parse_inmet([]),issues,sources
    obs=quality_control(pd.concat(parts)).loc[start:end].dropna(how="all")
    return obs,issues,sources
