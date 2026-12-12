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
.block-container{max-width:1320px;padding-top:2rem;padding-bottom:2rem}
.wx-header{display:flex;justify-content:space-between;align-items:end;gap:12px;margin:0 0 10px}
.wx-brand{font-size:.72rem;letter-spacing:.13em;color:#78c6ee;font-weight:700}
.wx-city{font-size:1.75rem;font-weight:700;line-height:1.3}
.wx-update{text-align:right;font-size:.8rem;color:inherit;opacity:.8}
.wx-hero{background:linear-gradient(115deg,#163456 0%,#16466d 60%,#1b526f);color:#f4f9ff;border:1px solid #396486;
 border-radius:18px;padding:20px 24px;display:grid;grid-template-columns:minmax(220px,1fr) minmax(0,1.65fr);gap:20px}
.wx-main{display:flex;flex-direction:column;justify-content:center;min-width:0}
.wx-temp-line{display:flex;align-items:center;gap:18px}.wx-temp{font-size:clamp(3rem,5vw,4.6rem);font-weight:700;letter-spacing:-.06em;line-height:1.12}
.wx-hero-icon{font-size:2.6rem;line-height:1.1}.wx-label{font-size:1.03rem;font-weight:600;margin:2px 0 6px}
.wx-sub{font-size:.8rem;color:#c0d5e8;line-height:1.5}
.wx-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px;align-content:center}
.wx-metric,.wx-hour,.wx-day,.wx-range{background:#152538;color:#eaf3fb;border:1px solid #2a4057;border-radius:12px}
.wx-metric{padding:12px 15px;background:#102e49;border-color:#416581}
.wx-metric small,.wx-hour small,.wx-day small,.wx-range small{display:block;color:#b7cadd;font-size:.76rem;line-height:1.4}
.wx-metric b{font-size:1.42rem;display:block;line-height:1.25;margin-top:3px}
.wx-range{display:flex;align-items:center;justify-content:space-between;gap:14px;padding:12px 16px;margin:4px 0}
.wx-range.wx-warn{border-left:4px solid #e6b96b;background:#2c2926}
.wx-range-title{font-weight:650;font-size:.9rem}.wx-range-value{font-size:1.15rem;font-weight:650;white-space:nowrap;color:#9fd9f7}
.wx-warn .wx-range-value{color:#f4ca84}
.wx-hours{background:#152538;color:#eaf3fb;border:1px solid #2a4057;border-radius:14px;padding:12px 16px}
.wx-hour-group+.wx-hour-group{border-top:1px solid #2a4057;margin-top:9px;padding-top:9px}
.wx-hour-date{font-size:.76rem;font-weight:600;color:#b7cadd;margin-bottom:5px}
.wx-hour-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(57px,1fr));gap:6px}
.wx-hour{min-width:0;text-align:center;padding:5px 2px;background:transparent;border:0;border-radius:8px}
.wx-hour.is-next{background:#203a52}
.wx-hour small{font-size:.76rem;color:#b7cadd;white-space:nowrap}
.wx-hour b{font-size:1.12rem;display:block;line-height:1.25;margin:2px 0 4px;font-variant-numeric:tabular-nums}
.wx-icon{font-size:1.35rem;line-height:1.4}
.wx-hour-rain{font-size:.74rem;color:#a7ddf9;white-space:nowrap;font-variant-numeric:tabular-nums}
.wx-hour-rain.is-dry{color:#a3b5c8}
@media(max-width:760px){.wx-hours{padding:10px}.wx-hour-grid{grid-template-columns:repeat(auto-fit,minmax(45px,1fr));gap:3px}.wx-hour b{font-size:1rem}.wx-hour-rain{font-size:.7rem}}
.wx-days{border:1px solid #2a4057;border-radius:14px;background:#152538;color:#eaf3fb;overflow:hidden}
.wx-day{display:grid;grid-template-columns:1.1fr .35fr .6fr 1.45fr .6fr .95fr .95fr;gap:8px;align-items:center;
 border:none;border-radius:0;border-bottom:1px solid #2a4057;padding:9px 16px;text-align:center}
.wx-day:last-child{border-bottom:0}.wx-day-name{text-align:left;font-weight:600;font-size:.88rem}
.wx-day b{font-size:.99rem;font-variant-numeric:tabular-nums;white-space:nowrap}
.wx-day-head{background:#1a2c42;font-size:.73rem;color:#b7cadd;font-weight:500}
.wx-low{color:#8fc8ed}.wx-high{color:#f4c17e}
.wx-tempbar{height:6px;background:#293d50;border-radius:6px;position:relative;overflow:hidden}
.wx-tempbar span{position:absolute;height:100%;border-radius:6px;background:linear-gradient(90deg,#70b9e9,#f0bf78)}
.wx-day-rain{color:#a7ddf9}.wx-foot{font-size:.76rem;opacity:.8;line-height:1.45;margin:3px 0 8px}
@media(max-width:760px){
 .block-container{padding-top:1.5rem}
 .wx-hero{grid-template-columns:1fr;padding:16px;gap:12px}.wx-temp{font-size:3.4rem}
 .wx-header{align-items:start}.wx-update{max-width:43%;font-size:.7rem}
 .wx-city{font-size:1.4rem}.wx-metric{padding:10px}.wx-metric b{font-size:1.2rem}
 .wx-range{flex-wrap:wrap;gap:6px}
 .wx-day{grid-template-columns:1.15fr .4fr .48fr .48fr 1fr 1fr;padding:9px 8px;gap:5px}
 .wx-tempbar,.wx-bar-head{display:none}.wx-day b{font-size:.85rem}
 .wx-day-name{font-size:.78rem}.wx-day small{font-size:.69rem}.wx-day .wx-icon{font-size:1.15rem}
}
@media(max-width:360px){.wx-day{padding:7px 4px;gap:3px}.wx-day b{font-size:.75rem}}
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

# Header, forecast hero and the four most useful weather variables.
html(f'<div class="wx-header"><div><div class="wx-brand">WEATHER PRO · MULTIMODELOS</div>'
     f'<div class="wx-city">Ajuricaba / RS</div></div><div class="wx-update">'
     f'Coleta: {localtime(generated)}<br>{len(payload.get("models", []))} modelos recebidos · Brasília</div></div>')

metrics = [("Chuva · 24h", fmt(rain24," mm",1)), ("Rajada máxima · 24h",fmt(gust24," km/h")),
           ("Umidade · próxima hora",fmt(u24.iloc[0],"%")),("Vento · próximo horário",fmt(w24.iloc[0]," km/h"))]
metrics_html = ''.join(f'<div class="wx-metric"><small>{k}</small><b>{v}</b></div>' for k,v in metrics)
html(f'<div class="wx-hero"><div class="wx-main">'
     f'<div class="wx-sub">PREVISÃO · {start:%d/%m às %Hh}</div>'
     f'<div class="wx-temp-line"><div class="wx-temp">{fmt(t24.iloc[0],"°C")}</div>'
     f'<div class="wx-hero-icon">{icon}</div></div><div class="wx-label">{label}</div>'
     f'<div class="wx-sub">Mín. {fmt(low,"°")} · Máx. {fmt(high,"°")} nas próximas 24h completas</div>'
     f'</div><div class="wx-grid">{metrics_html}</div></div>')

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
st.caption("Dados previstos, não medições atuais. Ícones indicam chuva ou vento; a nebulosidade ainda não é coletada. Consulte os avisos oficiais.")

st.subheader("Previsão horária · 24h")
# Group by local date, so the date is shown only once per group.
hour_groups = {}
for i,t in enumerate(t24.index):
    ic,desc = condition(r24.iloc[i],g24.iloc[i])
    amount = r24.iloc[i]
    rain_cls = "wx-hour-rain is-dry" if pd.notna(amount) and amount == 0 else "wx-hour-rain"
    card_cls = "wx-hour is-next" if i == 0 else "wx-hour"
    hour_groups.setdefault(t.normalize(), []).append(
        f'<div class="{card_cls}"><small>{t:%Hh}</small>'
        f'<div class="wx-icon" title="{desc}" aria-label="{desc}">{ic}</div>'
        f'<b>{fmt(t24.iloc[i],"°")}</b>'
        f'<div class="{rain_cls}">{fmt(amount," mm",1)}</div></div>'
    )
groups_html = []
for day, items in hour_groups.items():
    name = "Hoje" if day == now.tz_convert(TZ).normalize() else DAYS[day.weekday()]
    groups_html.append(
        f'<div class="wx-hour-group"><div class="wx-hour-date">{name} · {day:%d/%m}</div>'
        f'<div class="wx-hour-grid">{"".join(items)}</div></div>'
    )
html('<div class="wx-hours">'+''.join(groups_html)+'</div>')
st.caption("Temperatura e chuva por hora (mm). Mais informações na aba Gráficos.")

st.subheader("Previsão · 7 dias")
daily_data = []
for i in range(7):
    day = start.normalize()+pd.Timedelta(days=i)
    first = max(day,start)
    hours = int((day+pd.Timedelta(days=1)-first)/H)
    t = interval(T,first,hours); r = interval(R,first,hours,rain=True); g = interval(G,first,hours)
    rsum, gmax = stat(r,"sum"),stat(g,"max")
    ic,desc = condition(rsum,gmax)
    name = "Hoje*" if day == now.tz_convert(TZ).normalize() else DAYS[day.weekday()]
    daily_data.append((day,name,stat(t,"min"),stat(t,"max"),rsum,gmax,ic,desc))
valid_t = [value for row in daily_data for value in row[2:4] if pd.notna(value)]
scale_lo = min(valid_t) if valid_t else 0
scale_hi = max(valid_t) if valid_t else 1
scale_span = max(1,scale_hi-scale_lo)
cards = ['<div class="wx-day wx-day-head"><span>Dia</span><span>Tempo</span><span>Mín.</span>'
         '<span class="wx-bar-head">Faixa térmica</span><span>Máx.</span><span>Chuva</span><span>Rajada</span></div>']
for day,name,mn,mx,rsum,gmax,ic,desc in daily_data:
    left = 100*(mn-scale_lo)/scale_span if pd.notna(mn) and pd.notna(mx) else 0
    width = min(100-left,max(1,100*(mx-mn)/scale_span)) if pd.notna(mn) and pd.notna(mx) else 0
    cards.append(f'<div class="wx-day"><div class="wx-day-name">{name}<small>{day:%d/%m}</small></div>'
                 f'<div class="wx-icon" title="{desc}" aria-label="{desc}">{ic}</div>'
                 f'<b class="wx-low">{fmt(mn,"°")}</b><div class="wx-tempbar"><span style="left:{left:.1f}%;width:{width:.1f}%"></span></div>'
                 f'<b class="wx-high">{fmt(mx,"°")}</b><b class="wx-day-rain">{fmt(rsum," mm",1)}</b>'
                 f'<b>{fmt(gmax," km/h")}</b></div>')
html('<div class="wx-days">'+''.join(cards)+'</div>')
st.caption("* Hoje inclui somente as horas futuras completas. A faixa térmica utiliza a mesma escala para os sete dias. Dados incompletos aparecem como —.")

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
