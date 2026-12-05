"""Offline academic classifier. Only the trusted project bundle is loadable."""
import io
import json
from hashlib import sha256
from pathlib import Path

import joblib
import numpy as np
import sklearn

from .catalog import SOURCE
from .compatibility_features import Extractor

ROOT = Path(__file__).resolve().parents[1] / "ml" / "compatibility_classifier"
VERSION = "compat-class-1"
CLASSES = ("INCOMPATIBLE", "PARTIALLY_COMPATIBLE", "COMPATIBLE")
BOUNDS = (.40, .70)


def label(score):
    if not 0 <= score <= 1:
        raise ValueError("score outside rubric")
    return int(score >= BOUNDS[0]) + int(score >= BOUNDS[1])


def schema(ex):
    return sorted(ex.vector(["shirt", "trousers"], "осень", "офис"))


def checksum(data):
    return sha256(data).hexdigest()


class CompatibilityClassifier:
    def __init__(self):
        self.extractor = Extractor()
        self.features = schema(self.extractor)
        self.status = "invalid_model"
        self.pipeline = None
        try:
            meta_path, model_path = ROOT/"model.json", ROOT/"model.joblib"
            if ROOT.is_symlink() or meta_path.is_symlink() or model_path.is_symlink():
                return
            meta = json.loads(meta_path.read_bytes())
            if (meta["version"] != VERSION or meta["features"] != self.features
                    or meta["classes"] != list(CLASSES) or meta["thresholds"] != list(BOUNDS)
                    or meta["sklearn"] != sklearn.__version__ or meta["numpy"] != np.__version__
                    or meta["joblib"] != joblib.__version__
                    or meta["catalog_sha256"] != checksum(SOURCE.read_bytes())):
                return
            data = model_path.read_bytes()
            if len(data) != meta["bytes"] or checksum(data) != meta["sha256"]:
                return
            model = joblib.load(io.BytesIO(data))
            if model.n_features_in_ != len(self.features) or list(model.classes_) != [0, 1, 2]:
                return
            self.pipeline = model
            self.status = "ok"
        except FileNotFoundError:
            self.status = "missing_model"
        except Exception:
            # Corrupt or incompatible project artifacts do not yield a guess.
            return

    def predict(self, ids, season=None, occasion=None):
        result = dict(sku=ids, season=season, occasion=occasion, version=VERSION,
                      status=self.status, predicted=None, scores=None)
        if self.pipeline is None:
            return result
        try:
            vector = self.extractor.vector(ids, season, occasion)
        except (TypeError, ValueError) as exc:
            result["status"] = str(exc) if isinstance(exc, ValueError) else "invalid_composition"
            return result
        scores = self.pipeline.predict_proba([[vector[k] for k in self.features]])[0]
        result.update(predicted=CLASSES[scores.argmax()], scores=dict(zip(CLASSES, scores.tolist())))
        return result
