"""Offline tests for the Defesa Civil RS nearby rain reader."""
import unittest
import pandas as pd
from defesa_rs_live import parse_nearby, distance_km

NOW=pd.Timestamp("2026-12-12T23:00:00Z")

def sample(timestamp="2026-12-12T19:55:00",latitude=-28.2208,longitude=-53.6736,homologated=True,rain="2.5"):
    return {"codigo":"TEST1","name":{"general":"Ajuricaba","local":"Teste"},
            "timestamp":timestamp,"position":{"latitude":latitude,"longitude":longitude},
            "data":{"chuva":{"homologacao":{"relacao":{"valido":{"value":homologated}}},
                             "acumulado":{"h001":{"value":rain},"min005":{"value":"0.0"}}}}},
            "resource":{"estacao":{"estado":{"manutencao":{"value":False}}}}}

def wrap(*stations):
    return {"data":{"tags_data":{"qualle_meteorologia":list(stations)}}}

class DefesaRSReaderTests(unittest.TestCase):
    def test_distance(self):
        self.assertAlmostEqual(distance_km(-28.2208,-53.6736,-28.2208,-53.6736),0)
    def test_recent_measured_zero(self):
        station=sample(rain="0")
        result=parse_nearby(wrap(station),now=NOW)
        self.assertEqual(result["stations"][0]["rain_1h_mm"],0)
        self.assertEqual(result["stations"][0]["state"],"Recente e homologada")
    def test_stale_not_zero(self):
        result=parse_nearby(wrap(sample(timestamp="2026-12-12T17:00:00")),now=NOW)
        self.assertIsNone(result["stations"][0]["rain_1h_mm"])
        self.assertEqual(result["stations"][0]["state"],"Atrasada ou sem horário")
    def test_unhomologated_hidden(self):
        result=parse_nearby(wrap(sample(homologated=False)),now=NOW)
        self.assertIsNone(result["stations"][0]["rain_1h_mm"])
    def test_unavailable_is_not_no_rain(self):
        result=parse_nearby({},now=NOW)
        self.assertNotEqual(result["state"],"Consulta realizada")
        self.assertEqual(result["stations"],[])
    def test_far_station_excluded(self):
        result=parse_nearby(wrap(sample(latitude=-30.0,longitude=-51.0)),now=NOW)
        self.assertEqual(result["station_count"],0)
    def test_invalid_value_not_zero(self):
        result=parse_nearby(wrap(sample(rain="-1")),now=NOW)
        self.assertIsNone(result["stations"][0]["rain_1h_mm"])

if __name__=="__main__":
    unittest.main()
