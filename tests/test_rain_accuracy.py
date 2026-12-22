import unittest
from forecast_site import LOCATION
import tempfile
import json
from pathlib import Path
import pandas as pd
from line26_accuracy import (empty, load, bounds, MODELS, capture_forecast, only_line26,
                           ingest_line26, eligible, ranking, event_score, reconciled_total, LINE26_UUID, ranking_cutoff, older_snapshot)
from wrf_rain import WRF

DAY = "2026-12-15"
START, END = bounds(DAY)
ISSUED = START - pd.Timedelta(hours=4)
NOW = END + pd.Timedelta(minutes=40)


def forecast(issued=ISSUED, missing=False):
    rows = []
    for i,t in enumerate(pd.date_range(START+pd.Timedelta(hours=1), END, freq="h")):
        r = {"time":t.isoformat(), **dict(zip(MODELS,(1.0,1.2,2.0,1.4)))}
        if missing and i == 2:
            r[MODELS[1]] = None
        rows.append(r)
    run = issued.floor("h")
    return {"location": LOCATION, "generated_utc": issued.isoformat(), "comparison":{"precipitation":rows},
            "wrf":{"run_utc":run.isoformat(), "collected_utc":issued.isoformat(),
                   "accumulations":{str(i):round(i*1.4, 3) for i in range(50)}}}


def reading(stamp, daily, month, year):
    return {"station_uuid": LINE26_UUID, "observed_utc": stamp.isoformat(),
            "rain_today_mm": daily, "rain_month_mm": month, "rain_year_mm": year}


def close_l26(d, total=24, day=DAY):
    start,end = bounds(day)
    before = reading(end-pd.Timedelta(hours=2),total,100+total,500+total)
    after = reading(end+pd.Timedelta(minutes=20),1,101+total,501+total)
    ingest_line26(d,before,end-pd.Timedelta(hours=1))
    ingest_line26(d,after,end+pd.Timedelta(minutes=40))


