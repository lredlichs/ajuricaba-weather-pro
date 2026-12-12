"""Regional forecast post-processing. All timestamps are UTC; rain is mm/hour ending at time."""
from __future__ import annotations
import concurrent.futures as cf
from itertools import combinations
import numpy as np
import pandas as pd
import requests
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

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
LEADS = (1, 3, 5, 7)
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


def fetch_model(model, start=None, end=None):
    archive = start is not None
    fields = [f'{v}_previous_day{d}' for d in LEADS for v in VARIABLES] if archive else list(VARIABLES)
    url = 'https://previous-runs-api.open-meteo.com/v1/forecast' if archive else 'https://api.open-meteo.com/v1/forecast'
    params = {'latitude': LAT, 'longitude': LON, 'elevation': ELEV, 'models': model,
              'timezone': 'GMT', 'wind_speed_unit': 'kmh', 'precipitation_unit': 'mm', 'temperature_unit': 'celsius'}
    params.update({'start_date': start, 'end_date': end} if archive else {'forecast_days': 8})
    try:
        return hourly_frame(fetch_json(url, {**params, 'hourly': ','.join(fields)}), model, fields), []
    except (requests.RequestException, ValueError, KeyError) as err:
        if not isinstance(err, requests.HTTPError) or err.response is None or err.response.status_code != 400:
            raise
        result, warnings = [], []
        for v in VARIABLES:
            vf = [f'{v}_previous_day{d}' for d in LEADS] if archive else [v]
            try:
                result.append(hourly_frame(fetch_json(url, {**params, 'hourly': ','.join(vf)}), model, vf))
            except (requests.RequestException, ValueError, KeyError) as e:
                warnings.append(f'{v}: {e}')
                if isinstance(e, requests.HTTPError) and e.response is not None and e.response.status_code in (401, 403, 429):
                    break
        if not result:
            raise RuntimeError('Nenhuma variável disponível: ' + '; '.join(warnings))
        return pd.concat(result, axis=1), warnings


def collect_models(start=None, end=None):
    data, issues = {}, {}
    with cf.ThreadPoolExecutor(max_workers=3) as executor:
        futures = {executor.submit(fetch_model, m, start, end): m for m in MODELS}
        for future in cf.as_completed(futures):
            m = futures[future]
            try:
                df, warnings = future.result()
                if df.empty or df.dropna(how='all').empty:
                    issues[m] = 'Sem dados válidos.'
                else:
                    data[m] = df
                    if warnings:
                        issues[m] = '; '.join(warnings)
            except Exception as e:
                issues[m] = str(e)
    return data, issues


def quality_control(df):
    out = df.copy()
    for v in VARIABLES:
        if v not in out:
            out[v] = np.nan
        out[v] = pd.to_numeric(out[v], errors='coerce')
        lo, hi = LIMITS[v]
        out[v] = out[v].where(out[v].between(lo, hi))
    return out[list(VARIABLES)].sort_index().loc[lambda x: ~x.index.duplicated(keep='last')]


def parse_inmet(rows):
    df = pd.DataFrame(rows)
    if df.empty:
        return quality_control(pd.DataFrame(index=pd.DatetimeIndex([], tz='UTC', name='time')))
    if 'CD_ESTACAO' in df and not df['CD_ESTACAO'].astype(str).eq('B843').all():
        raise ValueError('A resposta contém estação diferente de B843.')
    h = df['HR_MEDICAO'].astype(str).str.replace(r'\D', '', regex=True).str.zfill(4)
    ts = pd.to_datetime(df['DT_MEDICAO'].astype(str) + ' ' + h.str[:2] + ':' + h.str[2:], utc=True, errors='coerce')
    out = pd.DataFrame(index=pd.DatetimeIndex(ts, name='time'))
    for v, field in zip(VARIABLES, ('TEM_INS', 'CHUVA', 'UMD_INS', 'VEN_VEL', 'VEN_RAJ')):
        raw = df[field] if field in df else pd.Series(np.nan, index=df.index)
        num = pd.to_numeric(raw.astype(str).str.replace(',', '.', regex=False), errors='coerce').to_numpy()
        out[v] = num * (3.6 if v.startswith('wind_') else 1)
    return quality_control(out.loc[~out.index.isna()])


def fetch_inmet(start, end):
    """Experimental public endpoint; access can change. CSV fallback in app."""
    frames, issues = [], []
    cur, last = pd.Timestamp(start), pd.Timestamp(end)
    while cur <= last:
        stop = min(cur + pd.Timedelta(days=29), last)
        try:
            payload = fetch_json(f'https://apitempo.inmet.gov.br/estacao/{cur.date()}/{stop.date()}/B843')
            frames.append(parse_inmet(payload))
        except Exception as e:
            issues.append(f'{cur.date()} a {stop.date()}: {e}')
            if isinstance(e, requests.HTTPError) and e.response is not None and e.response.status_code in (401, 403, 429):
                break
            if len(issues) >= 2 and not frames:
                break
        cur = stop + pd.Timedelta(days=1)
    return (quality_control(pd.concat(frames)) if frames else parse_inmet([])), issues


