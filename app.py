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
.block-container{max-width:1160px;padding-top:2rem;padding-bottom:3rem}
.wx-hero{background:linear-gradient(130deg,#102b50,#195d91 65%,#378db4);color:white;
 padding:28px;border-radius:24px;margin:12px 0 18px;box-shadow:0 8px 24px #12345626}
.wx-city{font-size:1.65rem;font-weight:700}.wx-temp{font-size:clamp(3.2rem,8vw,5rem);font-weight:700;line-height:1.15}
.wx-sub{font-size:.88rem;opacity:.9}.wx-label{font-size:1.15rem;font-weight:600;margin:6px 0}
.wx-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:18px}
.wx-metric,.wx-hour,.wx-day{background:#f1f6fb;color:#16324e;border:1px solid #dce7f1;border-radius:15px;padding:14px}
.wx-metric small,.wx-hour small,.wx-day small{display:block;color:#48647c;font-size:.78rem}
.wx-metric b{font-size:1.4rem;display:block;margin-top:4px}
.wx-hours{display:flex;gap:8px;overflow-x:auto;padding:4px 0 12px}
.wx-hour{min-width:94px;text-align:center;flex-shrink:0;padding:12px 8px}
.wx-hour b{font-size:1.35rem;display:block;margin:4px 0}
.wx-icon{font-size:1.6rem;line-height:1.5}
.wx-days{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px;margin-bottom:12px}
.wx-day{text-align:center;padding:12px 6px}.wx-day b{display:block;font-size:1.05rem;margin:4px 0}
.wx-day small{margin:4px 0}.wx-low{color:#246b9b}.wx-high{color:#b64a25}
@media(max-width:900px){.wx-days{grid-template-columns:repeat(4,minmax(0,1fr))}}
@media(max-width:600px){.wx-grid,.wx-days{grid-template-columns:repeat(2,minmax(0,1fr))}.wx-hero{padding:20px}.block-container{padding-top:1rem}}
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

html(f'<div class="wx-hero"><div class="wx-city">Ajuricaba / RS</div>'
     f'<div class="wx-sub">WEATHER PRO · Previsão multimodelos</div>'
     f'<div class="wx-temp">{fmt(t24.iloc[0], "°C")}</div>'
     f'<div class="wx-label">{icon} {label}</div>'
     f'<div>Próxima hora: {start:%d/%m às %Hh} · Mín. {fmt(low,"°")} · Máx. {fmt(high,"°")} nas próximas 24h</div>'
     f'<div class="wx-sub">Coleta: {localtime(generated)} · {len(payload.get("models", []))} modelos recebidos</div></div>')
metrics = [("🌧️ Chuva 24h", fmt(rain24," mm",1)), ("💨 Rajada máxima 24h",fmt(gust24," km/h")),
           ("💧 Umidade próxima hora",fmt(u24.iloc[0],"%")),("🌬️ Vento próximo horário",fmt(w24.iloc[0]," km/h"))]
html('<div class="wx-grid">' + ''.join(f'<div class="wx-metric"><small>{k}</small><b>{v}</b></div>' for k,v in metrics) + '</div>')
st.caption("Temperatura e demais condições são previstas, não observações em tempo real. Os ícones representam chuva/vento, não nebulosidade. Não substitui avisos oficiais.")

st.subheader("Próximas 24 horas")
prob = interval(R,start,24,rain=True,name="rain_probability")
cards = []
for i,t in enumerate(t24.index):
    ic,_ = condition(r24.iloc[i],g24.iloc[i])
    probability = fmt(prob.iloc[i]*100,"%") if pd.notna(prob.iloc[i]) else "—"
    cards.append(f'<div class="wx-hour"><small>{t:%d/%m · %Hh}</small><div class="wx-icon">{ic}</div>'
                 f'<b>{fmt(t24.iloc[i],"°")}</b><small>Chuva {fmt(r24.iloc[i]," mm",1)}</small>'
                 f'<small>Prob. {probability}</small><small>Raj. {fmt(g24.iloc[i]," km/h")}</small></div>')
html('<div class="wx-hours">'+''.join(cards)+'</div>')
st.caption("Chuva de cada cartão corresponde à hora que começa no horário indicado. Probabilidade horária só aparece quando calibrada; — = indisponível.")

st.subheader("Previsão para 7 dias")
cards = []
for i in range(7):
    day = start.normalize()+pd.Timedelta(days=i)
    first = max(day,start)
    hours = int((day+pd.Timedelta(days=1)-first)/H)
    t = interval(T,first,hours); r = interval(R,first,hours,rain=True); g = interval(G,first,hours)
    rsum, gmax = stat(r,"sum"),stat(g,"max")
    ic,desc = condition(rsum,gmax)
    name = "Hoje*" if day == now.tz_convert(TZ).normalize() else DAYS[day.weekday()]
    cards.append(f'<div class="wx-day"><small>{name} · {day:%d/%m}</small><div class="wx-icon">{ic}</div>'
                 f'<b><span class="wx-low">{fmt(stat(t,"min"),"°")}</span> / <span class="wx-high">{fmt(stat(t,"max"),"°")}</span></b>'
                 f'<small>{desc}</small><small>Chuva {fmt(rsum," mm",1)}</small><small>Raj. {fmt(gmax," km/h")}</small></div>')
html('<div class="wx-days">'+''.join(cards)+'</div>')
st.caption("* Hoje: somente horas futuras completas. Mínima, máxima e chuva ficam indisponíveis se faltarem horas do período.")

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
