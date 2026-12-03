"""Optional, offline advisory signal. Only the fixed project bundle is loadable."""
import io
import json
import platform
import re
from importlib.metadata import version

from .intent_data import CLASSES, ROOT, VERSION, digest, normalize

MODEL = ROOT / "model.joblib"
META = ROOT / "model.json"
PACKAGES = ("scikit-learn","joblib","numpy","scipy","threadpoolctl")


def versions():
    return {"python":platform.python_version(), **{pkg:version(pkg) for pkg in PACKAGES}}


def context_only(text):
    # Ellipsis without an object: don't guess a replacement vs a new outfit.
    return bool(re.fullmatch(r"(?:(?:а|ну|теперь|давай|тогда) )*(?:друг(?:ой|ая|ое|ие|ую)|"
                             r"этот|эту|ту|тот|да|нет|еще|как раньше|на твое усмотрение)",normalize(text)))


def score_result(text, labels, scores, threshold, margin):
    order = sorted(zip(labels,map(float,scores)),key=lambda x:(-x[1],x[0]))
    top = [dict(intent=str(k),score=v) for k,v in order[:3]]
    first,second = top[:2]
    reason = None
    if context_only(text):
        reason = "needs_context"
    elif first["score"] < threshold:
        reason = "low_confidence"
    elif first["score"]-second["score"] < margin:
        reason = "close_scores"
    return dict(predicted=first["intent"],confidence=first["score"],top=top,
                fallback=reason is not None,reason=reason,model_version=VERSION)


class IntentClassifier:
    def __init__(self, version=VERSION):
        if version not in (VERSION,"ru-intent-2"):
            raise ValueError("Unknown project model version")
        self.version = version
        model_path,meta_path = MODEL,META
        if version=="ru-intent-2":
            project_dir = ROOT.parent/"intent_v2"
            model_path,meta_path = project_dir/"model.joblib",project_dir/"model.json"
        self.model = None
        self.reason = "missing_model"
        if not (meta_path.is_file() and model_path.is_file()):
            return
        try:
            import joblib
            if model_path.is_symlink() or meta_path.is_symlink():
                raise ValueError("Unexpected link")
            meta = json.loads(meta_path.read_bytes())
            if meta["version"]!=version or meta["versions"]!=versions() or meta["classes"]!=list(CLASSES):
                self.reason = "incompatible_model"
                return
            data = model_path.read_bytes()
            if digest(data)!=meta["sha256"] or len(data)!=meta["bytes"]:
                raise ValueError("Checksum mismatch")
            self.threshold,self.margin = meta["threshold"],meta["margin"]
            self.thresholds = meta.get("class_thresholds",{})
            if not self.thresholds.keys()<=set(CLASSES) or not all(
                0<=v<=1 for v in (self.threshold,self.margin,*self.thresholds.values())):
                raise ValueError("Invalid threshold")
            model = joblib.load(io.BytesIO(data))
            if list(model.classes_)!=list(CLASSES) or not callable(model.predict_proba):
                raise ValueError("Unexpected classifier")
            self.model = model
        except ImportError:
            self.reason = "missing_dependencies"
        except Exception:
            # Optional ML artifact must never prevent a deterministic route.
            self.reason = "invalid_model"

    def predict(self,text):
        if not isinstance(text,str) or not normalize(text) or self.model is None:
            reason = "empty" if not isinstance(text,str) or not normalize(text) else self.reason
            return dict(predicted=None,confidence=None,top=[],fallback=True,reason=reason,
                        model_version=self.version if self.model is not None else None)
        scores = self.model.predict_proba([text])[0]
        threshold = self.thresholds.get(self.model.classes_[scores.argmax()],self.threshold)
        result = score_result(text,self.model.classes_,scores,threshold,self.margin)
        result["model_version"] = self.version
        return result
