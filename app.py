from pathlib import Path
import numpy as np
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from html import escape
import pandas as pd
import streamlit as st
from engine import MODELS, VARIABLES, TZ, LAT, LON, ELEV, collect_models, forecast
from collect import read_json, frame_payload

st.set_page_config(page_title="Ajuricaba Weather PRO", page_icon="🌦️", layout="wide")
DATA = Path("data")
DAYS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
H = pd.Timedelta(hours=1)

st.markdown("""
<style>
.block-container{max-width:1210px;padding-top:2rem;padding-bottom:2rem}
.wx-shell{color:#edf6ff;background:linear-gradient(115deg,#142b46,#183e58 68%,#19455c);border:1px solid #34536d;border-radius:18px;padding:19px 23px 15px}
.wx-head{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}
.wx-brand{font-size:.69rem;letter-spacing:.15em;font-weight:700;color:#a5d1ef}
.wx-city{font-size:1.55rem;font-weight:700;line-height:1.3}
.wx-update{font-size:.72rem;color:#c5d9e9;text-align:right;line-height:1.5}
.wx-overview{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.25fr);gap:24px;align-items:center;padding:16px 0}
.wx-now{display:flex;align-items:center;gap:12px}.wx-temp{font-size:clamp(2.8rem,5vw,4rem);font-weight:650;letter-spacing:-.055em;line-height:1.05;white-space:nowrap}
.wx-label{font-size:.95rem;font-weight:650}.wx-sub{font-size:.76rem;line-height:1.55;color:#c1d7e8}
.wx-metrics{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 20px;border-left:1px solid #ffffff32;padding-left:22px}
.wx-metric{display:flex;align-items:center;gap:9px;min-width:0}.wx-metric small{display:block;font-size:.72rem;color:#c1d7e8}
.wx-metric b{font-size:1.16rem;font-weight:650;white-space:nowrap;font-variant-numeric:tabular-nums}
.wx-metric-icon{font-size:1.2rem;color:#9eddfa}.wx-rain-accent{color:#94e0ff}
.wx-range{border-top:1px solid #ffffff30;padding-top:11px;display:flex;justify-content:space-between;align-items:center;gap:12px;font-size:.77rem;color:#c1d7e8}
.wx-range strong{color:#b3e7ff;font-size:.86rem;white-space:nowrap}.wx-range.wx-warn strong{color:#ffd18d}
.wx-symbol{display:inline-flex;align-items:center;justify-content:center;vertical-align:middle}
.wx-symbol svg{width:35px;height:35px;display:block;overflow:visible}
.wx-now .wx-symbol svg{width:70px;height:70px}
.wx-week{background:#101e2e;border:1px solid #2b4054;border-radius:15px;overflow:hidden;color:#edf6ff}
.wx-week-row{display:grid;grid-template-columns:minmax(100px,1.12fr) repeat(4,minmax(45px,.72fr)) minmax(80px,.95fr) minmax(72px,.85fr) minmax(78px,.85fr);grid-template-areas:"day p0 p1 p2 p3 temp rain wind";align-items:center;gap:8px;padding:11px 14px;border-bottom:1px solid #26394d;min-height:66px}
.wx-week-row:last-child{border-bottom:0}.wx-week-row:nth-child(odd){background:#152538}
.wx-week-head{font-size:.72rem;font-weight:600;color:#a9c1d5;min-height:0;padding:12px 14px;background:#1b3046!important}
.wx-daycell{grid-area:day;font-weight:650;font-size:.91rem;text-align:left}.wx-daycell small{display:block;color:#9fb7ca;font-size:.72rem;font-weight:400}
.wx-period{display:flex;flex-direction:column;justify-content:center;align-items:center;min-height:40px;gap:1px;text-align:center}
.wx-p0{grid-area:p0}.wx-p1{grid-area:p1}.wx-p2{grid-area:p2}.wx-p3{grid-area:p3}
.wx-period-label{display:none;font-size:.64rem;color:#9fb7ca}
.wx-week-temp{grid-area:temp;display:flex;align-items:center;justify-content:center;gap:5px;white-space:nowrap;font-variant-numeric:tabular-nums;font-size:.94rem;font-weight:650}
.wx-low{color:#94ccf1}.wx-high{color:#ffc27a}.wx-sep{color:#70889f;font-weight:400}
.wx-week-rain{grid-area:rain;text-align:right;font-weight:650;font-size:.93rem;color:#82d9f9;font-variant-numeric:tabular-nums;white-space:nowrap}
.wx-week-wind{grid-area:wind;text-align:right;font-size:.83rem;color:#d2e5f4;white-space:nowrap;font-variant-numeric:tabular-nums}
.wx-unit{font-size:.67rem;font-weight:400;color:#9fb7ca}.wx-dry{color:#91a8bc;font-weight:400}
.wx-wet{color:#69ddff}.wx-missing{color:#7890a6;font-size:1rem}.wx-mobile-unit{display:none}
.wx-week-head .wx-period,.wx-week-head .wx-week-temp,.wx-week-head .wx-week-rain,.wx-week-head .wx-week-wind{font-size:.72rem;font-weight:500;color:#a9c1d5;min-height:0}
.wx-note{font-size:.73rem;color:#a8bdce;line-height:1.5;margin:6px 0 2px}
.wx-detail{width:100%!important;border:0!important;border-collapse:collapse!important;table-layout:auto;font-size:.84rem;font-variant-numeric:tabular-nums;color:#edf6ff}
.wx-detail th,.wx-detail td{padding:9px 6px!important;text-align:right!important;border:0!important;border-bottom:1px solid #26394d!important;white-space:nowrap;background:transparent!important;vertical-align:middle!important}
.wx-detail th{font-size:.72rem;color:#a9c1d5;font-weight:500}
.wx-detail th:first-child,.wx-detail td:first-child{text-align:left!important}
.wx-detail th:nth-child(2),.wx-detail td:nth-child(2){text-align:center!important}
.wx-detail .wx-symbol svg{width:29px;height:29px}
.wx-detail-wrap{overflow-x:auto}
@media(max-width:760px){
 .block-container{padding-top:1.5rem}
 .wx-shell{padding:15px 13px}.wx-city{font-size:1.3rem}.wx-update{font-size:.66rem;max-width:45%}
 .wx-overview{grid-template-columns:1fr;gap:13px}.wx-now .wx-symbol svg{width:60px;height:60px}
 .wx-metrics{border-left:0;border-top:1px solid #ffffff30;padding:13px 0 0;gap:10px 12px}
 .wx-range{flex-wrap:wrap;gap:5px}
 .wx-week-row{grid-template-columns:repeat(4,minmax(0,1fr));grid-template-areas:"day temp rain wind" "p0 p1 p2 p3";gap:5px;padding:10px 9px}
 .wx-week-head{display:none}.wx-daycell{font-size:.8rem}.wx-daycell small{font-size:.67rem}
 .wx-period-label{display:block}.wx-period{padding:5px 0 0;min-height:0}.wx-symbol svg{width:30px;height:30px}
 .wx-week-temp,.wx-week-rain,.wx-week-wind{font-size:.79rem;justify-content:flex-end}
 .wx-unit{font-size:.58rem}.wx-mobile-unit{display:block;color:#9fb7ca;font-size:.58rem;text-align:right}
 .wx-detail th,.wx-detail td{padding:8px 5px!important}
}
</style>
""", unsafe_allow_html=True)


