import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pandas as pd
from engine import (MODELS, VARIABLES, LEADS, family_weights, blend, hourly_frame, parse_inmet, calibrate, forecast, scores)
from collect import read_station_csv, frame_payload, write_json, read_json, main

MODELS2 = ['ecmwf_ifs', 'ncep_gfs_global']


class EngineTest(unittest.TestCase):
    def test_family_weights(self):
        weights = family_weights(['ecmwf_ifs','ecmwf_aifs025_single','ncep_gfs_global'])
        self.assertAlmostEqual(weights['ecmwf_ifs'],.25)
        self.assertAlmostEqual(weights['ecmwf_aifs025_single'],.25)
        self.assertAlmostEqual(weights['ncep_gfs_global'],.5)

    def test_missing_values_not_zero(self):
        x=pd.DataFrame({'ecmwf_ifs':[np.nan,20,np.nan],'ncep_gfs_global':[10,30,np.nan]})
        p=blend(x,family_weights(list(x)))
        self.assertEqual(p.iloc[0],10)
        self.assertEqual(p.iloc[1],25)
        self.assertTrue(pd.isna(p.iloc[2]))

    def test_utc_and_physical_units(self):
        rows=[{'CD_ESTACAO':'B843','DT_MEDICAO':'2026-01-01','HR_MEDICAO':'0300','TEM_INS':'20,1','CHUVA':'0,5','UMD_INS':'80','VEN_VEL':'2','VEN_RAJ':'10'}]
        obs=parse_inmet(rows)
        self.assertEqual(obs.index[0],pd.Timestamp('2026-01-01T03:00Z'))
        self.assertAlmostEqual(obs.iloc[0].wind_speed_10m,7.2)
        self.assertAlmostEqual(obs.iloc[0].wind_gusts_10m,36)
        self.assertAlmostEqual(obs.iloc[0].precipitation,.5)

    def test_wrong_station_rejected(self):
        with self.assertRaises(ValueError):
            parse_inmet([{'CD_ESTACAO':'A701'}])

    def test_annual_csv(self):
        s='REGIAO:;S\nUF:;RS\nESTACAO:;AJURICABA\nCODIGO (WMO):;B843\nData;Hora UTC;PRECIPITACAO TOTAL, HORARIO (mm);TEMPERATURA DO AR - BULBO SECO, HORARIA (C);UMIDADE RELATIVA DO AR, HORARIA (%);VENTO, VELOCIDADE HORARIA (m/s);VENTO, RAJADA MAXIMA (m/s)\n2026/01/01;0000 UTC;0,5;20,1;80;2;10\n2026/01/01;0100 UTC;-9999;-9999;-9999;-9999;-9999\n'
        out=read_station_csv(s)
        self.assertEqual(out.index[0],pd.Timestamp('2026-01-01T00:00Z'))
        self.assertAlmostEqual(out.iloc[0].temperature_2m,20.1)
        self.assertAlmostEqual(out.iloc[0].precipitation,.5)
        self.assertAlmostEqual(out.iloc[0].wind_gusts_10m,36)
        self.assertTrue(out.iloc[1].isna().all())

    def test_hourly_format_and_missing_field(self):
        body={'hourly':{'time':['2026-01-01T00:00','2026-01-01T01:00'],'temperature_2m':[20,None]}}
        df=hourly_frame(body,'ecmwf_ifs',['temperature_2m','precipitation'])
        self.assertEqual(str(df.index.tz),'UTC')
        self.assertTrue(df.precipitation.isna().all())
        self.assertTrue(pd.isna(df.temperature_2m.iloc[1]))

    def test_chronological_calibration(self):
        idx=pd.date_range('2025-12-01',periods=180*24,freq='h',tz='UTC',name='time')
        y=20+6*np.sin(np.arange(len(idx))*2*np.pi/24)
        obs=pd.DataFrame({'temperature_2m':y},index=idx)
        archive={m:pd.DataFrame({f'temperature_2m_previous_day{d}':y+b for d in LEADS},index=idx) for m,b in zip(MODELS2,[3,5])}
        cal=calibrate(archive,obs)
        g=cal['groups']['1:temperature_2m']
        self.assertTrue(g['adjustment_selected'])
        self.assertLess(g['test_scores']['Algoritmo selecionado']['MAE'],.001)
        self.assertGreater(g['test_scores']['Consenso bruto']['MAE'],3)
        self.assertLess(pd.Timestamp(cal['periods']['train_end']),pd.Timestamp(cal['periods']['validation_start']))
        self.assertLess(pd.Timestamp(cal['periods']['validation_end']),pd.Timestamp(cal['periods']['test_start']))
        json.dumps(cal,allow_nan=False)

    def test_calibration_requires_observations(self):
        idx=pd.date_range('2026-01-01',periods=24,freq='h',tz='UTC',name='time')
        cal=calibrate({},pd.DataFrame({'temperature_2m':np.ones(24)*20},index=idx))
        self.assertEqual(cal['groups'],{})

    def test_future_consensus_and_status(self):
        idx=pd.date_range('2026-01-01',periods=4,freq='h',tz='UTC',name='time')
        models={'ecmwf_ifs':pd.DataFrame({'temperature_2m':[0,20,20,np.nan]},index=idx),
                'ecmwf_aifs025_single':pd.DataFrame({'temperature_2m':[0,24,24,np.nan]},index=idx),
                'ncep_gfs_global':pd.DataFrame({'temperature_2m':[0,30,np.nan,22]},index=idx)}
        f,_=forecast(models,now=pd.Timestamp('2026-01-01T00:30Z'))
        t=f['temperature_2m']
        self.assertEqual(len(t),3)
        self.assertAlmostEqual(t.consensus.iloc[0],26)
        self.assertEqual(t.status.iloc[1],'Fonte única / insuficiente')
        self.assertAlmostEqual(t.consensus.iloc[2],22)
        self.assertTrue(t.rain_probability.isna().all())
        json.dumps(frame_payload(t),allow_nan=False)

    def test_rain_score(self):
        idx=pd.date_range('2026-01-01',periods=4,freq='h',tz='UTC')
        r=scores(pd.Series([1,1,0,0],index=idx),pd.Series([1,0,1,0],index=idx),'precipitation')
        self.assertEqual(r['hits'],1)
        self.assertEqual(r['misses'],1)
        self.assertEqual(r['false_alarms'],1)
        self.assertAlmostEqual(r['CSI'],1/3)

    def test_json_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'data'/'result.json'
            write_json(p,{'test':42})
            self.assertEqual(read_json(p),{'test':42})


    def test_partial_archive_preserves_fair_comparison(self):
        idx=pd.date_range('2025-12-01',periods=180*24,freq='h',tz='UTC',name='time')
        y=20+5*np.sin(np.arange(len(idx))*2*np.pi/24)
        obs=pd.DataFrame({'temperature_2m':y},index=idx)
        a=y+2
        b=y+4
        c=y.copy()
        c[108*24:145*24]=np.nan
        archive={m:pd.DataFrame({f'temperature_2m_previous_day{d}':vals for d in LEADS},index=idx)
                 for m,vals in zip(['ecmwf_ifs','ncep_gfs_global','icon_global'],[a,b,c])}
        cal=calibrate(archive,obs)
        g=cal['groups']['1:temperature_2m']
        self.assertEqual(set(g['models']),{'ecmwf_ifs','ncep_gfs_global'})
        self.assertEqual(g['test_n'],g['test_scores']['Consenso bruto (todas as fontes)']['n'])
        self.assertEqual(g['test_n'],g['test_scores']['Algoritmo selecionado']['n'])
        self.assertEqual(len(g['validation_candidates']),4)
        self.assertTrue(g['approved_for_operation'])
        self.assertLess(g['test_scores']['Algoritmo selecionado']['MAE'],.001)
        self.assertIn('icon_global',cal['coverage_diagnostics']['1:temperature_2m']['models'])
        json.dumps(cal,allow_nan=False)


if __name__=='__main__':
    unittest.main()
