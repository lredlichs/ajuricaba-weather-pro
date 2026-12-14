"""Regional forecast post-processing. All timestamps are UTC; rain is mm/hour ending at time."""
from __future__ import annotations
import pandas as pd
import requests

LAT, LON, ELEV = -28.2208, -53.6736, 416
TZ = 'America/Sao_Paulo'
MODELS = {
    'ecmwf_ifs': ('ECMWF IFS 9 km', 'ECMWF'),
    'ecmwf_aifs025_single': ('ECMWF AIFS', 'ECMWF'),
    'ncep_gfs_global': ('NOAA GFS', 'NOAA'),
    'icon_global': ('DWD ICON', 'DWD'),
    'cmc_gem_gdps': ('Canadá GEM', 'CMC'),
}
VARIABLES = {'temperature_2m': 'Temperatura (°C)', 'precipitation': 'Chuva (mm/h)',
             'relative_humidity_2m': 'Umidade (%)', 'wind_speed_10m': 'Vento (km/h)',
             'wind_gusts_10m': 'Rajada (km/h)'}
LIMITS = {'temperature_2m': (-15, 55), 'precipitation': (0, 200),
          'relative_humidity_2m': (0, 100), 'wind_speed_10m': (0, 180), 'wind_gusts_10m': (0, 250)}


def fetch_json(url, params=None):
    r = requests.get(url, params=params, timeout=(8, 45), headers={'User-Agent': 'AjuricabaWeatherPRO/0.1 (non-commercial research)'})
    r.raise_for_status()
    return r.json()


def hourly_frame(body, model, fields):
    h = body['hourly']
    out = pd.DataFrame(index=pd.DatetimeIndex(pd.to_datetime(h['time'], utc=True), name='time'))
    for field in fields:
        values = h.get(field, h.get(f'{field}_{model}', [None] * len(out)))
        out[field] = pd.to_numeric(pd.Series(values, index=out.index), errors='coerce')
    return out.sort_index().loc[lambda x: ~x.index.duplicated(keep='last')]


def fetch_model(model):
    fields = list(VARIABLES)
    url = 'https://api.open-meteo.com/v1/forecast'
    params = {'latitude': LAT, 'longitude': LON, 'elevation': ELEV, 'models': model,
              'timezone': 'GMT', 'wind_speed_unit': 'kmh', 'precipitation_unit': 'mm', 'temperature_unit': 'celsius'}
    params['forecast_days'] = 8
    try:
        return hourly_frame(fetch_json(url, {**params, 'hourly': ','.join(fields)}), model, fields), []
    except (requests.RequestException, ValueError, KeyError) as err:
        if not isinstance(err, requests.HTTPError) or err.response is None or err.response.status_code != 400:
            raise
        result, warnings = [], []
        for v in VARIABLES:
            vf = [v]
            try:
                result.append(hourly_frame(fetch_json(url, {**params, 'hourly': ','.join(vf)}), model, vf))
            except (requests.RequestException, ValueError, KeyError) as e:
                warnings.append(f'{v}: {e}')
                if isinstance(e, requests.HTTPError) and e.response is not None and e.response.status_code in (401, 403, 429):
                    break
        if not result:
            raise RuntimeError('Nenhuma variável disponível: ' + '; '.join(warnings))
        return pd.concat(result, axis=1), warnings