def fmt(x, unit="", dec=0):
    return f"{x:.{dec}f}{unit}".replace(".", ",") if pd.notna(x) else "—"


def localtime(value):
    try:
        return pd.Timestamp(value).tz_convert(TZ).strftime("%d/%m/%Y às %H:%M")
    except Exception:
        return "Indisponível"


def frame(rows):
    if not rows:
        return pd.DataFrame(index=pd.DatetimeIndex([], tz=TZ, name="Horário"))
    x = pd.DataFrame(rows)
    x.index = pd.DatetimeIndex(pd.to_datetime(x.pop("time"), utc=True)).tz_convert(TZ)
    x.index.name = "Horário"
    return x.sort_index().loc[lambda a: ~a.index.duplicated(keep="last")]


def column(df, name="consensus"):
    return df[name] if name in df else pd.Series(index=df.index, dtype=float)


def interval(df, start, hours, rain=False, name="consensus"):
    # Precipitation timestamps mark the END of the hourly accumulation.
    idx = pd.date_range(start + H if rain else start, periods=hours, freq="h")
    return column(df, name).reindex(idx)


def stat(values, method):
    # Missing hours must not produce incomplete daily totals or extrema.
    return float(getattr(values, method)()) if len(values) and values.notna().all() else np.nan


def condition(rain, gust=np.nan):
    # Rain/wind indicators only. The engine does not yet provide cloud cover.
    if pd.isna(rain):
        return "—", "Dados de chuva indisponíveis"
    if rain >= 0.2:
        return "🌧️", "Chuva prevista"
    if pd.notna(gust) and gust >= 60:
        return "💨", "Rajadas elevadas"
    return "🌂", "Sem chuva indicada"


