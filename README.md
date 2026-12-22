# Ajuricaba Weather PRO

Painel meteorológico de Ajuricaba/RS, em duas abas: condições observadas da Linha 26 (SIMAGRORS064, única estação de referência), previsão de sete dias com ICON, GFS e ECMWF IFS via Open-Meteo, mais chuva regional do WRF do CPTEC/INPE e detalhes horários ao selecionar um dia. Não é um serviço oficial de alertas.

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

- Linha 26: republicação pública do WeatherLink em https://www.estacoesrs.com/estacoes, ou API WeatherLink v2 quando houver credenciais autorizadas. O painel inteiro é atualizado a cada dez minutos enquanto aberto (a atualização aguarda o fechamento dos detalhes horários). A hora da medição e sua idade são exibidas; a temperatura e umidade atrasadas por mais de 30 minutos não são apresentadas como atuais.
- Previsão: ICON Global, GFS Global e ECMWF IFS HRES (9 km); chuva separada por modelo, sem média na interface. Nebulosidade complementar para ícones.
- WRF CPTEC/INPE (7 km): chuva horária e totais por período e dia na janela de sete dias. A coleta programada baixa só o campo GRIB indexado de precipitação de cada horário. Usa o ponto mais próximo de Ajuricaba e subtrai acumulados consecutivos da mesma rodada. Horas sem os dois extremos aparecem como traço; o acumulado do restante de hoje pode ser consultado diretamente quando a coleta ainda não tiver fechado a janela.
- ECMWF ENS: IFS 0,25° global, 51 membros, via Ensemble API do Open-Meteo. Probabilidade bruta de superar 1, 10, 25 ou 50 mm no período: soma das horas por membro e fração de membros que superam o limiar; somente períodos completos com todos os 51 membros. Correção numérica explícita: valores entre -0,1 e 0 mm são limitados a zero (a API retornou -0,03/-0,07 mm); negativos maiores e dados ausentes continuam inválidos. A quantidade de correções é registrada no diagnóstico. Não entra no ranking. A tela semanal mostra >10 mm, os detalhes mostram os quatro limiares. Hoje considera somente horas futuras.
- O GitHub Actions mantém os snapshots atuais da previsão e nebulosidade e um registro diário compacto de verificação. O GitHub agenda a L26 nos minutos 07 e 37, fora dos minutos 00 e 30 em que o agendador costuma atrasar ou descartar execuções, incluindo a virada do dia. Aos 11 e 41 minutos, o mesmo fluxo verifica se falta a coleta da meia hora atual ou se os modelos exigem recuperação. O fluxo verifica o horário real ao iniciar e evita repetir coletas já concluídas, inclusive se o disparo principal atrasar. Ambos dependem da fila do GitHub. O monitor verifica as fontes aos 17 e 47 minutos e avisa quando a coleta da L26 ultrapassa 60 minutos. O primeiro disparo de cada intervalo de três horas (00h07, 03h07, 06h07, 09h07, 12h07, 15h07, 18h07 e 21h07 de Brasília) também coleta os quatro modelos, o ensemble e a nebulosidade. Se faltar uma previsão completa no intervalo, o próximo disparo tenta novamente. Uma coleta manual ou de publicação também pode preencher o intervalo atual. O painel mostra os últimos sucessos separadamente da hora de medição. Agendamentos do GitHub Actions podem sofrer atrasos; a coleta preserva a leitura mais recente da L26 e exibe o horário da última atualização.
- Horários em America/Sao_Paulo na tela. A chuva horária prevista refere-se ao intervalo que termina na hora indicada.
- Dados indisponíveis aparecem como traço, não zero. A republicação pública pode ter atraso. Se a previsão global estiver há mais de três horas sem coleta, o sistema tenta uma consulta ao vivo; após 12 horas sem dados válidos oculta os valores previstos, sem afetar a estação e o histórico.

### WeatherLink opcional

Somente com autorização da estação, configurar no Streamlit Secrets:

