"""Offline regression tests for prospective evaluation (synthetic data only)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pandas as pd
import prospective as p
from collect import write_json


class ProspectiveTests(unittest.TestCase):
    def setUp(self):
        self.issued=pd.Timestamp("2026-12-12T03:00Z")
        self.idx=pd.date_range(self.issued-p.HOUR,periods=177,freq="h",name="time")
        self.data={}
        for m in p.TRIAL:
            frame=pd.DataFrame(20.,index=self.idx,columns=p.FIELDS)
            frame["precipitation"]=1.
            frame["relative_humidity_2m"]=60.
            frame["wind_gusts_10m"]=30.
            self.data[m]=frame
        self.data[p.UK]["temperature_2m"]=15.
        self.data[p.UK]["precipitation"]=0.

    def snapshot(self,issued=None,data=None):
        issue=self.issued if issued is None else issued
        payload=p.capture(self.data if data is None else data,issue)
        idx=pd.DatetimeIndex(pd.to_datetime(payload["times"],utc=True),name="time")
        frames={m:pd.DataFrame(rows,index=idx,columns=p.FIELDS)
                for m,rows in payload["models"].items()}
        return issue,idx,frames

    def test_future_only_and_roundtrip(self):
        payload=p.capture(self.data,self.issued)
        self.assertEqual(pd.Timestamp(payload["times"][0]),self.issued+p.HOUR)
        self.assertEqual(len(payload["models"]),7)
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            write_json(folder/"first.json",payload)
            with patch.object(p,"ARCHIVE",folder):
                snapshots=p.read_snapshots()
            self.assertEqual(len(snapshots),1)
            self.assertEqual(snapshots[0][0],self.issued)
            self.assertEqual(snapshots[0][2][p.UK].temperature_2m.iloc[0],15.)

    def test_missing_model_never_counts_as_zero(self):
        payload=p.capture({"ecmwf_ifs":self.data["ecmwf_ifs"].assign(temperature_2m=np.nan),
                           p.UK:self.data[p.UK]*np.nan},self.issued)
        self.assertNotIn(p.UK,payload["models"])
        self.assertIsNone(payload["models"]["ecmwf_ifs"][0][0])
        z=p.prediction_frames(self.snapshot(data={m:self.data[m] for m in p.BASE}))
        self.assertTrue(z["temperature_2m"]["add_ukmo"].isna().all())

    def test_family_consensus_and_specialization(self):
        z=p.prediction_frames(self.snapshot())
        self.assertAlmostEqual(z["temperature_2m"].ref.iloc[0],20.)
        self.assertAlmostEqual(z["temperature_2m"].add_ukmo.iloc[0],19.)
        self.assertAlmostEqual(z["precipitation"].add_ukmo.iloc[0],.8)

    def test_one_snapshot_per_hour_and_lead(self):
        first=self.snapshot()
        second=self.snapshot(self.issued+6*p.HOUR)
        valid=self.issued+24*p.HOUR
        choices=p.hourly_choices([first,second],self.issued+180*p.HOUR)
        self.assertEqual(choices[(1,valid)],0)
        self.assertEqual(choices[(1,valid+6*p.HOUR)],1)
        self.assertTrue(all(t<=self.issued+180*p.HOUR for _,t in choices))

    def test_complete_local_day_from_one_issuance(self):
        s=self.snapshot()
        day=self.issued.tz_convert(p.TZ).normalize()
        choices=p.daily_choices([s],self.issued+174*p.HOUR)
        i,ends=choices[(1,day)]
        self.assertEqual(i,0)
        self.assertEqual(len(ends),24)
        self.assertEqual(ends[-1],self.issued+24*p.HOUR)
        self.assertTrue(ends.isin(s[1]).all())
        self.assertNotIn((1,day),p.daily_choices([s],self.issued+23*p.HOUR))
        self.assertIn((7,day+6*p.DAY),choices)

    def test_daily_scoring_does_not_fill_missing_hours(self):
        snapshot=self.snapshot()
        obs=self.data[p.UK].copy()
        # One hour missing in the first local day.
        obs.loc[self.issued+5*p.HOUR,"precipitation"]=np.nan
        r=p.evaluate([snapshot],obs,self.issued+10*p.DAY)
        g=next(g for g in r["groups"] if g["variable"]=="precipitation"
               and g["strategy"]=="add_ukmo" and g["lead_days"]==1)
        self.assertEqual(g["eligible"],1)
        self.assertEqual(g["matched"],0)
        self.assertEqual(g["signal"],"Amostra insuficiente")

    def test_evaluation_is_paired_and_not_promoted(self):
        obs=self.data[p.UK].copy()
        r=p.evaluate([self.snapshot()],obs,self.issued+10*p.DAY)
        g=next(g for g in r["groups"] if g["variable"]=="temperature_2m"
               and g["strategy"]=="add_ukmo")
        self.assertEqual(g["matched"],7)
        self.assertAlmostEqual(g["metrics"]["improvement_pct"],20.)
        self.assertEqual(g["signal"],"Amostra insuficiente")
        self.assertEqual(r["snapshot_count"],1)
        json.dumps(r,allow_nan=False)
        rain=next(g for g in r["groups"] if g["variable"]=="precipitation"
                  and g["strategy"]=="add_ukmo" and g["lead_days"]==1)
        self.assertEqual(rain["matched"],1)
        self.assertAlmostEqual(rain["metrics"]["baseline"]["MAE"],24.)
        self.assertAlmostEqual(rain["metrics"]["candidate"]["MAE"],19.2)

    def test_no_observations_or_future_scores(self):
        r=p.evaluate([self.snapshot()],self.data[p.UK],self.issued+p.HOUR)
        self.assertTrue(all(g["matched"]==0 for g in r["groups"]))
        empty=pd.DataFrame(index=pd.DatetimeIndex([],tz="UTC",name="time"))
        r=p.evaluate([],empty,self.issued)
        self.assertEqual(r["snapshot_count"],0)
        self.assertTrue(all(g["matched"]==0 for g in r["groups"]))
        json.dumps(r,allow_nan=False)


if __name__=="__main__":
    unittest.main()