def fetch_sky_model(model):
    params = {"latitude":LAT,"longitude":LON,"elevation":ELEV,"models":model,
              "hourly":"cloud_cover,is_day","timezone":"GMT","forecast_days":8}
    headers = {"User-Agent":"AjuricabaWeatherPRO/0.4 (non-commercial research)"}
    url = "https://api.open-meteo.com/v1/forecast"
    response = requests.get(url,params=params,timeout=(5,20),headers=headers)
    # Some models may not expose every optional variable.
    if response.status_code == 400:
        params["hourly"] = "cloud_cover"
        response = requests.get(url,params=params,timeout=(5,20),headers=headers)
    response.raise_for_status()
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


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_sky():
    """Independent source queries; never modify the calibrated core forecast."""
    empty = pd.DataFrame(index=pd.DatetimeIndex([],tz=TZ,name="Horário"))
    # One candidate per family, reducing redundant requests to the free API.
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
    if not data:
        return empty,[],None,errors
    cloud = pd.DataFrame({m:d["cloud_cover"] for m,d in data.items()})
    families = pd.DataFrame({f:cloud[[m for m in cloud if MODELS[m][1]==f]].mean(axis=1)
                             for f in sorted({MODELS[m][1] for m in cloud})})
    count = families.notna().sum(axis=1)
    out = pd.DataFrame({"cloud_cover":families.mean(axis=1).where(count>=2),"families":count})
    daylight = pd.DataFrame({m:d["is_day"] for m,d in data.items()}).mean(axis=1).round()
    out["is_day"] = daylight.reindex(out.index).combine_first(astronomical_daylight(out.index))
    return out.sort_index(),list(data),pd.Timestamp.now(tz="UTC").isoformat(),errors


def sky_kind(amount,peak,cloud,daylight):
    if pd.isna(amount):
        return "missing","Precipitação indisponível"
    if amount >= .2:
        if pd.notna(peak) and peak >= 5:
            return "rain2","Chuva prevista; maior intensidade no período ≥ 5 mm/h"
        return "rain","Chuva prevista"
    if pd.isna(cloud):
        return "dry","Sem chuva relevante indicada; nebulosidade indisponível"
    if cloud >= 75:
        return "cloud","Céu nublado previsto"
    if pd.isna(daylight):
        return ("cloud","Nebulosidade parcial; luz do dia indisponível") if cloud >= 25 else ("dry","Nebulosidade baixa; luz do dia indisponível")
    if cloud >= 25:
        return ("part","Parcialmente nublado previsto") if daylight >= .5 else ("partnight","Parcialmente nublado previsto")
    return ("sun","Céu predominantemente aberto previsto") if daylight >= .5 else ("moon","Céu predominantemente aberto previsto")


