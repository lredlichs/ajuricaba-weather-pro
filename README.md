# Ajuricaba Weather PRO

Sistema meteorológico experimental de uso não comercial, focado na estação INMET B843, Ajuricaba/RS. Latitude -28,2208, longitude -53,6736, altitude 416 m. **Não é um serviço de alerta oficial.**

## Executar

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python collect.py --calibrate
streamlit run app.py
```

No Streamlit Community Cloud, selecione este repositório, branch `main`, arquivo `app.py` e Python 3.12. Nenhuma chave é necessária para as fontes iniciais. O painel é experimental; não disponibilize comercialmente sem verificar os termos e limites de cada fonte.

## Método

- Previsão operacional com ICON Global, GFS Global e JMA GSM, consultados individualmente via Open-Meteo. A chuva é exibida separadamente por modelo, sem média e sem eliminar um modelo por divergir dos demais.
- Hora UTC no processamento; horário de Brasília no painel. Controle físico, ausência nunca tratada como zero, chuva horária referente ao período que termina no horário indicado.
- Calibração a 1, 3, 5 e 7 dias via Previous Runs API, usando somente observações B843 como referência, e não previsões históricas/reanálise. Divisão cronológica 60/20/20 com intervalos de 7 dias; exigência de amostras mínimas, comparações nas mesmas horas e seleção de correções por validação. O período final é uma verificação retrospectiva para ativação de ajustes, não um teste prospectivo independente. A superioridade futura precisa ser demonstrada em novos períodos.
- Correção de viés, pesos por erro e regressão logística para probabilidade horária de chuva >=0,2 mm quando há amostras e desempenho melhores que a climatologia. Não extrapolamos probabilidade horária para diária.
- A previsão operacional utiliza a antecedência histórica mais próxima de cada hora futura; isso é uma aproximação, não a identificação da hora de inicialização de cada rodada.
- Dispersão entre modelos brutos não é intervalo de confiança. Sem probabilidade calculada, o painel não inventa percentual.
- API INMET experimental, com fallback para ZIP anual oficial. Se ambos falharem, baixar o CSV B843 em https://portal.inmet.gov.br/dadoshistoricos e executar `python collect.py --calibrate --station-csv caminho.csv`.
- O histórico atual pode não conter medições recentes. Erros, cobertura, períodos e data da última coleta são mostrados no painel.
- Os arquivos data/latest.json, data/calibration.json e data/diagnostics.json são resultados derivados, gerados somente após coleta real. O painel tenta coleta ao vivo caso a cópia local esteja ausente ou desatualizada; não confundir valores previstos com observações.

## Fontes

- https://open-meteo.com/en/docs
- https://open-meteo.com/en/docs/previous-runs-api
- https://portal.inmet.gov.br/dadoshistoricos
- https://alertas2.inmet.gov.br/
- https://www.defesacivil.rs.gov.br/

## Comparativo diário de chuva

A aba **Acerto diário da chuva** apresenta os dias completos desde **01/12/2026**. As três colunas de previsão usam `precipitation_previous_day1` da [Open-Meteo Previous Runs](https://open-meteo.com/en/docs/previous-runs-api): série com antecedência de 24 horas para cada hora válida, composta de rodadas sucessivas. Não é uma única previsão diária emitida no dia anterior.

O dia vai de 00h a 24h em `America/Sao_Paulo`. A precipitação horária corresponde à hora que termina no instante informado; a soma inclui 01h até 00h do dia seguinte. Exigimos 24 valores válidos por modelo e 24 medições da mesma estação local INMET B843. Dados ausentes permanecem ausentes. Valores parciais da Linha 26, reanálise e estações de outros municípios não são usados para calcular o acerto diário.

O ranking utiliza somente os dias com os três modelos e a observação completos, comparando erro absoluto em mm. Dias empatados ficam sem vencedor exclusivo. Acerto de ocorrência, chuva não prevista e falso alarme usam o limiar de 1 mm/dia. Sem medição local completa, a tabela mostra as previsões disponíveis e informa a pendência, sem afirmar qual modelo acertou mais.

`daily_rain_audit.py` salva `data/rain_daily_backtest.json` de forma incremental, preservando os dados válidos e recuperando lacunas em consultas pequenas. O workflow **Daily rainfall comparison** atualiza a estação e o comparativo diariamente às **08h35 de Brasília** (sujeito à fila do GitHub Actions), além de permitir execução manual. O coletor de estação já existente continua arquivando medições horárias e consultando o arquivo oficial do INMET quando disponível.

```bash
python -m unittest discover -s tests -p test_daily_rain_audit.py -v
python station_live.py
python daily_rain_audit.py
```
