import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
import pandas as pd
import numpy as np
import station_live as s


class StationTests(unittest.TestCase):
    def setUp(self):
        self.now=pd.Timestamp("2026-12-12T15:30Z")
        self.idx=pd.date_range("2026-12-12T03:00Z",periods=13,freq="h",name="time")
        self.obs=pd.DataFrame({"temperature_2m":25.,"precipitation":1.,
                               "relative_humidity_2m":80.,"wind_speed_10m":10.,
                               "wind_gusts_10m":25.},index=self.idx)
        self.obs.loc[self.idx[0],"precipitation"]=99.

    def test_rain_accumulates_complete_local_day(self):
        r=s.summarize(self.obs,self.now)
        self.assertEqual(r["state"],"Recente")
        self.assertEqual(r["today_rain"]["mm"],12.)
        self.assertEqual(r["today_rain"]["expected_hours"],12)
        self.assertEqual(r["last_observed_utc"],self.idx[-1].isoformat())

    def test_missing_rain_never_zero(self):
        self.obs.loc[self.idx[2],"precipitation"]=np.nan
        r=s.summarize(self.obs,self.now)
        self.assertIsNone(r["today_rain"]["mm"])
        self.assertEqual(r["today_rain"]["valid_hours"],11)

    def test_stale_and_missing_sensor(self):
        self.obs.loc[self.idx[-1],"wind_speed_10m"]=np.nan
        r=s.summarize(self.obs,self.now+pd.Timedelta(days=1))
        self.assertEqual(r["state"],"Sem dados recentes")
        self.assertIsNone(r["latest"]["wind_speed_10m"])
        self.assertEqual(r["latest_per_variable"]["wind_speed_10m"]["time"],self.idx[-2].isoformat())
        self.assertIsNone(r["today_rain"]["mm"])

    def test_future_rejected(self):
        future=self.obs.iloc[-1:].copy()
        future.index=pd.DatetimeIndex([self.now.ceil("h")],name="time")
        r=s.summarize(pd.concat([self.obs,future]),self.now)
        self.assertEqual(r["last_observed_utc"],self.idx[-1].isoformat())

    def test_empty(self):
        r=s.summarize(s.empty(),self.now)
        self.assertIsNone(r["last_observed_utc"])
        self.assertEqual(r["state"],"Sem medições")
        self.assertIsNone(r["today_rain"]["mm"])

    def test_archive_preserves_valid_measurement(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(s,"ARCHIVE",Path(tmp)):
            s.archive_observations(self.obs,"INMET ZIP",self.now)
            update=self.obs.iloc[-1:].copy()
            update["temperature_2m"]=26.
            update["precipitation"]=np.nan
            s.archive_observations(update,"API INMET",self.now)
            result=s.read_observations()
            self.assertEqual(len(result),13)
            self.assertEqual(result.iloc[-1].temperature_2m,26.)
            self.assertEqual(result.iloc[-1].precipitation,1.)

if __name__=="__main__":
    unittest.main()
