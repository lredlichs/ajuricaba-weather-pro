# Ajuricaba Weather PRO

Painel meteorológico de Ajuricaba/RS, em duas abas: condições observadas da Linha 26 (SIMAGRORS064, estação principal) e INMET B843 (consulta), previsão de sete dias com ICON, GFS e ECMWF IFS via Open-Meteo, mais chuva regional do WRF do CPTEC/INPE e detalhes horários ao selecionar um dia. Não é um serviço oficial de alertas.

## Executar

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -p 'test_*.py' -v
python -m unittest -v test_local_weather_display.py test_line26_live.py
python collect.py
streamlit run app.py
```

Streamlit Community Cloud: branch main, app.py, Python 3.12.

## Fontes e atualizações

- Linha 26: republicação pública do WeatherLink em https://www.estacoesrs.com/estacoes, ou API WeatherLink v2 quando houver credenciais autorizadas. A tela consulta a fonte a cada dez minutos enquanto aberta. A hora da medição e sua idade são exibidas; a temperatura e umidade atrasadas por mais de 30 minutos não são apresentadas como atuais.
- INMET B843: observações oficiais horárias distribuídas pelo WIS2 (cache público NOAA / Met Office), sem token, identificador WIGOS 0-76-0-4300208000000644. Decodificação BUFR com ecCodes, consulta a cada dez minutos com painel aberto, reutilização de arquivos válidos por ETag em memória. A chuva acumulada do dia soma exclusivamente horas completas desde meia-noite local; qualquer lacuna torna o total indisponível. Temperatura/umidade e chuva horária são ocultadas se a leitura tiver mais de 120 minutos. O comparativo diário usa a mesma fonte, de forma independente do painel.
- Previsão: ICON Global, GFS Global e ECMWF IFS HRES (9 km); chuva separada por modelo, sem média na interface. Nebulosidade complementar para ícones.
- WRF CPTEC/INPE (7 km): chuva horária e totais por período e dia na janela de sete dias. A coleta programada baixa só o campo GRIB indexado de precipitação de cada horário. Usa o ponto mais próximo de Ajuricaba e subtrai acumulados consecutivos da mesma rodada. Horas sem os dois extremos aparecem como traço; o acumulado do restante de hoje pode ser consultado diretamente quando a coleta ainda não tiver fechado a janela.
- ECMWF ENS: IFS 0,25° global, 51 membros, via Ensemble API do Open-Meteo. Probabilidade bruta de superar 1, 10, 25 ou 50 mm no período: soma das horas por membro e fração de membros que superam o limiar; somente períodos completos com todos os 51 membros. Correção numérica explícita: valores entre -0,1 e 0 mm são limitados a zero (a API retornou -0,03/-0,07 mm); negativos maiores e dados ausentes continuam inválidos. A quantidade de correções é registrada no diagnóstico. Não entra no ranking. A tela semanal mostra >10 mm, os detalhes mostram os quatro limiares. Hoje considera somente horas futuras.
- O GitHub Actions mantém os snapshots atuais da previsão e nebulosidade e um registro diário compacto de verificação. Uma rotina unificada atualiza previsões, ensemble, nebulosidade e comparação a cada duas horas, com duas execuções adicionais próximas da meia-noite local. Agendamentos do GitHub Actions podem sofrer atrasos; a coleta tenta recuperar as horas de hoje e ontem, e exibe o horário da última atualização.
- Horários em America/Sao_Paulo na tela. A chuva horária prevista refere-se ao intervalo que termina na hora indicada.
- Dados indisponíveis aparecem como traço, não zero. A republicação pública pode ter atraso.

### WeatherLink opcional

Somente com autorização da estação, configurar no Streamlit Secrets:

```toml
[weatherlink]
api_key = "..."
api_secret = "..."
```

Nunca incluir credenciais no código.

## Comparação e ranking

A referência exclusiva é a L26/SIMAGRORS064; a IB permanece como observação independente. A migração do esquema 1 preserva todas as medições antigas e as previsões originais, mas não converte totais da IB em totais L26.

- O ranking usa os mesmos dias fechados da Linha 26 com previsões dos quatro modelos (ICON, GFS, ECMWF e WRF) disponíveis antes da meia-noite local. Quando há recuperação de arquivo, `data/wrf_archive.json` registra a rodada, a janela e o horário da fonte para conferir se ela já estava disponível no corte original.
- Fechamento da L26: a partir das leituras publicadas em dias consecutivos pela mesma estação, subtrai-se o acumulado diário dos acumuladores mensal e anual para recuperar os valores à meia-noite. A diferença dos dois baselines precisa coincidir exatamente na precisão publicada, ser não negativa e não ser menor que o último subtotal conhecido. Guardam-se as duas leituras e a origem. Viradas de mês, reinícios, falta de dados e divergências ficam pendentes de confirmação por histórico. Trata-se de um total derivado dos contadores da estação, não de uma medição horária independente.
- Ranking dos últimos 30 dias válidos: MAE (menor é melhor), desempate pelo menor RMSE; viés médio em mm (positivo = excesso). Empates reais são mantidos. A amostra é preliminar antes de 30 dias válidos. MAE em dias chuvosos (L26 ≥1 mm) e CSI nos limiares ≥1, ≥10, ≥25 e ≥50 mm complementam o ranking. CSI = acertos/(acertos + falsos alarmes + eventos perdidos), indefinido quando não há eventos observados nem previstos.
- Metodologia adaptada de métricas convencionais de verificação de 24 h: https://www.ecmwf.int/en/newsletter/170/earth-system-science/ecmwfs-support-see-mhews-project . Não é o SEEPS completo do ECMWF, que requer climatologia local de longo prazo (https://www.ecmwf.int/en/research/modelling-and-prediction/forecast-evaluation).
- Sem pontos, percentuais de acerto arbitrários ou substituição de observações ausentes. O ranking avalia a estação local, não a qualidade global dos modelos.