class AccuracyTests(unittest.TestCase):
    def test_freeze_and_all_four(self):
        d = empty()
        self.assertFalse(capture_forecast(d, forecast(missing=True), ISSUED))
        self.assertTrue(capture_forecast(d, forecast(), ISSUED))
        self.assertTrue(capture_forecast(d, forecast(ISSUED+pd.Timedelta(hours=1)), ISSUED+pd.Timedelta(hours=1)))
        self.assertFalse(capture_forecast(d, forecast(ISSUED+pd.Timedelta(hours=2)), START))
        self.assertEqual(d["days"][DAY]["forecast"][MODELS[0]],24)
        self.assertFalse(capture_forecast(empty(), forecast(START), START))

    def test_cutoff_is_21_brasilia_and_is_inclusive(self):
        cutoff = ranking_cutoff(DAY)
        self.assertEqual(cutoff, pd.Timestamp("2026-12-15T00:00:00Z"))
        self.assertEqual(ranking_cutoff("2027-01-01"), pd.Timestamp("2027-01-01T00:00Z"))
        d = empty()
        self.assertTrue(capture_forecast(d, forecast(), ISSUED))
        self.assertTrue(capture_forecast(d, forecast(cutoff), cutoff))
        late = cutoff + pd.Timedelta(seconds=1)
        self.assertFalse(capture_forecast(d, forecast(late), late))
        self.assertFalse(capture_forecast(empty(), forecast(cutoff), late))
        self.assertEqual(d["days"][DAY]["issued_utc"], cutoff.isoformat())
        close_l26(d)
        self.assertTrue(eligible(DAY, d["days"][DAY], NOW))
        d["days"][DAY]["issued_utc"] = late.isoformat()
        self.assertEqual(ranking(d, NOW), [])

    def test_age_at_cutoff_and_older_snapshot_warning(self):
        cutoff = ranking_cutoff(DAY)
        for hours, accepted, flagged in [(3, True, False), (6, True, True),
                                         (12, True, True), (13, False, False)]:
            issued = cutoff - pd.Timedelta(hours=hours)
            d = empty()
            self.assertEqual(capture_forecast(d, forecast(issued), issued), accepted)
            self.assertEqual(older_snapshot(DAY, d["days"].get(DAY, {})), flagged)

    def test_complete_midnight_and_ranking(self):
        d = empty()
        capture_forecast(d, forecast(), ISSUED)
        r = d["days"][DAY]
        ingest_line26(d, reading(END-pd.Timedelta(hours=2),28,128,528), END-pd.Timedelta(hours=1))
        self.assertEqual(ranking(d,END-pd.Timedelta(minutes=10)),[])
        self.assertFalse(eligible(DAY,r,NOW))
        self.assertEqual(ranking(d,NOW),[])
        close_l26(d,total=28)
        self.assertTrue(eligible(DAY,r,NOW))
        scores=ranking(d,NOW)
        self.assertEqual([s["label"] for s in scores],["GFS","ICON","WRF","ECMWF"])
        self.assertAlmostEqual(scores[0]["mae"],0.8)
        self.assertAlmostEqual(scores[0]["bias"],0.8)
        self.assertAlmostEqual(scores[0]["rmse"],0.8)
        self.assertEqual(scores[0]["wet_days"],1)

    def test_missing_and_zero(self):
        d=empty()
        capture_forecast(d,forecast(),ISSUED)
        self.assertEqual(ranking(d,NOW),[])
        close_l26(d,total=0)
        self.assertTrue(eligible(DAY,d["days"][DAY],NOW))
        self.assertIsNone(ranking(d,NOW)[0]["wet_mae"])

    def test_missing_forecast(self):
        d=empty()
        close_l26(d)
        self.assertEqual(ranking(d,NOW),[])

    def test_ties_and_false_station(self):
        d=empty()
        capture_forecast(d,forecast(),ISSUED)
        d["days"][DAY]["forecast"][MODELS[1]]=24
        close_l26(d)
        self.assertEqual([r["rank"] for r in ranking(d,NOW)],[1,1,3,4])
        self.assertFalse(ingest_line26(d,{"station_uuid":"other","observed_utc":START.isoformat(),"rain_today_mm":0},NOW))


    def test_counters_recover_rain_after_last_reading(self):
        d=empty()
        capture_forecast(d,forecast(),ISSUED)
        before=reading(END-pd.Timedelta(hours=2),80.2,176.8,2345.0)
        after=reading(END+pd.Timedelta(minutes=20),0.4,177.6,2345.8)
        self.assertEqual(reconciled_total(DAY,before,after),80.6)
        self.assertTrue(ingest_line26(d,before,END-pd.Timedelta(hours=1)))
        self.assertFalse(eligible(DAY,d["days"][DAY],NOW))
        self.assertTrue(ingest_line26(d,after,NOW))
        r=d["days"][DAY]
        self.assertEqual(r["line26_closed_mm"],80.6)
        self.assertTrue(eligible(DAY,r,NOW))
        self.assertEqual(r["line26_mm"],80.2)

    def test_conflicting_counters_and_rollover_excluded(self):
        d=empty()
        capture_forecast(d,forecast(),ISSUED)
        before=reading(END-pd.Timedelta(hours=2),24,124,524)
        after=reading(END+pd.Timedelta(minutes=20),1,125,526)
        ingest_line26(d,before,END-pd.Timedelta(hours=1))
        ingest_line26(d,after,NOW)
        self.assertEqual(ranking(d,NOW),[])
        a,b=bounds("2026-12-31")
        self.assertIsNone(reconciled_total("2026-12-31",
            reading(b-pd.Timedelta(hours=1),10,100,500),
            reading(b+pd.Timedelta(minutes=20),1,1,1)))

    def test_month_boundary_checks_annual_continuity(self):
        for day in ["2026-12-31", "2027-01-31"]:
            _, b = bounds(day)
            a = reading(b-pd.Timedelta(minutes=25),10,100,500)
            c = reading(b+pd.Timedelta(minutes=25),1,1,503)
            self.assertEqual(reconciled_total(day, a, c),12)
            for bad in [dict(c,rain_year_mm=1),dict(c,rain_month_mm=2),dict(c,rain_year_mm=499)]:
                self.assertIsNone(reconciled_total(day,a,bad))

    def test_wrf_original_required(self):
        p = forecast()
        p["wrf"]["accumulations"] = {}
        self.assertFalse(capture_forecast(empty(),p,ISSUED))

    def test_no_baseline_no_score(self):
        d=empty()
        capture_forecast(d,forecast(),ISSUED)
        ingest_line26(d,{"station_uuid":LINE26_UUID,"observed_utc":(END-pd.Timedelta(minutes=1)).isoformat(),"rain_today_mm":24},NOW)
        ingest_line26(d,reading(END+pd.Timedelta(minutes=20),1,125,525),NOW)
        self.assertEqual(ranking(d,NOW),[])

    def test_archived_wrf_requires_availability_before_original_cutoff(self):
        d = empty()
        prior = forecast()
        for row in prior["comparison"]["precipitation"]:
            del row[WRF]
        self.assertFalse(capture_forecast(d, prior, ISSUED))
        close_l26(d)
        self.assertEqual(ranking(d,NOW), [])
        proof = {"location": LOCATION, "run_utc": (ISSUED - pd.Timedelta(hours=12)).isoformat(),
                 "latest_source_modified_utc": NOW.isoformat(),
                 "forecast_cutoff_utc": ISSUED.isoformat(),
                 "start_utc": START.isoformat(), "end_utc": END.isoformat(), "total_mm": 25, "start_mm": 8, "end_mm": 33}
        self.assertFalse(capture_forecast(d, prior, ISSUED, archive={DAY: proof}))
        self.assertNotIn("forecast", d["days"][DAY])
        proof["latest_source_modified_utc"] = (ISSUED - pd.Timedelta(hours=1)).isoformat()
        self.assertFalse(capture_forecast(d, prior, ISSUED, archive={DAY: dict(proof, total_mm=999)}))
        self.assertTrue(capture_forecast(d, prior, ISSUED, archive={DAY: proof}))
        self.assertEqual(d["days"][DAY]["forecast"][WRF], 25)
        self.assertEqual(len(ranking(d, NOW)), 4)
        d["days"][DAY]["wrf_archive"]["end_mm"] = 100
        self.assertEqual(ranking(d, NOW), [])

    def test_common_four_forecast_survives_incomplete_refresh(self):
        d = empty()
        self.assertTrue(capture_forecast(d, forecast(), ISSUED))
        refreshed = ISSUED + pd.Timedelta(hours=1)
        partial = forecast(refreshed)
        for row in partial["comparison"]["precipitation"]:
            del row[WRF]
        self.assertFalse(capture_forecast(d, partial, refreshed))
        self.assertIn(WRF, d["days"][DAY]["forecast"])

    def test_transition_preserves_legacy_and_rejects_wrong_point(self):
        data = empty()
        incoming = forecast()
        for invalid in (None, dict(LOCATION, lat=-28.2208, lon=-53.6736)):
            self.assertFalse(capture_forecast(data, dict(incoming, location=invalid), ISSUED))
        self.assertTrue(capture_forecast(data, incoming, ISSUED))
        close_l26(data)
        saved = only_line26(data)
        self.assertEqual(saved["days"][DAY]["forecast_source_location"], LOCATION)
        self.assertEqual(len(ranking(saved, NOW)), 4)
        self.assertEqual(ranking(saved, NOW, legacy=True), [])
        saved["days"][DAY].pop("forecast_source_location")
        self.assertEqual(ranking(saved, NOW), [])
        self.assertEqual(len(ranking(saved, NOW, legacy=True)), 4)

    def test_csi_ignores_correct_dry_days(self):
        pairs=[(12,12),(12,0),(0,12),(0,0),(0,0)]
        e=event_score(pairs,10)
        self.assertEqual((e["hits"],e["false_alarms"],e["misses"]), (1,1,1))
        self.assertAlmostEqual(e["csi"],1/3)
        self.assertIsNone(event_score([(0,0),(0,0)],10)["csi"])

    def test_legacy_ledger_migrates_without_scoring_other_station(self):
        d=empty()
        capture_forecast(d,forecast(),ISSUED)
        d.update(schema=1,station="B843",pending={DAY: {}},previous_reference="B843")
        d["days"][DAY].update(b843_mm=99,b843_complete=True)
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"ledger.json"
            p.write_text(json.dumps(d),encoding="utf-8")
            restored=load(p)
        self.assertEqual(restored["station"],"SIMAGRORS064")
        self.assertEqual(restored["schema"],3)
        self.assertEqual(restored["days"][DAY]["forecast"],d["days"][DAY]["forecast"])
        self.assertNotIn("B843",json.dumps(restored).upper())
        self.assertNotIn("pending",restored)
        self.assertEqual(ranking(restored,NOW),[])

    def test_remove_obsolete_observations_preserves_verified_ranking(self):
        d=empty()
        capture_forecast(d,forecast(),ISSUED)
        close_l26(d)
        expected_scores=ranking(d,NOW)
        expected_record=dict(d["days"][DAY])
        d.update(schema=2,pending={DAY:{"hour":99}},previous_reference="B843",
                 collection_state={"L26":"Leitura de hoje","B843":"Dados coletados"})
        d["days"][DAY].update(b843_mm=900,b843_complete=True,b843_recovery={"source":"B843"})
        restored=only_line26(d)
        self.assertEqual(restored["days"][DAY],expected_record)
        self.assertEqual(restored["collection_state"],{"L26":"Leitura de hoje"})
        self.assertNotIn("B843",json.dumps(restored).upper())
        self.assertNotIn("pending",restored)
        self.assertEqual(ranking(restored,NOW),expected_scores)
        self.assertEqual(only_line26(restored),restored)

    def test_metrics_and_common_30_day_window(self):
        d=empty()
        for i in range(32):
            day=(pd.Timestamp("2026-12-15")+pd.Timedelta(days=i)).date().isoformat()
            start,end=bounds(day)
            if start.tz_convert("America/Sao_Paulo").month != end.tz_convert("America/Sao_Paulo").month:
                continue
            # An incomplete case has no influence on any of the three models.
            d["days"].setdefault(day,{}).update(forecast_source_location=LOCATION, issued_utc=(start-pd.Timedelta(hours=4)).isoformat(),
                forecast=dict(zip(MODELS,(15,25,30,22))))
            # Build independent valid closure proofs for each synthetic date.
            before=reading(end-pd.Timedelta(hours=1),20,120,520)
            after=reading(end+pd.Timedelta(minutes=10),0,120,520)
            d["days"][day].update(line26_complete=True,line26_closed_mm=20,line26_mm=20,
                line26_close={"method":"weatherlink-month-year-reconciliation-v1","start_utc":start.isoformat(),
                              "end_utc":end.isoformat(),"before":before,"after":after})
        scores=ranking(d,pd.Timestamp("2026-02-01T00:00Z")+pd.Timedelta(days=400))
        self.assertEqual(scores[0]["days"],30)
        self.assertEqual([r["rank"] for r in scores],[1,2,2,4])
        self.assertEqual([s["mae"] for s in scores],[2,5,5,10])
        self.assertEqual(sorted(s["bias"] for s in scores),[-5,2,5,10])


if __name__=="__main__":
    unittest.main()