def family_weights(models):
    counts = {}
    for m in models:
        f = MODELS[m][1]; counts[f] = counts.get(f, 0) + 1
    return {m: 1 / (len(counts) * counts[MODELS[m][1]]) for m in models} if models else {}


def blend(x, weights, corrections=None, v='temperature_2m'):
    x = x.copy()
    if corrections:
        for m in x:
            c = corrections.get(m, 1 if v == 'precipitation' else 0)
            x[m] = x[m] * c if v == 'precipitation' else x[m] + c
    lo, hi = LIMITS[v]
    x = x.clip(lo, hi)
    w = pd.Series(weights, dtype=float).reindex(x.columns).fillna(0)
    den = x.notna().mul(w).sum(axis=1)
    return x.mul(w).sum(axis=1, min_count=1).div(den.where(den > 0))


def scores(y, pred, v):
    z = pd.concat([y.rename('y'), pred.rename('p')], axis=1).dropna()
    if z.empty:
        return {'n': 0}
    err = z.p - z.y
    result = {'n': len(z), 'MAE': float(err.abs().mean()), 'RMSE': float(np.sqrt((err**2).mean())), 'bias': float(err.mean())}
    if v == 'precipitation':
        hit = (z.y >= .2) & (z.p >= .2); miss = (z.y >= .2) & (z.p < .2); false = (z.y < .2) & (z.p >= .2)
        denom = int(hit.sum() + miss.sum() + false.sum())
        result.update({'CSI': float(hit.sum()/denom) if denom else None, 'hits': int(hit.sum()), 'misses': int(miss.sum()), 'false_alarms': int(false.sum())})
    return result


def rain_features(x):
    return np.column_stack([np.log1p(x.mean(axis=1)), np.log1p(x.max(axis=1)), np.log1p(x.std(axis=1, ddof=0)), (x >= .2).mean(axis=1)])


def rain_probability(x, spec):
    out = pd.Series(np.nan, index=x.index)
    z = x.reindex(columns=spec['models']).dropna()
    if not z.empty:
        f = (rain_features(z) - np.array(spec['mean'])) / np.array(spec['scale'])
        out.loc[z.index] = 1/(1+np.exp(-np.clip(f @ np.array(spec['coef']) + spec['intercept'], -35, 35)))
    return out


def fit_rain_probability(train, validation, test, cols):
    y = (train.y >= .2).astype(int)
    if min(y.sum(), len(y)-y.sum()) < 60:
        return None
    scaler = StandardScaler().fit(rain_features(train[cols]))
    lr = LogisticRegression(C=.5, max_iter=1000).fit(scaler.transform(rain_features(train[cols])), y)
    spec = {'models': cols, 'mean': scaler.mean_.tolist(), 'scale': scaler.scale_.tolist(), 'coef': lr.coef_[0].tolist(), 'intercept': float(lr.intercept_[0])}
    climatology = float(y.mean())
    def brier(d):
        target = (d.y >= .2).astype(int)
        p = rain_probability(d[cols], spec)
        return float(((p-target)**2).mean()), float(((climatology-target)**2).mean())
    va, ref = brier(validation)
    if va >= ref:
        return None
    te, te_ref = brier(test)
    spec.update({'validation_brier': va, 'test_brier': te, 'test_climatology_brier': te_ref, 'test_n': len(test)})
    return spec


def split_periods(x, cut1, cut2):
    return (x.loc[x.index <= cut1],
            x.loc[(x.index > cut1+pd.Timedelta(days=7)) & (x.index <= cut2)],
            x.loc[x.index > cut2+pd.Timedelta(days=7)])


def enough_period(df, min_rows, min_days):
    return len(df) >= min_rows and df.index.normalize().nunique() >= min_days


def select_coverage_group(x, cut1, cut2):
    """Choose by availability only, never by observed errors.
    Test coverage may be checked to ensure a valid common evaluation sample.
    """
    periods = split_periods(x, cut1, cut2)
    coverage = {m: {name: int(p[m].notna().sum()) for name,p in zip(('train','validation','test'),periods)}
                for m in x.columns if m != 'y'}
    candidates = [m for m in coverage if coverage[m]['train'] >= 500 and
                  coverage[m]['validation'] >= 120 and coverage[m]['test'] >= 120]
    best, best_key = None, None
    for n in range(2,len(candidates)+1):
        for members in combinations(candidates,n):
            families = len({MODELS[m][1] for m in members})
            if families < 2:
                continue
            cols = list(members)
            common = tuple(p[cols+['y']].dropna() for p in periods)
            if not all(enough_period(p, rows, days) for p,rows,days in zip(common,(500,120,120),(30,10,10))):
                continue
            fractions = [len(a)/max(1,len(b)) for a,b in zip(common,periods)]
            # Prefer representative shared periods, then more model families.
            if min(fractions) < .40:
                continue
            key = (families, min(fractions), sum(fractions), len(cols))
            if best_key is None or key > best_key:
                best_key = key
                best = (cols, *common, fractions)
    return best, coverage


