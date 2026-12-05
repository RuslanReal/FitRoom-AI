import json
import unittest
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from app import compatibility_classifier as api
from app.compatibility_class_experiment import ORIGINAL, dataset, evaluate, features, read


class ClassifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = api.CompatibilityClassifier()

    def test_boundaries(self):
        for score,expected in ((0,0),(.399999,0),(.4,1),(.699999,1),(.7,2),(1,2)):
            self.assertEqual(api.label(score),expected)
        for invalid in (-.01,1.01,float("nan")):
            with self.assertRaises(ValueError):
                api.label(invalid)

    def test_dataset_split_and_pair_groups(self):
        rows, split = dataset()
        self.assertEqual(rows,read(api.ROOT/"dataset.json"))
        self.assertEqual(split,read(ORIGINAL/"split.json"))
        self.assertEqual(split,read(api.ROOT/"split.json"))
        self.assertEqual(len({tuple(sorted(r["ids"])) for r in rows}),4825)
        groups = [{g for i in idx for g in rows[i]["groups"]} for idx in split.values()]
        self.assertTrue(all(a.isdisjoint(b) for a,b in combinations(groups,2)))

    def test_schema_and_training_scaler(self):
        rows, split = dataset()
        names,x,_ = features([rows[i] for i in split["train"]])
        self.assertEqual(names,read(ORIGINAL/"features.json"))
        self.assertEqual(len(names),66)
        np.testing.assert_allclose(self.model.pipeline[0].mean_, x.mean(axis=0))

    def test_repeatable_scores(self):
        ids = ["pants_wool","shirt_oxford","shoe_derby"]
        r = self.model.predict(ids,"осень","офис")
        self.assertEqual(r["status"],"ok")
        self.assertEqual(r["predicted"],max(r["scores"],key=r["scores"].get))
        self.assertEqual(tuple(r["scores"]),api.CLASSES)
        self.assertAlmostEqual(sum(r["scores"].values()),1)
        self.assertEqual(r["scores"],api.CompatibilityClassifier().predict(ids[::-1],"осень","офис")["scores"])

    def test_invalid_inputs(self):
        for ids,season,occasion,status in ((["missing","shirt"],"осень","офис","unknown_sku"),
                                         (["shirt","trousers"],None,"офис","unknown_context"),
                                         (["shirt","trousers"],"лето",None,"unknown_context")):
            result = self.model.predict(ids,season,occasion)
            self.assertEqual(result["status"],status)
            self.assertIsNone(result["scores"])

    def test_unverified_artifact_never_deserialized(self):
        meta = read(api.ROOT/"model.json")
        with TemporaryDirectory() as temp, patch.object(api,"ROOT",Path(temp)), patch.object(api.joblib,"load") as load:
            self.assertEqual(api.CompatibilityClassifier().status,"missing_model")
            (api.ROOT/"model.joblib").write_bytes(b"invalid")
            for change in ({},{"version":"other"},{"features":[]}):
                (api.ROOT/"model.json").write_text(json.dumps(meta|change))
                self.assertEqual(api.CompatibilityClassifier().status,"invalid_model")
            load.assert_not_called()

    def test_reloaded_metrics_and_manifest(self):
        expected = read(api.ROOT/"metrics.json")
        self.assertEqual(evaluate(),{s:d["MLP"] for s,d in expected.items()})
        hashes = read(api.ROOT/"sha256.json")
        self.assertEqual(set(hashes),{p.name for p in api.ROOT.iterdir() if p.is_file()}-{"sha256.json"})
        for name,h in hashes.items():
            self.assertEqual(api.checksum((api.ROOT/name).read_bytes()),h)

    def test_original_artifacts(self):
        hashes = {
            "intent/model.joblib":"6017bb8e38764b6acb85c1e6ecf14334a188f7b00007dc4ddcb4ac81e2612f2a",
            "intent_v2/model.joblib":"e1128d67af3faba480beb86b1c652660bd64aa8303714a4f0ac5b4a1d41a5723",
            "compatibility/network.json":"688fde00215b253de85edc149e898705953f417e85b0215a3248b053cfe571e6",
            "compatibility/dataset.json":"b515243a9a9adf7b940314b578babc7a40797f027d9ac89e7dd5e56f4c399e3b",
        }
        for name,h in hashes.items():
            self.assertEqual(api.checksum((ORIGINAL.parent/name).read_bytes()),h)
