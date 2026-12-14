# Ajuricaba Weather PRO

Previsão experimental de Ajuricaba/RS com **ICON, GFS e JMA**, comparados separadamente. A única estação usada para medições exibidas e para verificar acertos de chuva é a **SIMAGRORS064-FETAG-LINHA 26**, Ajuricaba, UUID `2fd50acd-d02b-4b69-9214-0fa4de00f703`. Não é serviço de alerta meteorológico oficial.

## Rodar

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m unittest -v test_local_weather_display.py test_line26_live.py
python line26_daily.py
python daily_rain_audit.py
python collect.py
streamlit run app.py
```

No Streamlit Community Cloud, aponte para este repositório, branch `main`, arquivo `app.py`, Python 3.12.

## Previsão e apresentação

- Somente ICON Global, GFS Global e JMA GSM na previsão operacional, via Open-Meteo. A chuva de cada modelo aparece separadamente. Não se elimina um modelo apenas porque diverge.
- Observações da Linha 26 vêm do WeatherLink v2 com acesso autorizado, ou da republicação pública no [Estações RS](https://www.estacoesrs.com/estacoes). A republicação não é fonte oficial e pode atrasar.
- Os horários operacionais estão em UTC, exibidos em `America/Sao_Paulo`. A chuva horária da Open-Meteo se refere à hora que **termina** no instante exibido.
- O antigo histórico de B843 fica apenas como arquivo legado; seu coletor agendado e sua calibração estão desativados, e ele não é usado nos acertos, nem aparece na aba inicial.
- A previsão operacional conserva o algoritmo de ICON/GFS/JMA sem alteração de pesos. Modelos são previsões, não pluviômetros.

## Chuva observada e auditoria de ontem

`line26_daily.py` salva `data/line26_daily.json`, com a identidade explícita da Linha 26, timestamp, fonte e cobertura:

- Coleta de leitura de chuva acumulada do dia pela fonte pública ou WeatherLink autenticado. A execução perto de **23h55 de Brasília** captura uma leitura indicativa do dia, identificada como `coverage: near-midnight`, `verified: false`. Ela **não comprova 24 horas** de medições e nunca entra no ranking oficial. Se não houver leitura, o dia fica ausente, nunca é lançado como 0 mm.
- O endpoint WeatherLink v2 Historic, quando **acessível e com dados válidos**, pode fornecer o histórico completo de um dia. A rotina exige intervalos sucessivos sem lacunas, mesmo sensor, unidades válidas e 24 horas do dia local, marcando `coverage: 24/24` e `verified: true`.
- Histórico WeatherLink v2 depende de permissão/plano da estação e só pode ser consultado com credenciais fornecidas pelo responsável. Não contornamos autenticação nem inventamos históricos faltantes.
- `daily_rain_audit.py` cruza apenas dias verificados com três previsões completas ICON/GFS/JMA obtidas via `precipitation_previous_day1` (Open-Meteo Previous Runs). É uma previsão com 24h de antecedência em **cada hora válida**, não necessariamente uma única rodada emitida no dia anterior.
- A aba 2 mostra a chuva de ontem, indicando se é observação integral ou amostra parcial; o comparativo diário registra erro absoluto por modelo, vencedor exclusivo, dias empatados, erro médio e falsos alarmes (limiar 1 mm/dia). Um dia só conta no ranking quando todas as entradas estão completas.
- As previsões antigas não são apagadas, mas nenhum resultado anterior baseado em B843 é reaproveitado como evidência de acerto para a Linha 26.

### Credenciais autorizadas (opcionais)

Em **GitHub Settings → Secrets and variables → Actions**, configurar, caso haja permissão:

```text
WEATHERLINK_API_KEY
WEATHERLINK_API_SECRET
```

Esses valores **não devem ser inseridos no repositório**. No ambiente de execução local, usar as mesmas variáveis de ambiente. O coletor tem limite de 6 dias históricos por execução e para ante erro HTTP 401, 403 ou 429.

### Automação

O GitHub Actions **Daily rainfall comparison** executa às **23h55** e **08h35** de Brasília (horários nominais sujeitos à fila do GitHub). Registra a observação Linha 26 em `data/line26_daily.json`, recupera as previsões e atualiza `data/rain_daily_backtest.json`. O workflow antigo da estação B843 foi desativado.

## Fontes e limitações

- [Open-Meteo Forecast](https://open-meteo.com/en/docs)
- [Open-Meteo Previous Runs](https://open-meteo.com/en/docs/previous-runs-api)
- [Estações RS](https://www.estacoesrs.com/estacoes)
- [WeatherLink v2](https://weatherlink.github.io/v2-api/)
- A coleta de 23h55 **não mede necessariamente os minutos seguintes até 24h**. Sem histórico exato, não se atribui vitória ou acerto.
- A série histórica anterior a esta mudança só poderá ser recuperada se o WeatherLink Historic for autorizado e oferecer os intervalos necessários.
