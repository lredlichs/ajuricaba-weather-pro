import unittest
from unittest.mock import patch
import pandas as pd
from ensemble_rain import MODEL, URL, MEMBERS, member_frame, probabilities, build_snapshot, get_probability, fetch_ensemble

START=pd.Timestamp("2026-12-15T03:00:00Z")
END=START+pd.Timedelta(days=1)
KEYS=["precipitation"]+[f"precipitation_member{i:02d}" for i in range(1,MEMBERS)]


def body():
    idx=pd.date_range(START+pd.Timedelta(hours=1),END,freq="h")
    h={"time":[t.isoformat() for t in idx]}
    # 25 members >10mm, 26 exactly 10mm; strict 'above' threshold.
    for i,k in enumerate(KEYS):
        h[k]=[11.0 if i<25 else 10.0]+[0.0]*23
    return {"utc_offset_seconds":0,"hourly":h,"hourly_units":{k:"mm" for k in KEYS}}


class EnsembleTests(unittest.TestCase):
    def test_members_and_exact_threshold(self):
        data=member_frame(body())
        result=probabilities(data,START,END)
        self.assertEqual(result["members"],51)
        self.assertEqual(result["above"],{"1":51,"10":25,"25":0,"50":0})
        snap=build_snapshot(data,START-pd.Timedelta(hours=1))
        self.assertAlmostEqual(get_probability(snap,START,10,START),100*25/51)
        self.assertEqual(get_probability(snap,START+pd.Timedelta(hours=1),10,START),0)

    def test_missing_member_or_hour(self):
        b=body()
        del b["hourly"][KEYS[-1]]
        with self.assertRaises(ValueError): member_frame(b)
        b=body()
        b["hourly"][KEYS[0]][3]=None
        self.assertIsNone(probabilities(member_frame(b),START,END))

    def test_tiny_negative_is_zero_but_invalid_negative_stays_missing(self):
        b=body()
        b["hourly"][KEYS[0]][2]=-0.03
        b["hourly"][KEYS[1]][3]=-0.07
        frame=member_frame(b)
        self.assertEqual(frame.iloc[2,0],0)
        self.assertEqual(frame.iloc[3,1],0)
        self.assertEqual(frame.attrs["quality"]["small_negative_corrected"],2)
        self.assertEqual(probabilities(frame,START,END)["above"]["10"],25)
        b["hourly"][KEYS[0]][2]=-0.11
        frame=member_frame(b)
        self.assertTrue(pd.isna(frame.iloc[2,0]))
        self.assertEqual(frame.attrs["quality"]["large_negative_rejected"],1)
        self.assertIsNone(probabilities(frame,START,END))

    def test_stale(self):
        snap=build_snapshot(member_frame(body()),START)
        self.assertIsNone(get_probability(snap,START,10,START+pd.Timedelta(hours=13)))

    def test_api_exact_global_model(self):
        with patch("ensemble_rain.fetch_json",return_value=body()) as call:
            fetch_ensemble()
        url,params=call.call_args.args
        self.assertEqual(url,URL)
        self.assertEqual(params["models"],MODEL)
        self.assertEqual(params["hourly"],"precipitation")


if __name__=="__main__":
    unittest.main()
