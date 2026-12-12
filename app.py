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
