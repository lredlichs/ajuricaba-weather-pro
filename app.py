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
.block-container{max-width:1120px;padding-top:1.75rem;padding-bottom:2rem}
.wx-header{display:flex;justify-content:space-between;align-items:start;gap:12px;margin-bottom:4px}
.wx-brand{font-size:.72rem;letter-spacing:.1em;color:#85b9d9;font-weight:650}
.wx-city{font-size:1.55rem;font-weight:700;line-height:1.3}
.wx-update{text-align:right;font-size:.75rem;color:#aebfd2;line-height:1.5}
.wx-overview{border-bottom:1px solid #293c50;padding:8px 0 14px}
.wx-now{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.wx-temp{font-size:2.5rem;line-height:1.1;font-weight:650;letter-spacing:-.04em}
.wx-hero-icon{font-size:1.7rem}
.wx-label{font-size:.98rem;font-weight:550}
.wx-sub{font-size:.78rem;color:#aebfd2}
.wx-metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-top:15px}
.wx-metric{min-width:0}.wx-metric small{display:block;color:#aebfd2;font-size:.77rem}
.wx-metric b{font-size:1.12rem;font-weight:600;white-space:nowrap}
.wx-range{display:flex;align-items:center;justify-content:space-between;gap:12px;border-bottom:1px solid #293c50;padding:5px 0 10px}
.wx-range-title{font-size:.85rem;font-weight:600}.wx-range small{display:block;font-size:.74rem;color:#aebfd2}
.wx-range-value{font-size:.95rem;font-weight:600;white-space:nowrap;color:#a7ddf9}
.wx-warn .wx-range-title,.wx-warn .wx-range-value{color:#f4ca84}
.wx-table{width:100%;border-collapse:collapse;table-layout:auto;font-variant-numeric:tabular-nums;font-size:.86rem;color:#eaf3fb}
.wx-table th{font-size:.73rem;color:#aebfd2;font-weight:500;text-align:right;padding:8px 7px;border-bottom:1px solid #3a4d60;white-space:nowrap}
.wx-table td{padding:8px 7px;text-align:right;border-bottom:1px solid #263647;white-space:nowrap;line-height:1.4}
.wx-table th:first-child,.wx-table td:first-child{text-align:left}
.wx-table th:nth-child(2),.wx-table td:nth-child(2){text-align:center}
.wx-table tr:last-child td{border-bottom:0}
.wx-table .wx-date-row td{text-align:left;padding:6px 7px;background:#152538;color:#aebfd2;font-size:.73rem;font-weight:600}
.wx-table .wx-time{font-weight:550}.wx-table .wx-condition{font-size:1rem}
.wx-table .wx-rain{color:#a7ddf9}.wx-table .wx-dry{color:#aebfd2}
.wx-table .wx-minmax{font-weight:550}.wx-table .wx-low{color:#a0c5e1}.wx-table .wx-high{color:#e9c28a}
.wx-table .wx-next td{background:#152538}
.wx-table .wx-day-date{display:block;font-size:.7rem;color:#aebfd2;line-height:1.15}
@media(max-width:760px){
 .block-container{padding-top:1.4rem}
 .wx-city{font-size:1.35rem}.wx-update{max-width:45%;font-size:.7rem}
 .wx-temp{font-size:2.2rem}.wx-metrics{grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}
 .wx-range{flex-wrap:wrap;gap:4px}
 .wx-table{font-size:.82rem}.wx-table td,.wx-table th{padding:7px 5px}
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

# Compact summary, with no separate metric cards.
html(f'<div class="wx-header"><div><div class="wx-brand">WEATHER PRO · MULTIMODELOS</div>'
     f'<div class="wx-city">Ajuricaba / RS</div></div><div class="wx-update">'
     f'Coleta: {localtime(generated)}<br>{len(payload.get("models", []))} modelos · Brasília</div></div>')
metrics = [("Chuva 24h",fmt(rain24," mm",1)),("Umidade",fmt(u24.iloc[0],"%")),
           ("Vento",fmt(w24.iloc[0]," km/h")),("Rajada máx. 24h",fmt(gust24," km/h"))]
metrics_html = ''.join(f'<div class="wx-metric"><small>{k}</small><b>{v}</b></div>' for k,v in metrics)
html(f'<div class="wx-overview"><div class="wx-now"><div class="wx-temp">{fmt(t24.iloc[0],"°C")}</div>'
     f'<div class="wx-hero-icon" aria-label="{label}">{icon}</div><div><div class="wx-label">{label}</div>'
     f'<div class="wx-sub">Previsão {start:%d/%m às %Hh} · Mín. {fmt(low,"°")} / Máx. {fmt(high,"°")} em 24h</div></div></div>'
     f'<div class="wx-metrics">{metrics_html}</div></div>')

# Show model disagreement without presenting it as a calibrated confidence interval.
rm24 = matrix["precipitation"].reindex(r24.index)
totals24 = rm24.sum(min_count=24).dropna()
if len(totals24) >= 2:
    rmin, rmax, rmedian = totals24.min(), totals24.max(), totals24.median()
    spread = rmax-rmin
    large = spread >= max(20.0, rmedian)
    cls = "wx-range wx-warn" if large else "wx-range"
    heading = "Grande divergência entre modelos" if large else "Comparação de chuva entre modelos"
    html(f'<div class="{cls}"><div><div class="wx-range-title">{heading}</div>'
         f'<small>{len(totals24)} modelos com 24h completas · mediana {fmt(rmedian," mm",1)} · não é intervalo de confiança</small></div>'
         f'<div class="wx-range-value">{fmt(rmin,"",1)}–{fmt(rmax," mm",1)}</div></div>')
else:
    html('<div class="wx-range"><div><div class="wx-range-title">Comparação de chuva indisponível</div>'
         '<small>São necessárias pelo menos duas fontes com 24 horas completas.</small></div></div>')
st.caption("Previsões, não medições atuais. Ícones indicam chuva/vento; consulte os avisos oficiais.")

def hourly_table(first, stop):
    rows = []
    previous_day = None
    for i in range(first,stop):
        t = t24.index[i]
        day = t.normalize()
        if day != previous_day:
            name = "Hoje" if day == now.tz_convert(TZ).normalize() else DAYS[day.weekday()]
            rows.append(f'<tr class="wx-date-row"><td colspan="4">{name} · {day:%d/%m}</td></tr>')
            previous_day = day
        ic,desc = condition(r24.iloc[i],g24.iloc[i])
        amount = r24.iloc[i]
        rain_cls = "wx-dry" if pd.notna(amount) and amount == 0 else "wx-rain"
        tr_class = ' class="wx-next"' if i == 0 else ''
        rows.append(f'<tr{tr_class}><td class="wx-time">{t:%Hh}</td>'
                    f'<td class="wx-condition" title="{desc}" aria-label="{desc}">{ic}</td>'
                    f'<td>{fmt(t24.iloc[i],"°")}</td>'
                    f'<td class="{rain_cls}">{fmt(amount,"",1)}</td></tr>')
    return ('<table class="wx-table" aria-label="Previsão horária"><thead><tr>'
            '<th>Hora</th><th>Tempo</th><th>Temp.</th><th>Chuva (mm)</th></tr></thead>'
            '<tbody>'+''.join(rows)+'</tbody></table>')


def daily_table():
    rows = []
    for i in range(7):
        day = start.normalize()+pd.Timedelta(days=i)
        first = max(day,start)
        hours = int((day+pd.Timedelta(days=1)-first)/H)
        t = interval(T,first,hours)
        r = interval(R,first,hours,rain=True)
        g = interval(G,first,hours)
        rsum,gmax = stat(r,"sum"),stat(g,"max")
        ic,desc = condition(rsum,gmax)
        name = "Hoje*" if day == now.tz_convert(TZ).normalize() else DAYS[day.weekday()]
        rain_cls = "wx-dry" if pd.notna(rsum) and rsum == 0 else "wx-rain"
        rows.append(f'<tr><td class="wx-time">{name}<span class="wx-day-date">{day:%d/%m}</span></td>'
                    f'<td class="wx-condition" title="{desc}" aria-label="{desc}">{ic}</td>'
                    f'<td class="wx-minmax"><span class="wx-low">{fmt(stat(t,"min"),"°")}</span> / '
                    f'<span class="wx-high">{fmt(stat(t,"max"),"°")}</span></td>'
                    f'<td class="{rain_cls}">{fmt(rsum,"",1)}</td></tr>')
    return ('<table class="wx-table" aria-label="Previsão semanal"><thead><tr>'
            '<th>Dia</th><th>Tempo</th><th>Mín. / Máx.</th><th>Chuva (mm)</th></tr></thead>'
            '<tbody>'+''.join(rows)+'</tbody></table>')


hour_col, day_col = st.columns(2, gap="large")
with hour_col:
    st.subheader("Próximas horas")
    html(hourly_table(0,8))
    with st.expander("Ver as demais 16 horas"):
        html(hourly_table(8,24))
    st.caption("Chuva acumulada na hora iniciada no horário exibido.")
with day_col:
    st.subheader("Próximos 7 dias")
    html(daily_table())
    st.caption("* Hoje: apenas horas futuras completas. — = dados indisponíveis.")


summary, hourly, compare, audit = st.tabs(["Análise do tempo", "Gráficos", "Modelos", "Precisão e fontes"])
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