def family_consensus(x, v):
    if x.empty:
        return pd.Series(index=x.index,dtype=float)
    lo,hi = LIMITS[v]
    x = x.where(x.ge(lo) & x.le(hi))
    families = sorted({MODELS[m][1] for m in x})
    return pd.DataFrame({f:x[[m for m in x if MODELS[m][1]==f]].mean(axis=1) for f in families}).mean(axis=1)


def calibrate(archive, obs):
    """Train on oldest data, select by validation, check latest held-out period."""
    result = {'station': 'B843', 'method': 'v2-coverage-matched', 'generated_utc': pd.Timestamp.now(tz='UTC').isoformat(), 'groups': {}, 'issues': [], 'coverage_diagnostics': {}}
    obs = quality_control(obs).dropna(how='all')
    if obs.empty or obs.index.max()-obs.index.min() < pd.Timedelta(days=90):
        result['issues'].append('Histórico local inferior a 90 dias. Nenhum ajuste aprendido.')
        return result
    begin,end = obs.index.min(),obs.index.max()
    cut1 = begin + (end-begin)*.6; cut2 = begin + (end-begin)*.8
    result['periods'] = {'start':begin.isoformat(),'train_end':cut1.isoformat(),'validation_start':(cut1+pd.Timedelta(days=7)).isoformat(),'validation_end':cut2.isoformat(),'test_start':(cut2+pd.Timedelta(days=7)).isoformat(),'test_end':end.isoformat()}
    for lead in LEADS:
        for v in VARIABLES:
            key = f'{lead}:{v}'
            field = f'{v}_previous_day{lead}'
            lo,hi = LIMITS[v]
            series = {m:df[field].where(df[field].between(lo,hi)) for m,df in archive.items() if m in MODELS and field in df}
            if not series:
                result['coverage_diagnostics'][key] = {'state':'Sem histórico de modelos'}
                continue
            # Left join preserves the station-only denominator for coverage calculations.
            x = obs[[v]].rename(columns={v:'y'}).dropna().join(pd.DataFrame(series),how='left')
            group, coverage = select_coverage_group(x,cut1,cut2)
            audit = {'models':coverage,'observed':{name:int(len(p)) for name,p in zip(('train','validation','test'),split_periods(x,cut1,cut2))}}
            result['coverage_diagnostics'][key] = audit
            if group is None:
                audit['state'] = 'Amostra comum insuficiente'
                continue
            cols,train,validation,test,fractions = group
            audit.update(state='Comparação disponível',selected_models=cols,common_fraction=dict(zip(('train','validation','test'),fractions)))
            baseline = family_weights(cols)
            corrections,raw_scores,corrected_scores = {},{},{}
            for m in cols:
                if v == 'precipitation':
                    corrections[m] = float(np.clip(train.y.sum()/max(.01,train[m].sum()),.5,2))
                    corrected = train[m]*corrections[m]
                else:
                    corrections[m] = float((train.y-train[m]).median())
                    corrected = train[m]+corrections[m]
                raw_scores[m] = float((train.y-train[m]).abs().mean())
                corrected_scores[m] = float((train.y-corrected.clip(lo,hi)).abs().mean())
            def learn_weights(errors):
                eps = max(.01,float(np.median(list(errors.values())))*.25)
                w = {m:baseline[m]/(eps+errors[m]) for m in cols}
                total = sum(w.values())
                return {m:.5*w[m]/total+.5*baseline[m] for m in cols}
            candidates = {
                'Consenso bruto':(baseline,{}),
                'Correção de viés':(baseline,corrections),
                'Pesos por erro':(learn_weights(raw_scores),{}),
                'Pesos e correção':(learn_weights(corrected_scores),corrections),
            }
            validation_scores = {label:scores(validation.y,blend(validation[cols],w,c,v),v)['MAE']
                                 for label,(w,c) in candidates.items()}
            va_all = scores(validation.y,family_consensus(x.loc[validation.index,list(series)],v),v)['MAE']
            va0 = validation_scores['Consenso bruto']
            best = min(validation_scores,key=validation_scores.get)
            va1 = validation_scores[best]
            use = best != 'Consenso bruto' and va1 < min(va0,va_all)*.98
            selected = best if use else 'Consenso bruto'
            final_weights,final_corrections = candidates[selected]
            test_scores = {MODELS[m][0]:scores(test.y,test[m],v) for m in cols}
            test_scores['Consenso bruto'] = scores(test.y,blend(test[cols],baseline,v=v),v)
            test_scores['Consenso bruto (todas as fontes)'] = scores(test.y,family_consensus(x.loc[test.index,list(series)],v),v)
            test_prediction = blend(test[cols],final_weights,final_corrections,v)
            test_scores['Algoritmo selecionado'] = scores(test.y,test_prediction,v)
            best_model = min(cols,key=lambda m:scores(validation.y,validation[m],v)['MAE'])
            spec = {'models':cols,'weights':final_weights,'corrections':final_corrections,
                    'selected_method':selected,'adjustment_selected':use,'train_n':len(train),'validation_n':len(validation),
                    'test_n':len(test),'test_days':int(test.index.normalize().nunique()),'test_scores':test_scores,
                    'validation_mae_baseline':va0,'validation_mae_candidate':va1,'validation_mae_all_sources':va_all,
                    'validation_candidates':validation_scores,'best_individual_on_validation':MODELS[best_model][0],
                    'common_fraction':audit['common_fraction']}
            te = test_scores['Algoritmo selecionado']['MAE']
            te0 = test_scores['Consenso bruto']['MAE']
            te_all = test_scores['Consenso bruto (todas as fontes)']['MAE']
            spec['approved_for_operation'] = bool(use and te < min(te0,te_all)*.98)
            spec['test_improvement_vs_all_pct'] = float(100*(te_all-te)/te_all) if te_all>0 else None
            spec['beats_validation_best_model_on_test'] = bool(te < test_scores[MODELS[best_model][0]]['MAE'])
            if v == 'precipitation':
                spec['probability'] = fit_rain_probability(train,validation,test,cols)
            result['groups'][key] = spec
    if not result['groups']:
        result['issues'].append('Amostras comuns insuficientes após controle de qualidade e divisão temporal.')
    return result