def symbol(kind,desc):
    # Original, self-contained SVG artwork. No external assets or logo.
    sun = '<circle cx="20" cy="20" r="8" fill="#ffd273"/><g stroke="#ffd273" stroke-width="2.6" stroke-linecap="round"><path d="M20 4v4m0 24v4M4 20h4m24 0h4M8.7 8.7l3 3m16.6 16.6 3 3M8.7 31.3l3-3m16.6-16.6 3-3"/></g>'
    moon = '<path d="M27 5a14 14 0 1 0 13 22A13 13 0 0 1 27 5Z" fill="#d1dcff"/><circle cx="36" cy="8" r="1.8" fill="#e8efff"/>'
    cloud = '<path d="M13 33a8.5 8.5 0 0 1-.9-17A12 12 0 0 1 35 13a9.7 9.7 0 0 1 .8 20Z" fill="#c5d7e7" stroke="#f0f6fb" stroke-width="1.1"/>'
    rain = '<g stroke="#69d7ff" stroke-width="3.2" stroke-linecap="round"><path d="m17 36-3 6m12-6-3 6m12-6-3 6"/></g>'
    heavy = '<g stroke="#63d6ff" stroke-width="3" stroke-linecap="round"><path d="m12 35-3 6m11-6-3 6m11-6-3 6m11-6-3 6m11-6-3 6"/></g>'
    if kind == "missing":
        return f'<span class="wx-missing" title="{escape(desc)}" aria-label="{escape(desc)}">—</span>'
    if kind == "dry":
        art = '<path d="M24 7C20 15 12 23 12 30a12 12 0 0 0 24 0c0-7-8-15-12-23Z" fill="none" stroke="#8da9be" stroke-width="2"/><path d="m8 41 32-34" stroke="#b7cadd" stroke-width="2.7" stroke-linecap="round"/>'
    elif kind == "sun":
        art = '<g transform="translate(4 4)">'+sun+'</g>'
    elif kind == "moon":
        art = moon
    elif kind in ("part","partnight"):
        art = '<g transform="translate(-1 -2) scale(.82)">'+(sun if kind=="part" else moon)+'</g><g transform="translate(7 9) scale(.85)">'+cloud+'</g>'
    elif kind in ("rain","rain2"):
        art = cloud+(heavy if kind=="rain2" else rain)
    else:
        art = '<g transform="translate(0 4)">'+cloud+'</g>'
    label = escape(desc)
    return f'<span class="wx-symbol" title="{label}" role="img" aria-label="{label}"><svg viewBox="0 0 48 48" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">{art}</svg></span>'


def html(body):
    st.markdown(body, unsafe_allow_html=True)


@st.cache_data(ttl=1800, show_spinner=False)
def live(calibration):
    models, errors = collect_models()
    issued = pd.Timestamp.now(tz="UTC")
    out, matrix = forecast(models, calibration, issued)
    return {"generated_utc": issued.isoformat(), "models": list(models),
            "forecast": {v: frame_payload(d) for v, d in out.items()},
            "comparison": {v: frame_payload(d) for v, d in matrix.items()},
            "live_errors": errors, "calibration_generated_utc": calibration.get("generated_utc")}


def usable(payload):
    return any(pd.notna(r.get("consensus")) for rows in payload.get("forecast", {}).values() for r in rows)


cal = read_json(DATA / "calibration.json")
diag = read_json(DATA / "diagnostics.json")
payload = read_json(DATA / "latest.json")
now = pd.Timestamp.now(tz="UTC")
if not usable(payload) or now - pd.Timestamp(payload["generated_utc"]) > 8 * H:
    with st.spinner("Consultando os modelos meteorológicos..."):
        try:
            fresh = live(cal)
            if usable(fresh):
                payload = fresh
        except Exception:
            st.warning("Consulta ao vivo indisponível. Tentando usar a última coleta.")
if not usable(payload):
    st.title("Ajuricaba Weather PRO")
    st.error("Ainda não há previsões válidas disponíveis.")
    with st.expander("Diagnóstico"):
        st.json(diag)
    st.stop()

now = pd.Timestamp.now(tz="UTC")
generated = pd.Timestamp(payload["generated_utc"])
age = (now - generated).total_seconds() / 3600
start = now.ceil("h").tz_convert(TZ)
f = {v: frame(payload["forecast"].get(v, [])) for v in VARIABLES}
matrix = {v: frame(payload.get("comparison", {}).get(v, [])) for v in VARIABLES}
T, R, U, W, G = (f[v] for v in ("temperature_2m", "precipitation", "relative_humidity_2m", "wind_speed_10m", "wind_gusts_10m"))
t24 = interval(T, start, 24)
r24 = interval(R, start, 24, rain=True)
g24 = interval(G, start, 24)
u24 = interval(U, start, 24)
w24 = interval(W, start, 24)
rain24, gust24 = stat(r24, "sum"), stat(g24, "max")
low, high = stat(t24, "min"), stat(t24, "max")
icon, label = condition(r24.iloc[0], g24.iloc[0])

