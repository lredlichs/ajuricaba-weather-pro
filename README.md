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

- Cinco modelos candidatos (ECMWF IFS/AIFS, GFS, ICON, GEM), consultas independentes via Open-Meteo. Peso bruto igual por família de modelagem para reduzir duplicação de uma instituição; não significa independência estatística.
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

## Próximas fases

Validar conectividade e cobertura por modelo; comparar previsão prospectiva com estação; adicionar ensembles, radar, satélite, modelos regionais, explicação de padrões atmosféricos e alertas. Nenhuma previsão de granizo ou tempestade severa específica nesta versão. Planos gratuitos sujeitos a limites e disponibilidade.
