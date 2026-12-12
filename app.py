"""Ajuricaba Weather PRO — transparent, non-commercial weather research dashboard."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import streamlit as st
from engine import MODELS, VARIABLES, TZ, collect_models, forecast
from collect import read_json, frame_payload

st.set_page_config(page_title="Ajuricaba Weather PRO", page_icon="🌦️", layout="wide")
DATA = Path("data")
now = pd.Timestamp.now(tz="UTC")


def localtime(t):
    try:
        return pd.Timestamp(t).tz_convert(TZ).strftime("%d/%m/%Y às %H:%M")
    except Exception:
        return "Indisponível"


def frame(rows):
    if not rows:
        return pd.DataFrame(index=pd.DatetimeIndex([], tz=TZ, name="Horário"))
    out = pd.DataFrame(rows)
    out.index = pd.DatetimeIndex(pd.to_datetime(out.pop("time"), utc=True)).tz_convert(TZ)
    out.index.name = "Horário"
    return out.sort_index()


def nfmt(x, unit="", decimals=0):
    return f"{x:.{decimals}f}{unit}" if pd.notna(x) else "—"


@st.cache_data(ttl=1800, show_spinner=False)
def live():
    models, errors = collect_models()
    issued = pd.Timestamp.now(tz="UTC")
    out, matrices = forecast(models, read_json(DATA/"calibration.json"), issued)
    return {"generated_utc": issued.isoformat(), "models": list(models),
            "forecast": {v: frame_payload(df) for v,df in out.items()},
            "comparison": {v: frame_payload(df) for v,df in matrices.items()},
            "live_errors": errors}


def window(f, start, end):
    if f.empty:
        return f
    return f.loc[(f.index >= start) & (f.index < end)]


def series(f, name):
    return f[name] if name in f else pd.Series(dtype=float)


def total(f):
    s = series(f,"consensus")
    return s.sum(min_count=len(f)) if len(f) else np.nan


st.title("Ajuricaba Weather PRO")
st.caption("Ajuricaba • Rio Grande do Sul • Estação de referência B843 • Horário de Brasília")
st.caption("Previsão experimental multimodelos. Não substitui avisos meteorológicos oficiais.")
diag = read_json(DATA/"diagnostics.json")
cal = read_json(DATA/"calibration.json")
payload = read_json(DATA/"latest.json")
if not payload or now-pd.Timestamp(payload["generated_utc"]) > pd.Timedelta(hours=8):
    with st.spinner("Consultando modelos disponíveis..."):
        try:
            candidate = live()
            if candidate.get("forecast") and any(candidate["forecast"].values()):
                payload = candidate
        except Exception as e:
            st.warning(f"Consulta direta indisponível: {e}")

if not payload or not payload.get("forecast"):
    st.error("Ainda não há previsões disponíveis. A coleta inicial depende das APIs meteorológicas.")
    if diag:
        st.json(diag)
    st.stop()

generated = pd.Timestamp(payload["generated_utc"])
age = (now-generated).total_seconds()/3600
st.caption(f"Coleta: {localtime(generated)} • {len(payload.get('models',[]))} modelos recebidos • dados dos modelos via Open-Meteo")
if age > 12:
    st.error(f"Dados desatualizados ({age:.1f} horas). Não use como previsão atual.")
elif age > 8:
    st.warning("Dados com mais de oito horas. A atualização mais recente pode ter falhado.")

f = {v:frame(payload["forecast"].get(v,[])) for v in VARIABLES}
matrix = {v:frame(payload.get("comparison",{}).get(v,[])) for v in VARIABLES}
start = now.ceil("h").tz_convert(TZ)
end = start+pd.Timedelta(hours=24)
t24 = window(f["temperature_2m"],start,end)
r24 = window(f["precipitation"],start,end)
g24 = window(f["wind_gusts_10m"],start,end)
h24 = window(f["relative_humidity_2m"],start,end)
tc = series(t24,"consensus")
rc = series(r24,"consensus")
gc = series(g24,"consensus")
complete_rain = len(r24)==24 and rc.notna().sum()==24
c1,c2,c3,c4 = st.columns(4)
c1.metric("Temperatura prevista (próx. hora)",nfmt(tc.iloc[0] if len(tc) and tc.index[0]==start else np.nan," °C",1))
c2.metric("Máxima próximas 24h",nfmt(tc.max()," °C",1) if tc.notna().sum()==24 else "—")
c3.metric("Chuva próximas 24h",nfmt(rc.sum()," mm",1) if complete_rain else "—")
c4.metric("Rajada máxima próximas 24h",nfmt(gc.max()," km/h") if gc.notna().sum()==24 else "—")

st.subheader("Análise automática das próximas 24 horas")
if complete_rain:
    r = rc.sum()
    wet = rc[rc>=.2]
    if r>=.2 and len(wet):
        st.write(f"O consenso estima {r:.1f} mm. Horários com indicação de precipitação: de {wet.index[0]:%d/%m %Hh} a {wet.index[-1]:%d/%m %Hh} (não necessariamente contínua).")
        peak=rc.idxmax()
        st.write(f"Maior intensidade horária estimada: {rc.max():.1f} mm na hora encerrada às {peak:%d/%m %Hh}.")
    else:
        st.write(f"O consenso indica pouca ou nenhuma precipitação ({r:.1f} mm). Isso não exclui chuva localizada.")
    rm=window(matrix["precipitation"],start,end)
    if not rm.empty and len(rm)==24:
        totals=rm.sum(min_count=24).dropna()
        if len(totals)>=2:
            st.write(f"Acumulados individuais dos modelos: {totals.min():.1f} a {totals.max():.1f} mm. A diferença indica divergência entre modelos, não um intervalo probabilístico.")
else:
    st.warning("Cobertura horária insuficiente para calcular o acumulado de chuva das próximas 24 horas.")
if gc.notna().sum() and gc.max()>=60:
    st.warning("O consenso indica rajadas elevadas. Consulte os avisos oficiais; o algoritmo ainda não avalia tempestades severas.")
if not r24.empty and "families" in r24:
    st.caption(f"Famílias de modelagem representadas por hora: {int(r24.families.min())}–{int(r24.families.max())}. Modelos podem ser correlacionados mesmo entre instituições; contagem não mede probabilidade.")
if not cal.get("groups"):
    st.info("Previsão inicial por consenso entre famílias de modelos. A superioridade sobre modelos individuais ainda não foi comprovada.")
else:
    st.info("Ajustes históricos são usados apenas quando aprovados no backtest retrospectivo e quando os modelos necessários estão presentes. Desempenho futuro ainda precisa ser acompanhado.")

daily, hourly, compare, audit = st.tabs(["7 dias","Por hora","Comparar modelos","Precisão e fontes"])
with daily:
    st.caption("Dias locais; hoje inclui apenas as horas futuras. Precipitação horária é atribuída ao intervalo que termina no horário indicado.")
    records=[]
    for d in range(7):
        day=start.normalize()+pd.Timedelta(days=d)
        nxt=day+pd.Timedelta(days=1)
        expected=int((nxt-max(day,start)).total_seconds()/3600)
        if expected<=0: continue
        t=series(window(f["temperature_2m"],max(day,start),nxt),"consensus")
        # precipitation ending at midnight belongs to the previous day
        rain=series(window(f["precipitation"],max(day+pd.Timedelta(hours=1),start),nxt+pd.Timedelta(hours=1)),"consensus")
        expected_rain=int((nxt+pd.Timedelta(hours=1)-max(day+pd.Timedelta(hours=1),start)).total_seconds()/3600)
        g=series(window(f["wind_gusts_10m"],max(day,start),nxt),"consensus")
        records.append({"Dia":day.strftime("%d/%m")+(" (restante)" if d==0 else ""),
                        "Mín. °C":round(t.min(),1) if t.notna().sum()==expected else None,
                        "Máx. °C":round(t.max(),1) if t.notna().sum()==expected else None,
                        "Chuva mm":round(rain.sum(),1) if expected_rain>0 and rain.notna().sum()==expected_rain else None,
                        "Rajada km/h":round(g.max(),1) if g.notna().sum()==expected else None})
    st.dataframe(pd.DataFrame(records),hide_index=True,use_container_width=True)
with hourly:
    variable=st.selectbox("Variável",list(VARIABLES),format_func=VARIABLES.get,key="hourly")
    hours=st.slider("Horas à frente",24,168,72,24)
    subset=window(f[variable],start,start+pd.Timedelta(hours=hours))
    if not subset.empty:
        plot=subset[["consensus","minimum","maximum"]].rename(columns={"consensus":"Consenso","minimum":"Menor modelo bruto","maximum":"Maior modelo bruto"})
        if variable=="precipitation":
            st.bar_chart(plot[["Consenso"]])
        else:
            st.line_chart(plot)
        cols=["consensus","minimum","maximum","models","families","status"]
        if variable=="precipitation" and subset.rain_probability.notna().any():
            subset=subset.assign(probability_percent=subset.rain_probability*100)
            cols.append("probability_percent")
            st.caption("Probabilidade horária de chuva ≥ 0,2 mm, calibrada em histórico quando disponível; não é probabilidade diária.")
        st.dataframe(subset[cols].rename(columns={"consensus":"Consenso","minimum":"Mín. bruto","maximum":"Máx. bruto","models":"Modelos","families":"Famílias","status":"Método","probability_percent":"Prob. chuva (%)"}),use_container_width=True)
    else: st.info("Sem dados válidos para esta variável.")
with compare:
    v=st.selectbox("Comparar",list(VARIABLES),format_func=VARIABLES.get,key="compare")
    comp=window(matrix[v],start,start+pd.Timedelta(hours=72))
    if not comp.empty:
        comp=comp.rename(columns={m:MODELS[m][0] for m in MODELS})
        if not f[v].empty:
            comp["Consenso"]=f[v]["consensus"].reindex(comp.index)
        st.line_chart(comp)
        st.dataframe(comp,use_container_width=True)
    else: st.info("Sem comparação disponível.")
    st.caption("Cada modelo é consultado individualmente. Ausências não são preenchidas com zeros.")
with audit:
    st.write("**Estação de referência:** INMET B843 (-28,2208, -53,6736; 416 m).")
    st.write("**Última calibração:**",localtime(cal.get("generated_utc")))
    if cal.get("groups"):
        lead=st.selectbox("Antecedência histórica", [1,3,5,7],format_func=lambda n:f"{n} dia(s)")
        v=st.selectbox("Variável avaliada",list(VARIABLES),format_func=VARIABLES.get,key="audit")
        spec=cal["groups"].get(f"{lead}:{v}")
        if spec:
            table=pd.DataFrame.from_dict(spec["test_scores"],orient="index")
            st.dataframe(table,use_container_width=True)
            st.caption("Mesmas horas para todos os modelos. MAE/RMSE menores são melhores; viés próximo de zero; CSI maior é melhor.")
            st.write("Pesos selecionados na validação:",{MODELS[m][0]:round(w,3) for m,w in spec["weights"].items()})
            st.write("Ajuste aprovado para uso experimental:", "Sim" if spec.get("approved_for_operation") else "Não")
            if spec.get("selected_method"):
                st.write("**Método escolhido na validação:**",spec["selected_method"])
                st.write(f"Amostra de treinamento: {spec['train_n']} horas • Validação: {spec['validation_n']} horas • Teste retrospectivo: {spec['test_n']} horas, em {spec['test_days']} dias.")
                improvement=spec.get("test_improvement_vs_all_pct")
                if improvement is not None:
                    st.metric("Redução de MAE vs. consenso de todas as fontes",f"{improvement:+.1f}%")
                st.write("Melhor modelo individual na validação:",spec.get("best_individual_on_validation","—"))
                st.write("Algoritmo superou esse modelo no teste retrospectivo:", "Sim" if spec.get("beats_validation_best_model_on_test") else "Não")
                if spec.get("validation_candidates"):
                    st.bar_chart(pd.Series(spec["validation_candidates"],name="MAE na validação"))
                if spec.get("common_fraction"):
                    st.caption("Cobertura comum das horas observadas (treino / validação / teste): " + " / ".join(f"{100*spec['common_fraction'][k]:.0f}%" for k in ("train","validation","test")))
                st.caption("A seleção de fontes considera disponibilidade, não desempenho no período final. A aprovação retrospectiva não comprova desempenho prospectivo.")
            if spec.get("probability"):
                ps=spec["probability"]
                st.write(f"Brier no período de teste: {ps['test_brier']:.3f}; referência climatológica: {ps['test_climatology_brier']:.3f}. Menor é melhor.")
        else: st.info("Amostra comum insuficiente para esta variável/antecedência.")
        st.json(cal.get("periods",{}))
    else: st.warning("Ainda não há backtest local com amostra suficiente.")
    with st.expander("Diagnóstico de coleta, erros e cobertura"):
        st.json(diag)
        if payload.get("live_errors"): st.json(payload["live_errors"])
    st.markdown("[Open-Meteo](https://open-meteo.com/) · [INMET — dados históricos](https://portal.inmet.gov.br/dadoshistoricos) · [Avisos oficiais INMET](https://alertas2.inmet.gov.br/) · [Defesa Civil RS](https://www.defesacivil.rs.gov.br/)")