if age > 12:
    st.error(f"Coleta desatualizada ({age:.1f} horas). Não utilize como previsão atual.")
elif age > 8:
    st.warning("Última coleta há mais de 8 horas.")

# Visual supplement is deliberately separate from the calibrated meteorological engine.
sky,sky_models,sky_updated,sky_errors = fetch_sky() if age <= 12 else (pd.DataFrame(index=pd.DatetimeIndex([],tz=TZ)),[],None,{"status":"Previsão principal desatualizada"})
C = sky
def sky_interval(first,hours):
    clouds = interval(C,first,hours,name="cloud_cover")
    daylight = interval(C,first,hours,name="is_day")
    return stat(clouds,"mean"),stat(daylight,"mean")


def period_symbol(first,stop):
    if first >= stop:
        return symbol("missing","Período já transcorrido")
    hours = int((stop-first)/H)
    rain = interval(R,first,hours,rain=True)
    amount,peak = stat(rain,"sum"),stat(rain,"max")
    cloud,daylight = sky_interval(first,hours)
    kind,desc = sky_kind(amount,peak,cloud,daylight)
    title = f"{first:%d/%m %Hh}–{stop:%d/%m %Hh}: {desc}"
    if pd.notna(amount):
        title += f" · {fmt(amount,' mm',1)}"
    return symbol(kind,title)


cloud_now,day_now = sky_interval(start,1)
kind,label = sky_kind(r24.iloc[0],r24.iloc[0],cloud_now,day_now)
icon = symbol(kind,label)
rm24 = matrix["precipitation"].reindex(r24.index)
totals24 = rm24.sum(min_count=24).dropna()
range_html = ""
if len(totals24) >= 2:
    rmin,rmax,rmedian = totals24.min(),totals24.max(),totals24.median()
    large = rmax-rmin >= max(20.0,rmedian)
    cls = "wx-range wx-warn" if large else "wx-range"
    heading = "Grande divergência de chuva" if large else "Chuva entre modelos"
    range_html = (f'<div class="{cls}"><span>{heading} · {len(totals24)} fontes</span>'
                  f'<strong>{fmt(rmin,"",1)}–{fmt(rmax," mm",1)}</strong></div>')
else:
    range_html = '<div class="wx-range">Comparação de chuva indisponível.</div>'

metrics = [("💧","Chuva em 24h",fmt(rain24," mm",1)),("◉","Umidade",fmt(u24.iloc[0],"%")),
           ("↝","Vento",fmt(w24.iloc[0]," km/h")),("⇢","Rajada máx. 24h",fmt(gust24," km/h"))]
metrics_html = ''.join(f'<div class="wx-metric"><span class="wx-metric-icon">{ic}</span><div><small>{k}</small><b class="{"wx-rain-accent" if i == 0 else ""}">{v}</b></div></div>'
                       for i,(ic,k,v) in enumerate(metrics))
html(f'<section class="wx-shell"><div class="wx-head"><div>'
     f'<div class="wx-brand">WEATHER PRO · MULTIMODELOS</div><div class="wx-city">Ajuricaba / RS</div></div>'
     f'<div class="wx-update">Coleta {localtime(generated)}<br>{len(payload.get("models", []))} modelos · Brasília</div></div>'
     f'<div class="wx-overview"><div class="wx-now">{icon}<div><div class="wx-temp">{fmt(t24.iloc[0],"°C")}</div>'
     f'<div class="wx-label">{escape(label)}</div>'
     f'<div class="wx-sub">Previsão {start:%d/%m às %Hh}</div>'
     f'<div class="wx-sub">Mín. {fmt(low,"°")} · Máx. {fmt(high,"°")} em 24h</div></div></div>'
     f'<div class="wx-metrics">{metrics_html}</div></div>{range_html}</section>')

