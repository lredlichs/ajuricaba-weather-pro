"""Cloud icons only use the selected three models, never Best Match or GEM."""
import unittest
from unittest.mock import patch
import pandas as pd
import sky
from operational import MODELS, ICON


class SkyTests(unittest.TestCase):
    def setUp(self):
        self.idx = pd.date_range("2026-12-15",periods=192,freq="h",tz=sky.TZ,name="Horário")
        self.frame = pd.DataFrame({"cloud_cover":42.,"is_day":1.},index=self.idx)

    def test_three_models(self):
        with patch.object(sky,"fetch_sky_model",return_value=self.frame) as fetch:
            out,models,_,errors=sky.collect_sky()
        self.assertEqual(set(models),set(MODELS))
        self.assertEqual({c.args[0] for c in fetch.call_args_list},set(MODELS))
        self.assertFalse(errors)
        self.assertEqual(int(out.cloud_cover.notna().sum()),192)
        self.assertTrue(out.families.eq(3).all())
        self.assertEqual(set(out.source),{"Consenso multimodelos"})
        self.assertEqual(set(out.is_day),{0.,1.})

    def test_single_source(self):
        def one(model):
            if model==ICON:
                return self.frame
            raise RuntimeError("offline")
        with patch.object(sky,"fetch_sky_model",side_effect=one):
            out,models,_,errors=sky.collect_sky()
        self.assertEqual(models,[ICON])
        self.assertEqual(len(errors),2)
        self.assertTrue(out.families.eq(1).all())
        self.assertEqual(set(out.source),{MODELS[ICON][0]+" (fonte única)"})

    def test_all_sources_fail(self):
        with patch.object(sky,"fetch_sky_model",side_effect=RuntimeError("offline")):
            out,models,_,errors=sky.collect_sky()
        self.assertTrue(out.empty)
        self.assertEqual(models,[])
        self.assertEqual(set(errors),set(MODELS))


if __name__=="__main__":
    unittest.main()
