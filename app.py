from pathlib import Path
import numpy as np
import pandas as pd
import streamlit as st
from engine import MODELS, VARIABLES, TZ, collect_models, forecast
from collect import read_json, frame_payload

st.set_page_config(page_title="Ajuricaba Weather PRO", page_icon="🌦️", layout="wide")
DATA = Path("data")
DAYS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
H = pd.Timedelta(hours=1)

st.markdown("""
<style>
.block-container{max-width:1180px;padding-top:2.4rem;padding-bottom:2.2rem}
.wx-shell{border:1px solid #26384b;border-radius:13px;background:#101d2c;padding:18px 22px 14px;color:#edf3f9}
.wx-head{display:flex;justify-content:space-between;align-items:center;gap:12px}
.wx-brand{font-size:.69rem;font-weight:650;letter-spacing:.11em;color:#8fb4d2}
.wx-city{font-size:1.55rem;font-weight:680;letter-spacing:-.03em;line-height:1.25}
.wx-update{text-align:right;font-size:.73rem;color:#a5b8cb;line-height:1.5}
.wx-overview{display:grid;grid-template-columns:1fr 1.3fr;align-items:center;gap:20px;margin-top:17px}
.wx-now{display:flex;align-items:center;gap:13px}
.wx-temp{font-size:3.4rem;line-height:1;font-weight:650;letter-spacing:-.06em;white-space:nowrap}
.wx-label{font-size:.93rem;font-weight:550;line-height:1.5}
.wx-sub{font-size:.76rem;color:#a5b8cb;line-height:1.5}
.wx-hero-icon{font-size:1.8rem}
.wx-metrics{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 18px;border-left:1px solid #2a3c4e;padding-left:22px}
.wx-metric small{display:block;color:#a5b8cb;font-size:.72rem}
.wx-metric b{font-size:1.18rem;font-weight:600;white-space:nowrap;font-variant-numeric:tabular-nums}
.wx-rain-accent{color:#94d1f2}
.wx-range{display:flex;justify-content:space-between;align-items:baseline;gap:12px;font-size:.79rem;color:#a5b8cb;padding:10px 0 0;margin-top:14px;border-top:1px solid #2a3c4e}
.wx-range strong{font-weight:600;color:#d7e7f4;white-space:nowrap}
.wx-range.wx-warn strong{color:#e9c18a}
.wx-table{width:100%!important;display:table!important;border:0!important;border-collapse:collapse!important;table-layout:fixed;color:#edf3f9;font-size:.84rem;font-variant-numeric:tabular-nums;margin:0!important}
.wx-table th,.wx-table td{border:0!important;border-bottom:1px solid #243446!important;padding:9px 6px!important;text-align:right!important;white-space:nowrap;vertical-align:middle!important;line-height:1.3!important;background:transparent!important}
.wx-table th{font-size:.70rem;font-weight:550;color:#9eb2c7;padding-top:5px!important;padding-bottom:8px!important}
.wx-table td{font-weight:500}
.wx-table th:first-child,.wx-table td:first-child{text-align:left!important;width:26%}
.wx-table th:nth-child(2),.wx-table td:nth-child(2){text-align:left!important;width:34%}
.wx-table th:last-child,.wx-table td:last-child{width:20%}
.wx-table .wx-date-row td{font-size:.72rem;color:#a5b8cb;font-weight:600;padding:7px 6px!important;background:#152538!important}
.wx-table .wx-next td{background:#152538!important}
.wx-table .wx-condition{font-size:.75rem;color:#a5b8cb}
.wx-table .wx-rain{color:#9ed7f6}.wx-table .wx-dry{color:#859bb0}
.wx-table .wx-wet{color:#a9dcf7;font-weight:700}
.wx-table .wx-low{color:#a6c9e6}.wx-table .wx-high{color:#edc58d}
.wx-table .wx-day-date{display:inline;color:#839aaf;font-size:.68rem;margin-left:5px}
.wx-table .wx-time{font-weight:600}
.wx-table .wx-condition-mark{color:#9ed7f6;font-size:.86rem;margin-right:5px}
.wx-table.wx-week th:first-child,.wx-table.wx-week td:first-child{width:29%}
.wx-table.wx-week th:nth-child(2),.wx-table.wx-week td:nth-child(2){width:30%}
.wx-table.wx-week th:nth-child(3),.wx-table.wx-week td:nth-child(3){width:23%}
.wx-table.wx-week th:last-child,.wx-table.wx-week td:last-child{width:18%}
.wx-note{font-size:.73rem;line-height:1.5;color:#a5b8cb;margin-top:8px}
@media(max-width:760px){
 .block-container{padding-top:1.5rem}
 .wx-shell{padding:15px 13px}
 .wx-city{font-size:1.35rem}.wx-update{font-size:.66rem}
 .wx-overview{grid-template-columns:1fr;gap:14px}
 .wx-temp{font-size:3rem}
 .wx-metrics{grid-template-columns:repeat(2,minmax(0,1fr));border-left:0;border-top:1px solid #2a3c4e;padding:12px 0 0}
 .wx-range{flex-wrap:wrap;gap:4px}
 .wx-table th,.wx-table td{padding:8px 4px!important}
 .wx-table .wx-day-date{display:block;margin-left:0}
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

# One compact overview; model disagreement is a range, not confidence.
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

metrics = [("Chuva em 24h",fmt(rain24," mm",1)),("Umidade",fmt(u24.iloc[0],"%")),
           ("Vento",fmt(w24.iloc[0]," km/h")),("Rajada máx. 24h",fmt(gust24," km/h"))]
metrics_html = ''.join(f'<div class="wx-metric"><small>{k}</small><b class="{"wx-rain-accent" if i == 0 else ""}">{v}</b></div>'
                       for i,(k,v) in enumerate(metrics))
html(f'<section class="wx-shell"><div class="wx-head"><div>'
     f'<div class="wx-brand">WEATHER PRO</div><div class="wx-city">Ajuricaba / RS</div></div>'
     f'<div class="wx-update">{localtime(generated)}<br>{len(payload.get("models", []))} modelos · Brasília</div></div>'
     f'<div class="wx-overview"><div class="wx-now"><div class="wx-temp">{fmt(t24.iloc[0],"°C")}</div>'
     f'<div><div class="wx-label">{icon} {label}</div>'
     f'<div class="wx-sub">Previsão das {start:%Hh}</div>'
     f'<div class="wx-sub">Mín. {fmt(low,"°")} · Máx. {fmt(high,"°")} em 24h</div></div></div>'
     f'<div class="wx-metrics">{metrics_html}</div></div>{range_html}</section>')


def compact_condition(rain,gust):
    if pd.isna(rain):
        return "—"
    if rain >= .2:
        return "Chuva"
    if pd.notna(gust) and gust >= 60:
        return "Rajadas"
    return "Sem chuva¹"


def hourly_table(first,stop):
    rows = []
    previous_day = None
    for i in range(first,stop):
        t = t24.index[i]
        day = t.normalize()
        if day != previous_day:
            name = "Hoje" if day == now.tz_convert(TZ).normalize() else DAYS[day.weekday()]
            rows.append(f'<tr class="wx-date-row"><td colspan="4">{name} · {day:%d/%m}</td></tr>')
            previous_day = day
        amount = r24.iloc[i]
        desc = compact_condition(amount,g24.iloc[i])
        rain_cls = "wx-dry" if pd.notna(amount) and amount == 0 else "wx-rain"
        if pd.notna(amount) and amount >= 5:
            rain_cls = "wx-wet"
        tr_class = ' class="wx-next"' if i == 0 else ''
        rows.append(f'<tr{tr_class}><td class="wx-time">{t:%Hh}</td>'
                    f'<td class="wx-condition">{desc}</td>'
                    f'<td>{fmt(t24.iloc[i],"°")}</td>'
                    f'<td class="{rain_cls}">{fmt(amount,"",1)}</td></tr>')
    return ('<table class="wx-table" aria-label="Previsão horária"><thead><tr>'
            '<th>Hora</th><th>Condição</th><th>Temp.</th><th>mm</th></tr></thead>'
            '<tbody>'+''.join(rows)+'</tbody></table>')


def daily_table():
    rows = []
    short_days = ["Seg","Ter","Qua","Qui","Sex","Sáb","Dom"]
    for i in range(7):
        day = start.normalize()+pd.Timedelta(days=i)
        first = max(day,start)
        hours = int((day+pd.Timedelta(days=1)-first)/H)
        t = interval(T,first,hours)
        r = interval(R,first,hours,rain=True)
        g = interval(G,first,hours)
        rsum,gmax = stat(r,"sum"),stat(g,"max")
        desc = compact_condition(rsum,gmax)
        name = "Hoje*" if day == now.tz_convert(TZ).normalize() else short_days[day.weekday()]
        rain_cls = "wx-dry" if pd.notna(rsum) and rsum == 0 else "wx-rain"
        rows.append(f'<tr><td class="wx-time">{name}<span class="wx-day-date">{day:%d/%m}</span></td>'
                    f'<td class="wx-condition">{desc}</td>'
                    f'<td><span class="wx-low">{fmt(stat(t,"min"),"°")}</span> / '
                    f'<span class="wx-high">{fmt(stat(t,"max"),"°")}</span></td>'
                    f'<td class="{rain_cls}">{fmt(rsum,"",1)}</td></tr>')
    return ('<table class="wx-table wx-week" aria-label="Previsão semanal"><thead><tr>'
            '<th>Dia</th><th>Condição</th><th>Mín./Máx.</th><th>mm</th></tr></thead>'
            '<tbody>'+''.join(rows)+'</tbody></table>')


overview, summary, hourly, compare, audit = st.tabs(["Previsão", "Análise", "Gráficos", "Modelos", "Precisão"])
with overview:
    hour_col,day_col = st.columns(2,gap="large")
    with hour_col:
        st.markdown("**Próximas horas**")
        html(hourly_table(0,8))
        with st.expander("Ver todas as horas restantes"):
            html(hourly_table(8,24))
    with day_col:
        st.markdown("**Próximos 7 dias**")
        html(daily_table())
    html('<div class="wx-note">mm = chuva acumulada no período; * hoje inclui apenas horas futuras completas. '
         '¹ Sem chuva indicada acima do limiar de 0,2 mm, não significa céu aberto. '
         '— = indisponível. Previsões, não medições atuais. '
         'A faixa entre modelos não é intervalo de confiança. '
         'Consulte os <a href="https://alertas2.inmet.gov.br/" target="_blank" rel="noopener">avisos oficiais</a>.</div>')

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