```toml
[weatherlink]
api_key = "..."
api_secret = "..."
# rain_sensor_lsid = "..." # opcional se mais de um sensor ISS
```

Nunca incluir credenciais no código.

Para ativar recuperação oficial na coleta automática, configurar os secrets do repositório
`WEATHERLINK_API_KEY` e `WEATHERLINK_API_SECRET`, e, se necessário, a variável
`WEATHERLINK_RAIN_SENSOR_LSID`. O acesso efetivo depende das permissões concedidas pela estação.
O coletor não tenta usar credenciais inexistentes e nunca imprime URLs autenticadas.
O histórico oficial aceita somente um sensor ISS identificado, com todos os intervalos
medidos, contíguos e sem duplicatas durante o dia local completo; em caso de ausência
ou ambiguidade, não fecha o dia. Resultados históricos verificados não são substituídos.

## Comparação e ranking

A única estação de observação e referência é a L26/SIMAGRORS064. O esquema 3 mantém as previsões originais e os fechamentos validados da L26; as observações de estações desativadas não são usadas nem coletadas.

- O ranking usa os mesmos dias fechados da Linha 26 com previsões dos quatro modelos (ICON, GFS, ECMWF e WRF) disponíveis até **21h da véspera** (America/Sao_Paulo, inclusive). O corte é fixo. A hora sob a data é a da última coleta válida, que pode ser anterior às 21h. Às 20h07 e 20h37 há duas janelas adicionais para buscar os quatro modelos antes do corte. Se o GitHub atrasar, vale a última previsão completa disponível até o corte. A coleta das 21h só entra se estiver disponível até o instante de corte. A previsão ao vivo continua independente. Após o corte, novas tentativas não substituem o registro. Exigem-se os 24 intervalos de chuva por modelo, salvo os totais diários com prova de arquivo do WRF. A tabela sinaliza coletas anteriores às 18h. Aplica-se o limite de validade de 12 horas no corte, sem converter dados ausentes em zero. Quando há recuperação de arquivo, `data/wrf_archive.json` registra a rodada, a janela e o horário da fonte para conferir se ela já estava disponível na hora da previsão selecionada. A validação do WRF confere cada hora com a diferença dos acumulados da rodada, com idade máxima de 36 horas. O coletor descarta acumulados inválidos e busca novamente as duas pontas de diferenças impossíveis na mesma rodada. Sem acumulados salvos, tenta reconstruir a série na fonte. Para o WRF de arquivo, a diferença entre os acumulados inicial e final deve coincidir com o total em quatro casas decimais. No recálculo de 14 a 22/12/2026, cada campo `forecast_source_commit` identifica a versão de `data/latest.json` do GitHub. Os dias 14 e 15 usam WRF de arquivo. O registro de 13/12 conserva o identificador antigo da estação, mas a grade dos modelos usa as mesmas coordenadas. Todas as observações são da L26.
- Fechamento da L26: a partir das leituras publicadas em dias consecutivos pela mesma estação, subtrai-se o acumulado diário dos acumuladores mensal e anual para recuperar os valores à meia-noite. A diferença dos dois baselines precisa coincidir exatamente na precisão publicada, ser não negativa e não ser menor que o último subtotal conhecido. Guardam-se as duas leituras e a origem. Na virada do mês, exige-se que a base mensal tenha zerado e que o anual continue positivo, sem recuo em relação à última leitura. Quando ambos reiniciam ou há divergência, a recuperação exige intervalos completos do WeatherLink. O GitHub aceita a resposta histórica JSON da L26 sem credenciais no arquivo `data/line26_archive/AAAA-MM-DD.json`, com station_id_uuid e sensors. A validação exige um único sensor válido, sem lacunas ou sobreposições nas 24 horas locais. A API autorizada continua disponível como alternativa. Sem prova, o dia permanece pendente e o monitor avisa a partir da 1h do primeiro dia do mês até cada fechamento ser confirmado, mesmo em meses seguintes. Trata-se de um total derivado dos contadores da estação, não de uma medição horária independente.
- Ranking dos últimos 30 dias válidos: MAE (menor é melhor), desempate pelo menor RMSE; viés médio em mm (positivo = excesso). Empates reais são mantidos. A amostra é preliminar antes de 30 dias válidos. MAE em dias chuvosos (L26 ≥1 mm) e CSI nos limiares ≥1, ≥10, ≥25 e ≥50 mm complementam o ranking. CSI = acertos/(acertos + falsos alarmes + eventos perdidos), indefinido quando não há eventos observados nem previstos.
- Metodologia adaptada de métricas convencionais de verificação de 24 h: https://www.ecmwf.int/en/newsletter/170/earth-system-science/ecmwfs-support-see-mhews-project . Não é o SEEPS completo do ECMWF, que requer climatologia local de longo prazo (https://www.ecmwf.int/en/research/modelling-and-prediction/forecast-evaluation).
- Sem pontos, percentuais de acerto arbitrários ou substituição de observações ausentes. O ranking avalia a estação local, não a qualidade global dos modelos.