PERIODS = ["Madrugada","Manhã","Tarde","Noite"]
SHORT_DAYS = ["Segunda","Terça","Quarta","Quinta","Sexta","Sábado","Domingo"]
days = [start.normalize()+pd.Timedelta(days=i) for i in range(7)]


def day_name(day):
    local_today = now.tz_convert(TZ).normalize()
    return "Hoje*" if day == local_today else ("Amanhã" if day == local_today+pd.Timedelta(days=1) else SHORT_DAYS[day.weekday()])


def daily_table():
    periods_head = ''.join(f'<div class="wx-period wx-p{i}" role="columnheader">{label}</div>' for i,label in enumerate(PERIODS))
    rows = ['<div class="wx-week-row wx-week-head" role="row"><div class="wx-daycell" role="columnheader">Dia</div>'
            +periods_head+'<div class="wx-week-temp" role="columnheader">Mín. / Máx.</div>'
            '<div class="wx-week-rain" role="columnheader">Chuva</div><div class="wx-week-wind" role="columnheader">Vento máx.</div></div>']
    for day in days:
        first = max(day,start)
        stop = day+pd.Timedelta(days=1)
        hours = int((stop-first)/H)
        t = interval(T,first,hours)
        rain = interval(R,first,hours,rain=True)
        wind = interval(W,first,hours)
        amount = stat(rain,"sum")
        rain_cls = "wx-dry" if pd.notna(amount) and amount == 0 else ("wx-wet" if pd.notna(amount) and amount >= 20 else "")
        icons = []
        for j,p in enumerate(PERIODS):
            p0 = day+pd.Timedelta(hours=j*6)
            p1 = p0+pd.Timedelta(hours=6)
            picon = period_symbol(max(p0,start),p1)
            icons.append(f'<div class="wx-period wx-p{j}" role="cell">{picon}<span class="wx-period-label">{p}</span></div>')
        rows.append(f'<div class="wx-week-row" role="row"><div class="wx-daycell" role="cell">{day_name(day)}<small>{day:%d/%m}</small></div>'
                    +''.join(icons)
                    +f'<div class="wx-week-temp" role="cell"><span class="wx-low">{fmt(stat(t,"min"),"°")}</span><span class="wx-sep">/</span><span class="wx-high">{fmt(stat(t,"max"),"°")}</span></div>'
                    +f'<div class="wx-week-rain {rain_cls}" role="cell">{fmt(amount,"",1)} <span class="wx-unit">mm</span></div>'
                    +f'<div class="wx-week-wind" role="cell">{fmt(stat(wind,"max"))} <span class="wx-unit">km/h</span><span class="wx-mobile-unit">vento máx.</span></div></div>')
    return '<div class="wx-week" role="table" aria-label="Previsão diária">'+''.join(rows)+'</div>'


def detailed_day(day):
    first = max(day,start)
    hours = int((day+pd.Timedelta(days=1)-first)/H)
    t = interval(T,first,hours)
    rain = interval(R,first,hours,rain=True)
    wind = interval(W,first,hours)
    gust = interval(G,first,hours)
    chance = interval(R,first,hours,rain=True,name="rain_probability")
    rows = []
    for i,ts in enumerate(t.index):
        cloud,light = sky_interval(ts,1)
        kind,desc = sky_kind(rain.iloc[i],rain.iloc[i],cloud,light)
        probability = fmt(chance.iloc[i]*100,"%") if pd.notna(chance.iloc[i]) else "—"
        rows.append(f'<tr><td>{ts:%Hh}</td><td>{symbol(kind,desc)}</td><td>{fmt(t.iloc[i],"°")}</td>'
                    f'<td style="color:#82d9f9">{fmt(rain.iloc[i],"",1)}</td><td>{probability}</td>'
                    f'<td>{fmt(wind.iloc[i])}</td><td>{fmt(gust.iloc[i])}</td></tr>')
    return ('<div class="wx-detail-wrap"><table class="wx-detail" aria-label="Previsão por hora"><thead><tr>'
            '<th>Hora</th><th>Tempo</th><th>Temp.</th><th>Chuva (mm)</th><th>Prob.</th><th>Vento (km/h)</th><th>Rajada (km/h)</th></tr></thead>'
            '<tbody>'+''.join(rows)+'</tbody></table></div>')


