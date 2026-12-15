# Ajuricaba Weather PRO

Painel meteorológico de Ajuricaba/RS, em duas abas: condições observadas da Linha 26 (SIMAGRORS064) e INMET B843, previsão de sete dias com ICON, GFS e ECMWF IFS via Open-Meteo, e detalhes horários ao selecionar um dia. Não é um serviço oficial de alertas.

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

A partir de 14/12/2026. A seleção atual é ICON/GFS/ECMWF; registros anteriores com JMA não entram no ranking atual. Se a previsão do próximo dia for atualizada antes da meia-noite, a anterior fica registrada para auditoria. O ranking usa exclusivamente a B843 e apenas dias fechados com 24 horas medidas e previsão completa dos três modelos, registrada no dia anterior. O último snapshot completo anterior à meia-noite é congelado. Se uma hora oficial não contém chuva válida, o subtotal de horas válidas é mostrado com a cobertura, sem pontuar o dia incompleto. Acerto: erro absoluto <= máximo de 2 mm e 20% da chuva observada. Ordenação por percentual de acertos, com desempate pelo menor erro médio absoluto; empates reais são mantidos. A Linha 26 aparece ao lado com o último acumulado publicado e horário, sem participar do ranking nem ser tratada como total diário confirmado. Não se inventam previsões antigas. Somente os acumulados diários são mantidos; as horas de chuva B843 de hoje e ontem ficam temporariamente no mesmo arquivo para lidar com a expiração do cache. Não há radar, backtests antigos nem outros históricos.