## Monitoramento e integridade

- O coletor registra individualmente cobertura horária de cada modelo e variável, cobertura de chuva WRF e dias completos do ENS. Não substitui uma previsão completa dos quatro modelos e ainda atual por uma tentativa parcial; um ensemble anterior ainda válido pode ser preservado com seu próprio timestamp. O diagnóstico conserva o resultado da tentativa, mesmo quando a publicação anterior é mantida.
- O workflow salva os diagnósticos antes de falhar explicitamente se houver uma fonte indisponível, dados incompletos ou atraso. Um segundo workflow independente verifica a idade dos arquivos e os estados de cada fonte aos minutos 17 e 47. Ao terminar, o monitor aciona o coletor, que verifica se ainda há trabalho na janela atual. GitHub Actions não garante execução pontual ou alertas externos; consultar Actions e “Monitoramento das fontes” na aba 2.
- A coleta registra a hora de recebimento de cada modelo e, quando disponível, os metadados da rodada publicada pelo Open-Meteo. Não é comprovada a rodada exata de cada valor da API live: https://open-meteo.com/en/docs/model-updates . O WRF registra a inicialização comprovada pelo GRIB2.
- O histórico é validado antes de qualquer gravação: um arquivo corrompido não é substituído por um histórico vazio. Os dias já fechados são preservados, exceto quando os próprios contadores comparáveis identificam uma divergência que exige revisão.
- A validação do dashboard executa teste de navegador em seis larguras de tela. As dependências diretas são fixadas em versões verificadas no CI, e uma auditoria periódica de dependências busca vulnerabilidades conhecidas.
- Documentação WeatherLink para recuperação de intervalos: https://weatherlink.github.io/v2-api/tutorial . Sem credenciais autorizadas, a recuperação histórica não pode ser garantida.


## Transição para a Linha 26

O ponto de previsão está em `forecast_site.py` (−28,2585, −53,6974, [Estações RS](https://www.estacoesrs.com/840/detalhes)). A altitude de 345 m é uma estimativa de terreno, pendente de confirmação cadastral. A posição é o ponto solicitado, e cada modelo usa sua própria grade.

O ranking atual considera apenas previsões com o campo `forecast_source_location` igual ao ponto vigente, quatro modelos completos até 21h da véspera e fechamento comprovado. Os registros anteriores sem esse campo têm previsão no ponto B843 e observação L26. Ficam disponíveis em separado na aba de comparação. A mudança vale a partir da primeira previsão completa elegível, sem recalcular dias fechados. Os arquivos de previsão, ENS, WRF e nebulosidade anteriores não são reutilizados para o novo local.

Se o GitHub deixar de disparar todos os agendamentos, a recuperação por monitor também pode atrasar. É possível iniciar manualmente **Current weather forecast** em Actions. A hora publicada pelo provedor global continua sendo apenas uma referência quando a resposta não identifica a rodada exata.