overview, summary, hourly, compare, audit = st.tabs(["Previsão", "Análise", "Gráficos", "Modelos", "Precisão"])
with overview:
    st.markdown("**Previsão para os próximos 7 dias**")
    html(daily_table())
    html('<div class="wx-note">Madrugada 00–06h · Manhã 06–12h · Tarde 12–18h · Noite 18–24h. '
         '* Hoje: somente horas futuras completas. Vento = maior velocidade horária prevista, não rajada. — = indisponível.</div>')
    st.markdown("**Previsão detalhada por hora**")
    day = st.selectbox("Escolha o dia",days,format_func=lambda d:f"{day_name(d)} · {d:%d/%m}",key="detail_day")
    html(detailed_day(day))
    html('<div class="wx-note">Chuva refere-se à hora que começa no horário exibido. Probabilidade horária somente quando calibrada. '
         'Símbolos são estimativas de chuva/nebulosidade, não confirmação de tempestades. A faixa entre modelos não é intervalo de confiança.</div>')
    if sky_updated and C.get("cloud_cover",pd.Series(dtype=float)).notna().any():
        st.caption(f"Nebulosidade visual complementar: {len(sky_models)} modelos retornaram dados; consulta {localtime(sky_updated)}. Apenas horas com pelo menos duas famílias válidas recebem classificação de céu. Sem calibração local de nebulosidade.")
    else:
        st.caption("Nebulosidade complementar indisponível. Sem classificação de sol ou céu nublado quando não há cobertura de dados.")
    if sky_errors:
        with st.expander("Diagnóstico da nebulosidade"):
            st.json(sky_errors)
    st.caption("Previsões, não medições atuais. Consulte os [avisos oficiais do INMET](https://alertas2.inmet.gov.br/).")

with summary:
    if pd.notna(rain24):
        wet = r24[r24 >= .2]
        st.write(f"**Chuva estimada nas próximas 24h completas:** {fmt(rain24,' mm',1)}.")
        if len(wet):
            st.write(f"Primeira e última hora com chuva indicada: {(wet.index[0]-H):%d/%m %Hh} a {wet.index[-1]:%d/%m %Hh} (pode haver interrupções).")
            st.write(f"Pico de chuva estimado: {fmt(wet.max(),' mm',1)} na hora encerrada às {wet.idxmax():%d/%m %Hh}.")
        else:
            st.write("Nenhuma hora com chuva estimada de pelo menos 0,2 mm. Chuva localizada não está descartada.")
    else:
        st.info("Cobertura insuficiente para estimar o acumulado das próximas 24h.")
    rm = matrix["precipitation"].reindex(r24.index)
    totals = rm.sum(min_count=24).dropna()
    if len(totals) >= 2:
        st.write(f"Acumulados dos modelos: **{fmt(totals.min(),' mm',1)} a {fmt(totals.max(),' mm',1)}**. É uma faixa de divergência, não um intervalo de confiança.")
    if g24.notna().any() and g24.max() >= 60:
        st.warning("Rajadas elevadas previstas. Consulte os avisos oficiais. Ainda não há previsão específica de tempestades severas.")
    method = column(R,"status").reindex(r24.index)
    st.caption(f"Horas de chuva com ajuste histórico: {int(method.eq('Ajuste histórico').sum())}/24.")
    st.info("A previsão é experimental. Ajustes históricos não garantem desempenho futuro; divergência entre modelos não equivale a probabilidade.")

with hourly:
    v = st.selectbox("Variável",list(VARIABLES),format_func=VARIABLES.get,key="hourly")
    hours = st.slider("Horas à frente",24,168,72,24)
    rain = v == "precipitation"
    idx = pd.date_range(start+(H if rain else pd.Timedelta(0)),periods=hours,freq="h")
    subset = f[v].reindex(idx)
    plot = subset.reindex(columns=["consensus","minimum","maximum"]).rename(columns={"consensus":"Consenso","minimum":"Menor modelo bruto","maximum":"Maior modelo bruto"})
    if plot["Consenso"].notna().any():
        if rain:
            st.bar_chart(plot[["Consenso"]])
            st.caption("Cada barra termina no horário indicado.")
        else:
            st.line_chart(plot)
        with st.expander("Detalhes por hora"):
            st.dataframe(subset,use_container_width=True)
    else:
        st.info("Sem dados válidos para esta variável.")

