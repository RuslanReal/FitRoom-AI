import csv
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from app import intent_classifier as api
from app.intent_data import CLASSES, ROOT as V1, digest, normalize
from app.intent_v2_data import ROOT, VERSION, assign, challenge, frozen, load_json, near_pairs


class FrozenDataTests(unittest.TestCase):
    def test_original_bundle_preserved(self):
        archive = V1.parent/"intent_v1_frozen.zip"
        self.assertEqual(digest(archive.read_bytes()),"fca9fca9158d6076c02ba011eeb6f88ef6324cfcbd9e26851edf4af117738793")
        with zipfile.ZipFile(archive) as z:
            for path in V1.glob("*.*"):
                self.assertEqual(path.read_bytes(),z.read("backend/ml/intent/"+path.name))
            self.assertIn("backend/app/intent_experiment.py",z.namelist())

    def test_group_assignment_and_contrasts(self):
        rows,split = frozen()
        self.assertEqual(split,assign(rows))
        self.assertEqual(set(CLASSES),{r["intent"] for r in rows})
        self.assertEqual(len(rows),len({normalize(r["text"]) for r in rows}))
        for key in ("family","group_id","condition"):
            owners = {}
            for r in rows:
                self.assertEqual(owners.setdefault(r[key],split[r["id"]]),split[r["id"]])
        families = {r["family"]:r["group_id"] for r in rows}
        self.assertEqual(families["REPLACE_ITEM.02"],families["MAKE_CHEAPER.02"])

    def test_common_benchmark_independence(self):
        rows,split = frozen()
        with (V1/"requests.csv").open(encoding="utf8") as f:
            original = [r["text"] for r in csv.DictReader(f)]
        parts = [(t,"old") for t in original]+[(r["text"],split[r["id"]]) for r in rows]
        parts += [(r["text"],"challenge") for r in challenge()]
        for i,j in near_pairs([t for t,_ in parts]):
            self.assertEqual(parts[i][1],parts[j][1])


@unittest.skipUnless(importlib.util.find_spec("sklearn"),"optional requirements-intent.txt")
class VersionedModelTests(unittest.TestCase):
    def test_interfaces_and_defaults(self):
        for version in ("ru-intent-1",VERSION):
            c = api.IntentClassifier(version)
            self.assertIsNotNone(c.model,c.reason)
            r = c.predict("Покажи чиносы")
            self.assertEqual(set(r),{"predicted","confidence","top","fallback","reason","model_version"})
            self.assertEqual(r["model_version"],version)
            self.assertEqual(len(r["top"]),3)
            self.assertTrue(c.predict("")["fallback"])
            self.assertEqual(c.predict("А теперь другой")["reason"],"needs_context")
        self.assertEqual(api.IntentClassifier().version,"ru-intent-1")
        with self.assertRaises(ValueError):
            api.IntentClassifier("http://unknown.example/model")

    def test_critical_threshold_and_close_scores(self):
        import numpy as np
        c = api.IntentClassifier(VERSION)
        scores = np.full(len(CLASSES),.35/(len(CLASSES)-1))
        scores[CLASSES.index("UPDATE_BUDGET")] = .65
        with patch.object(c.model,"predict_proba",return_value=[scores]):
            self.assertEqual(c.predict("фиксируем новый предел")["reason"],"low_confidence")
        result = api.score_result("каталог",["a","b"],[.51,.49],.4,.05)
        self.assertEqual(result["reason"],"close_scores")

    def test_absent_and_corrupt_v2(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(api,"ROOT",Path(tmp)/"intent"):
            folder = Path(tmp)/"intent_v2"
            folder.mkdir()
            self.assertEqual(api.IntentClassifier(VERSION).predict("привет")["reason"],"missing_model")
            (folder/"model.json").write_bytes((ROOT/"model.json").read_bytes())
            (folder/"model.joblib").write_bytes(b"broken")
            self.assertEqual(api.IntentClassifier(VERSION).predict("привет")["reason"],"invalid_model")

    def test_no_provider_or_harness(self):
        subprocess.run([sys.executable,"-c","from app.intent_classifier import IntentClassifier; import sys; "
                        "assert IntentClassifier('ru-intent-2').predict('образ')['top']; "
                        "assert not {'app.gemini','google.genai','app.main'} & sys.modules.keys()"],
                       cwd=ROOT.parents[1],check=True)

    def test_metrics_and_demonstrations(self):
        metrics = load_json("metrics.json")
        rows,_ = frozen()
        with (V1/"requests.csv").open(encoding="utf8") as f:
            old = {normalize(r["text"]) for r in csv.DictReader(f)}
        known = old | {normalize(r["text"]) for r in rows+challenge()}
        for v in metrics.values():
            self.assertEqual(sum(map(sum,v["test"]["matrix"])),720)
            self.assertEqual(v["challenge"]["n"],45)
            self.assertEqual(len(v["ambiguous"]),10)
            self.assertTrue(all(normalize(r["text"]) not in known for r in v["demos"]))
