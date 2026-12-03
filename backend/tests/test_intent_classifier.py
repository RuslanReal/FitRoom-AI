import csv
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import intent_classifier as api
from app.intent_data import CLASSES, CORPUS, ROOT, VERSION, digest, load, normalize, partition, validate


class DatasetTests(unittest.TestCase):
    def test_russian_normalization(self):
        self.assertEqual(normalize(" НЕ   берём: до 45 000 ₸!? "),"не берем до 45 000 ₸")

    def test_duplicates_conflicts_and_schema(self):
        row = dict(id="1",text="Поменяй обувь",intent="REPLACE_ITEM",group_id="shoe",tag="authored")
        same = dict(row,id="2",text="поменяй обувь!")
        self.assertEqual(validate([row,same]),[row])
        for bad in (dict(same,intent="EXPLAIN"),dict(same,intent="invented"),dict(same,group_id=""),row):
            with self.assertRaises(ValueError):
                validate([row,bad])

    def test_corpus_and_frozen_split(self):
        with CORPUS.open(encoding="utf8",newline="") as f:
            raw = list(csv.DictReader(f))
        self.assertEqual(len(raw),len({normalize(r["text"]) for r in raw}))
        self.assertEqual(set(CLASSES),{r["intent"] for r in raw})
        split,_ = partition(load())
        self.assertEqual(split,json.loads((ROOT/"split.json").read_bytes()))
        groups = {k:{r["group_id"] for r in raw if split[r["id"]]==k} for k in ("train","validation","test")}
        self.assertFalse(groups["train"] & groups["validation"] or groups["train"] & groups["test"]
                         or groups["test"] & groups["validation"])
        main = {normalize(r["text"]) for r in raw}
        challenge = [json.loads(line) for line in (ROOT/"challenge.jsonl").read_text("utf8").splitlines()]
        self.assertFalse(main & {normalize(r["text"]) for r in challenge})
        self.assertTrue(any(r["intent"] is None for r in challenge))

    def test_near_duplicates_are_kept_together(self):
        examples = ["первый","второй","зачем так","поясни подбор","расскажи логику","какова причина"]
        rows = [dict(id=str(i),text=t,intent="EXPLAIN",group_id=str(i),tag="authored")
                for i,t in enumerate(examples)]
        rows[0]["text"] = "Объясни детально свой выбор зимней одежды для прогулки"
        rows[1]["text"] = rows[0]["text"]+" а"
        split,near = partition(rows)
        self.assertGreaterEqual(near,1)
        self.assertEqual(split["0"],split["1"])

    def test_context_policy_and_close_scores(self):
        r = api.score_result("а теперь другой",["a","b"],[.99,.01],.4,.05)
        self.assertEqual(r["reason"],"needs_context")
        r = api.score_result("новый образ",["a","b"],[.51,.49],.4,.05)
        self.assertEqual(r["reason"],"close_scores")


@unittest.skipUnless(importlib.util.find_spec("sklearn"),"optional requirements-intent.txt")
class ClassifierTests(unittest.TestCase):
    def test_genuine_artifact_and_fallback(self):
        c = api.IntentClassifier()
        self.assertIsNotNone(c.model,c.reason)
        for text in ("замини абувь","Замени только обувь."):
            r = c.predict(text)
            self.assertEqual(r["model_version"],VERSION)
            self.assertEqual(len(r["top"]),3)
            self.assertIn(r["predicted"],CLASSES)
            self.assertEqual(r["confidence"],max(t["score"] for t in r["top"]))
        self.assertTrue(c.predict("ъъъ ẞфф ӥ")["fallback"])
        self.assertEqual(c.predict("  ")["reason"],"empty")

    def test_missing_corrupt_incompatible(self):
        with tempfile.TemporaryDirectory() as tmp:
            model,meta = Path(tmp)/"m",Path(tmp)/"m.json"
            with patch.object(api,"MODEL",model),patch.object(api,"META",meta):
                self.assertEqual(api.IntentClassifier().predict("образ")["reason"],"missing_model")
                metadata = json.loads((ROOT/"model.json").read_bytes())
                model.write_bytes(b"damaged")
                meta.write_text(json.dumps(metadata),encoding="utf8")
                self.assertEqual(api.IntentClassifier().reason,"invalid_model")
                metadata["version"] = "old"
                meta.write_text(json.dumps(metadata),encoding="utf8")
                self.assertEqual(api.IntentClassifier().reason,"incompatible_model")

    def test_small_pipeline_roundtrip_train_only_vocabulary(self):
        import joblib
        from app.intent_experiment import pipeline
        texts = ["намерение "+label for label in CLASSES]
        pipe = pipeline("word","lr",1).fit(texts,CLASSES)
        with tempfile.TemporaryDirectory() as tmp:
            model,meta = Path(tmp)/"m",Path(tmp)/"meta"
            joblib.dump(pipe,model)
            meta.write_text(json.dumps(dict(version=VERSION,classes=CLASSES,versions=api.versions(),
                threshold=.3,margin=.05,sha256=digest(model.read_bytes()),bytes=model.stat().st_size)),encoding="utf8")
            with patch.object(api,"MODEL",model),patch.object(api,"META",meta):
                c = api.IntentClassifier()
                c.predict("Неизвестноеслово")
                self.assertNotIn("неизвестноеслово",c.model["tfidf"].vocabulary_)
                self.assertEqual(c.model.predict(texts).tolist(),pipe.predict(texts).tolist())

    def test_no_harness_or_sdk_import(self):
        subprocess.run([sys.executable,"-c",
            "from app.intent_classifier import IntentClassifier; import sys; "
            "IntentClassifier().predict('комплект'); "
            "assert 'app.gemini' not in sys.modules and 'google.genai' not in sys.modules"],
            cwd=ROOT.parents[1],check=True)
