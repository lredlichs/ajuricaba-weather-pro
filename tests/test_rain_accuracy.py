import unittest
import pandas as pd
from rain_accuracy import (empty, bounds, MODELS, capture_forecast, ingest_b843,
                           ingest_line26, eligible, ranking, is_hit)

DAY = "2026-12-15"
START, END = bounds(DAY)
ISSUED = START - pd.Timedelta(hours=4)
NOW = END + pd.Timedelta(minutes=40)


def forecast(issued=ISSUED, missing=False):
    rows = []
    for i,t in enumerate(pd.date_range(START+pd.Timedelta(hours=1), END, freq="h")):
        r = {"time":t.isoformat(), **dict(zip(MODELS,(1.0,1.2,2.0)))}
        if missing and i == 2:
            r[MODELS[1]] = None
        rows.append(r)
    return {"generated_utc": issued.isoformat(), "comparison":{"precipitation":rows}}


def observations(n=24):
    return [{"timestamp":t,"rain_hour_mm":1.0} for t in pd.date_range(START+pd.Timedelta(hours=1),periods=n,freq="h")]


class AccuracyTests(unittest.TestCase):
    def test_freeze_and_all_three(self):
        d = empty()
        self.assertFalse(capture_forecast(d, forecast(missing=True), ISSUED))
        self.assertTrue(capture_forecast(d, forecast(), ISSUED))
        self.assertTrue(capture_forecast(d, forecast(ISSUED+pd.Timedelta(hours=1)), ISSUED+pd.Timedelta(hours=1)))
        self.assertFalse(capture_forecast(d, forecast(ISSUED+pd.Timedelta(hours=2)), START))
        self.assertEqual(d["days"][DAY]["forecast"][MODELS[0]],24)
        self.assertFalse(capture_forecast(empty(), forecast(START), START))

    def test_complete_midnight_and_ranking(self):
        d = empty()
        capture_forecast(d, forecast(), ISSUED)
        ingest_b843(d, observations(23), END-pd.Timedelta(minutes=10))
        self.assertEqual(ranking(d,END-pd.Timedelta(minutes=10)),[])
        self.assertEqual(d["days"][DAY]["b843_mm"],23)
        ingest_b843(d, observations()[-1:], NOW)
        r=d["days"][DAY]
        self.assertTrue(r["b843_complete"])
        self.assertEqual(r["b843_mm"],24)
        self.assertTrue(eligible(DAY,r,NOW))
        self.assertNotIn(DAY,d["pending"])
        scores=ranking(d,NOW)
        self.assertEqual([s["label"] for s in scores],["ICON","GFS","ECMWF"])
        self.assertEqual(scores[0]["percent"],100)
        self.assertEqual(scores[1]["percent"],100)
        self.assertEqual(scores[2]["percent"],0)
        # A conflicting Linha 26 reading cannot change the ranking.
        self.assertTrue(ingest_line26(d,{"station_uuid":"2fd50acd-d02b-4b69-9214-0fa4de00f703",
            "observed_utc":(END-pd.Timedelta(minutes=3)).isoformat(),"rain_today_mm":48},NOW))
        self.assertEqual(ranking(d,NOW),scores)

    def test_missing_and_zero(self):
        d=empty()
        capture_forecast(d,forecast(),ISSUED)
        ingest_b843(d,observations()[:-1],NOW)
        self.assertFalse(d["days"][DAY]["b843_complete"])
        self.assertEqual(ranking(d,NOW),[])
        zero=[dict(r,rain_hour_mm=0) for r in observations()]
        ingest_b843(d,zero,NOW)
        self.assertEqual(d["days"][DAY]["b843_mm"],0)
        self.assertTrue(d["days"][DAY]["b843_complete"])
        self.assertTrue(is_hit(2,0))
        self.assertFalse(is_hit(2.1,0))

    def test_interior_gap_has_subtotal_but_no_rank(self):
        d=empty()
        capture_forecast(d,forecast(),ISSUED)
        rows=observations()
        ingest_b843(d,rows[:22]+rows[23:],NOW)
        rec=d["days"][DAY]
        self.assertEqual(rec["b843_hours"],23)
        self.assertIsNone(rec["b843_mm"])
        self.assertEqual(rec["b843_partial_mm"],23)
        self.assertEqual(rec["b843_missing_hours"],[rows[22]["timestamp"].isoformat()])
        self.assertFalse(rec["b843_complete"])
        self.assertEqual(ranking(d,NOW),[])
        ingest_b843(d,[rows[22]],NOW)
        self.assertEqual(d["days"][DAY]["b843_mm"],24)
        self.assertTrue(d["days"][DAY]["b843_complete"])
        self.assertEqual(d["days"][DAY]["b843_missing_hours"],[])
        self.assertEqual(len(ranking(d,NOW)),3)

    def test_missing_forecast(self):
        d=empty()
        ingest_b843(d,observations(),NOW)
        self.assertEqual(ranking(d,NOW),[])

    def test_ties_and_false_station(self):
        d=empty()
        capture_forecast(d,forecast(),ISSUED)
        d["days"][DAY]["forecast"][MODELS[1]]=24
        ingest_b843(d,observations(),NOW)
        self.assertEqual([r["rank"] for r in ranking(d,NOW)],[1,1,3])
        self.assertFalse(ingest_line26(d,{"station_uuid":"other","observed_utc":START.isoformat(),"rain_today_mm":0},NOW))


if __name__=="__main__":
    unittest.main()
