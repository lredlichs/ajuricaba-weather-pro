# Ajuricaba Weather PRO

Painel meteorológico de Ajuricaba/RS, em uma única tela: condições observadas da Linha 26 (SIMAGRORS064) e INMET B843, previsão de sete dias com ICON, GFS e JMA via Open-Meteo, e detalhes horários ao selecionar um dia. Não é um serviço oficial de alertas.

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
- INMET B843: observações oficiais horárias distribuídas pelo WIS2 (cache público NOAA / Met Office), sem token, identificador WIGOS 0-76-0-4300208000000644. Decodificação BUFR com ecCodes, consulta a cada dez minutos com painel aberto, reutilização de arquivos válidos por ETag em memória. A chuva acumulada do dia soma exclusivamente horas completas desde meia-noite local; qualquer lacuna torna o total indisponível. Temperatura/umidade e chuva horária são ocultadas se a leitura tiver mais de 120 minutos. Não há arquivo histórico nem coletor permanente de observações.
- Previsão: ICON Global, GFS Global e JMA GSM; chuva separada por modelo, sem média na interface. Nebulosidade complementar para ícones.
- O GitHub Actions mantém somente os snapshots atuais da previsão e da nebulosidade, com respectivos diagnósticos. Os dados de previsão são distintos das observações.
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

Não há aba histórica, arquivo histórico, ranking, radar ou backtests na versão atual. Os arquivos do dia atual são consultados apenas para calcular o acumulado da B843; não são persistidos.