with compare:
    v = st.selectbox("Comparar",list(VARIABLES),format_func=VARIABLES.get,key="compare")
    hours = st.slider("Período de comparação",24,168,72,24,key="compare_hours")
    idx = pd.date_range(start+(H if v=="precipitation" else pd.Timedelta(0)),periods=hours,freq="h")
    comp = matrix[v].reindex(idx).rename(columns={m:MODELS[m][0] for m in MODELS})
    comp["Consenso"] = column(f[v]).reindex(idx)
    if comp.notna().any().any():
        st.line_chart(comp)
        if v == "precipitation":
            st.dataframe(comp.sum(min_count=hours).rename("Acumulado (mm)"),use_container_width=True)
        with st.expander("Valores individuais"):
            st.dataframe(comp,use_container_width=True)
    else:
        st.info("Sem comparação disponível.")
    st.caption("Ausências não são preenchidas com zeros. Modelos podem ser correlacionados.")

with audit:
    st.write("**Estação de referência:** INMET B843 — Ajuricaba/RS")
    st.write("**Última calibração:**",localtime(cal.get("generated_utc")))
    groups = cal.get("groups",{})
    if groups:
        lead = st.selectbox("Antecedência histórica",[1,3,5,7],format_func=lambda n:f"{n} dia(s)")
        v = st.selectbox("Variável avaliada",list(VARIABLES),format_func=VARIABLES.get,key="audit")
        spec = groups.get(f"{lead}:{v}")
        if spec:
            table = pd.DataFrame.from_dict(spec["test_scores"],orient="index")
            st.dataframe(table.sort_values("MAE"),use_container_width=True)
            st.caption("MAE e RMSE menores são melhores; viés próximo de zero; CSI maior é melhor.")
            st.write("Método:",spec.get("selected_method","Consenso / ajuste histórico"))
            st.write("Ajuste aprovado retrospectivamente:","Sim" if spec.get("approved_for_operation") else "Não")
            st.write("Pesos:",{MODELS[m][0]:round(w,3) for m,w in spec["weights"].items()})
            improvement = spec.get("test_improvement_vs_all_pct")
            if improvement is not None:
                st.metric("Redução de MAE vs. todas as fontes",f"{improvement:+.1f}%")
            st.write("Treinamento / validação / teste (horas):",spec.get("train_n"),spec.get("validation_n"),spec.get("test_n"))
            if spec.get("best_individual_on_validation"):
                st.write("Melhor individual na validação:",spec["best_individual_on_validation"])
                st.write("Superado no teste:","Sim" if spec.get("beats_validation_best_model_on_test") else "Não")
            if spec.get("validation_candidates"):
                st.bar_chart(pd.Series(spec["validation_candidates"],name="MAE"))
            if spec.get("common_fraction"):
                st.write("Cobertura comum:", {k:f"{100*v:.0f}%" for k,v in spec["common_fraction"].items()})
            if spec.get("probability"):
                ps=spec["probability"]
                st.write(f"Brier: {ps['test_brier']:.3f} | Climatologia: {ps['test_climatology_brier']:.3f} (menor é melhor).")
        else:
            st.info("Amostra comum insuficiente para esta variável e antecedência.")
        with st.expander("Períodos de avaliação"):
            st.json(cal.get("periods",{}))
    else:
        st.warning("Ainda não há calibração local com amostra suficiente.")
    with st.expander("Diagnóstico das fontes"):
        st.json(diag)
        if payload.get("live_errors"):
            st.json(payload["live_errors"])
    st.markdown("[Open-Meteo](https://open-meteo.com/) · [INMET histórico](https://portal.inmet.gov.br/dadoshistoricos) · [Avisos INMET](https://alertas2.inmet.gov.br/) · [Defesa Civil RS](https://www.defesacivil.rs.gov.br/)")
