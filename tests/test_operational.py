"""Tests for the seven-source selective operational policy."""
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
import operational as o
from engine import forecast as original_forecast, VARIABLES


class OperationalTests(unittest.TestCase):
    def setUp(self):
        self.now=pd.Timestamp("2026-12-12T00:00Z")
        self.idx=pd.date_range(self.now,periods=193,freq="h",name="time")
        self.data={m:pd.DataFrame({v:20. for v in VARIABLES},index=self.idx)
                   for m in o.BASE_MODELS}
        for m,value in [(o.UKMO,30.),(o.JMA,10.)]:
            self.data[m]=pd.DataFrame({v:value for v in VARIABLES},index=self.idx)

    def test_specialized_consensus_matches_approved_leads(self):
        out,mat=o.forecast(self.data,now=self.now)
        def value(v,h):
            return out[v].loc[self.now+pd.Timedelta(hours=h),"consensus"]
        self.assertEqual(value("temperature_2m",0),20.)
        self.assertEqual(value("temperature_2m",24),22.)
        self.assertEqual(value("relative_humidity_2m",24),22.)
        self.assertEqual(value("temperature_2m",72),20.)
        self.assertEqual(value("wind_speed_10m",24),18.)
        self.assertEqual(value("wind_speed_10m",168),18.)
        self.assertEqual(value("wind_speed_10m",169),20.)
        self.assertEqual(value("wind_gusts_10m",120),22.)
        self.assertEqual(value("wind_gusts_10m",168),20.)
        self.assertEqual(value("precipitation",24),20.)
        self.assertEqual(len(mat["precipitation"].columns),7)
        self.assertEqual(out["temperature_2m"].loc[self.idx[24],"models"],6)
        self.assertEqual(out["temperature_2m"].loc[self.idx[24],"families"],5)
        self.assertEqual(out["precipitation"].loc[self.idx[24],"models"],5)
        self.assertEqual(out["precipitation"].loc[self.idx[24],"maximum"],20.)

    def test_missing_specialist_falls_back_to_original(self):
        self.data[o.JMA].loc[self.idx[24],"wind_speed_10m"]=np.nan
        out,_=o.forecast(self.data,now=self.now)
        row=out["wind_speed_10m"].loc[self.idx[24]]
        self.assertEqual(row.consensus,20.)
        self.assertEqual(row.specialist,"")
        self.assertEqual(row.models,5)

    def test_preserve_rain_and_original_calibration(self):
        cal={"groups":{"1:temperature_2m":{
            "models":["ecmwf_ifs","ncep_gfs_global"],
            "weights":{"ecmwf_ifs":.5,"ncep_gfs_global":.5},
            "corrections":{"ecmwf_ifs":-2.,"ncep_gfs_global":-2.},
            "approved_for_operation":True}}}
        baseline,_=original_forecast({m:self.data[m] for m in o.BASE_MODELS},cal,self.now)
        out,_=o.forecast(self.data,cal,self.now)
        pd.testing.assert_frame_equal(baseline["precipitation"],out["precipitation"].drop(columns="specialist"))
        self.assertEqual(out["temperature_2m"].loc[self.idx[24],"consensus"],18.)
        self.assertEqual(out["temperature_2m"].loc[self.idx[24],"status"],"Ajuste histórico")
        self.assertEqual(out["temperature_2m"].loc[self.idx[24],"specialist"],"")

    def test_specialists_alone_do_not_create_operational_consensus(self):
        out,mat=o.forecast({o.UKMO:self.data[o.UKMO],o.JMA:self.data[o.JMA]},now=self.now)
        self.assertFalse(out)
        self.assertEqual(len(mat["temperature_2m"].columns),2)

    def test_seven_source_collection(self):
        with patch.object(o,"fetch_model",side_effect=lambda m:(self.data[m],[])):
            data,errors=o.collect_operational_models()
        self.assertEqual(set(data),set(o.MODELS))
        self.assertFalse(errors)

    def test_usage_counts(self):
        out,_=o.forecast(self.data,now=self.now)
        usage=o.specialist_usage(out)
        self.assertEqual(usage["precipitation"],{})
        self.assertGreater(usage["temperature_2m"][o.UKMO],0)
        self.assertGreater(usage["wind_speed_10m"][o.JMA],0)


if __name__=="__main__":
    unittest.main()