def forecast(data, calibration=None, now=None):
    calibration = calibration or {}
    now = pd.Timestamp.now(tz='UTC') if now is None else pd.Timestamp(now)
    groups = calibration.get('groups', {})
    output, matrices = {}, {}
    for v in VARIABLES:
        x = pd.DataFrame({m: df[v] for m,df in data.items() if v in df}).sort_index()
        if x.empty:
            continue
        x = x.loc[x.index >= now.ceil('h')]
        lo, hi = LIMITS[v]
        x = x.where(x.ge(lo) & x.le(hi))
        matrices[v] = x
        frame = pd.DataFrame(index=x.index, columns=['consensus','minimum','maximum','models','families','status','rain_probability','calibration_lead'])
        frame['minimum'], frame['maximum'], frame['models'] = x.min(axis=1),x.max(axis=1),x.notna().sum(axis=1)
        fams = list({MODELS[m][1] for m in x})
        frame['families'] = sum(x[[m for m in x if MODELS[m][1]==f]].notna().any(axis=1).astype(int) for f in fams)
        frame['consensus'] = pd.DataFrame({f:x[[m for m in x if MODELS[m][1]==f]].mean(axis=1) for f in fams}).mean(axis=1)
        frame['status'] = 'Consenso bruto (não calibrado)'
        hours = (x.index-now).total_seconds()/3600
        for lead in LEADS:
            mask = (hours >= 12) & (hours <= 168) & (np.argmin(np.abs(np.asarray(hours)[:,None]-np.array(LEADS)[None,:]*24),axis=1)==LEADS.index(lead))
            spec = groups.get(f'{lead}:{v}')
            if not spec or not mask.any():
                continue
            needed = spec['models']; z = x.reindex(columns=needed)
            good = mask & z.notna().all(axis=1)
            if spec.get('approved_for_operation',False):
                frame.loc[good,'consensus'] = blend(z.loc[good],spec['weights'],spec['corrections'],v)
                frame.loc[good,'status'] = 'Ajuste histórico'
                frame.loc[good,'calibration_lead'] = lead
            if spec.get('probability'):
                ps = spec['probability']
                if ps['test_brier'] < ps['test_climatology_brier']:
                    frame.loc[good,'rain_probability'] = rain_probability(z.loc[good],ps)
        frame.loc[frame['families']<2,'status'] = 'Fonte única / insuficiente'
        frame.loc[frame['models']==0,'consensus'] = np.nan
        for col in ['consensus','minimum','maximum','models','families','rain_probability','calibration_lead']:
            frame[col] = pd.to_numeric(frame[col], errors='coerce')
        output[v] = frame
    return output, matrices
