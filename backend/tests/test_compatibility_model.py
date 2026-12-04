import json
import sys
import unittest
from contextlib import ExitStack
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from app import compatibility_model as api
from app.compatibility_data import POOLS, ROOT, build
from app.compatibility_features import Extractor


def saved(name):
    return json.loads((ROOT/name).read_bytes())


class CompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = api.CompatibilityModel()
        cls.rows = saved("dataset.json")

    def test_reproducible_data(self):
        self.assertEqual(build(),self.rows)
        self.assertEqual(len(self.rows),len({tuple(r["ids"]) for r in self.rows}))

    def test_reproducible_training_and_reload(self):
        from app import compatibility_data, compatibility_experiment, compatibility_plots
        with TemporaryDirectory() as folder, ExitStack() as stack:
            target = Path(folder)
            (target/"challenge.json").write_bytes((ROOT/"challenge.json").read_bytes())
            for module in (compatibility_data,compatibility_experiment,compatibility_plots,api):
                stack.enter_context(patch.object(module,"ROOT",target))
            compatibility_experiment.train()
            self.assertEqual((target/"network.json").read_bytes(),(ROOT/"network.json").read_bytes())
            self.assertEqual(api.CompatibilityModel().status,"ok")

    def test_groups_and_cold(self):
        edges = {}
        cold = set(POOLS["cold"].split())
        for r in self.rows:
            edges.setdefault(r["split"],set()).update(combinations(r["ids"],2))
            if r["split"]=="cold":
                self.assertTrue(cold.intersection(r["ids"]))
            if r["split"]=="train":
                self.assertTrue(cold.isdisjoint(r["ids"]))
        for a,b in combinations(edges.values(),2):
            self.assertTrue(a.isdisjoint(b))

    def test_features_and_train_scaler(self):
        ex = Extractor()
        ids = ["shirt","trousers"]
        f = ex.vector(ids,"осень","офис")
        self.assertEqual(f,ex.vector(ids[::-1],"осень","офис"))
        self.assertEqual(f["missing:colors"],1)
        self.assertEqual(f["observed_pairs:colors"],0)
        names = saved("features.json")
        self.assertFalse(set(names)&(set(ex.products)|{"score","target","pair_quality","price","split"}))
        x = [ex.vector(r["ids"],r["season"],r["occasion"]) for r in self.rows if r["split"]=="train"]
        np.testing.assert_allclose([np.mean([f[k] for f in x]) for k in names],self.model.mean,atol=1e-12)

    def test_exported_inference_and_hashes(self):
        for k,h in saved("sha256.json").items():
            self.assertEqual(api.digest((ROOT/k).read_bytes()),h)
        for r in saved("predictions.json")["test"]:
            answer = self.model.score(r["ids"][::-1],r["season"],r["occasion"])
            self.assertAlmostEqual(answer["score"],r["prediction"])
            self.assertTrue(0<=answer["score"]<=1)

    def test_ranking(self):
        good = ["shirt_oxford","pants_wool","shoe_derby"]
        bad = ["sweat_half","pants_wool","shoe_run"]
        rows = self.model.rank([bad,good,["shirt","absent"]],"осень","офис")
        self.assertEqual([r["sku"] for r in rows],[good,bad,["shirt","absent"]])
        self.assertEqual(rows[-1]["status"],"unknown_sku")
        self.assertIsNone(rows[-1]["score"])

    def test_artifact_failure(self):
        with TemporaryDirectory() as folder, patch.object(api,"ROOT",Path(folder)):
            self.assertEqual(api.CompatibilityModel().status,"model_missing")
            for name in ("metadata.json","network.json"):
                (Path(folder)/name).write_bytes((ROOT/name).read_bytes())
            (Path(folder)/"network.json").write_bytes(b"{}")
            result = api.CompatibilityModel().score(["shirt","trousers"],"осень","офис")
            self.assertEqual(result["status"],"model_invalid")
            self.assertIsNone(result["score"])

    def test_offline_inference(self):
        with patch.dict(sys.modules,{"google.genai":None}), patch("socket.socket.connect",side_effect=AssertionError):
            self.assertEqual(api.CompatibilityModel().score(["shirt","trousers"],"осень","офис")["status"],"ok")
