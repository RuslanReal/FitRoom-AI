"""Read-only local CPU inference. JSON tensor artifact; no object deserialization."""
import hashlib
import json

import numpy as np

from .catalog import SOURCE
from .compatibility_data import ROOT
from .compatibility_features import Extractor

VERSION = "13.6.5-1"
SCOPE = "Демонстрационный каталог; пары разных ролей и комплекты верх–низ–обувь. Балл не проверяет ограничения."


def digest(data):
    return hashlib.sha256(data).hexdigest()


class CompatibilityModel:
    def __init__(self):
        self.extractor = Extractor()
        self.status = "model_invalid"
        try:
            raw = (ROOT/"network.json").read_bytes()
            meta = json.loads((ROOT/"metadata.json").read_bytes())
            net = json.loads(raw)
            self.names = sorted(self.extractor.vector(["shirt","trousers"],"осень","офис"))
            if (meta["version"]!=VERSION or meta["network_sha256"]!=digest(raw)
                    or meta["catalog_sha256"]!=digest(SOURCE.read_bytes()) or net["features"]!=self.names
                    or meta["architecture"] not in ([16],[32],[32,16],[64,32])):
                return
            dims = [len(self.names),*meta["architecture"],1]
            self.mean,self.scale = (np.asarray(net[k],float) for k in ("mean","scale"))
            if any(a.shape!=(dims[0],) or not np.isfinite(a).all() for a in (self.mean,self.scale)) or min(self.scale)<=0:
                return
            self.layers = []
            for i,(w,b) in enumerate(zip(net["weights"],net["biases"],strict=True)):
                w,b = np.asarray(w,float),np.asarray(b,float)
                if w.shape!=(dims[i],dims[i+1]) or b.shape!=(dims[i+1],) or not all(np.isfinite(a).all() for a in (w,b)):
                    return
                self.layers.append((w,b))
            if len(self.layers)==len(dims)-1:
                self.status = "ok"
        except FileNotFoundError:
            self.status = "model_missing"
        except (OSError,ValueError,KeyError,TypeError,IndexError,OverflowError):
            pass

    def score(self,ids,season,occasion):
        result = dict(sku=ids,season=season,occasion=occasion,score=None,version=VERSION,status=self.status,scope=SCOPE)
        if self.status!="ok":
            return result
        try:
            f = self.extractor.vector(ids,season,occasion)
        except (ValueError,TypeError) as exc:
            result["status"] = str(exc)
            return result
        x = (np.array([f[k] for k in self.names])-self.mean)/self.scale
        for w,b in self.layers[:-1]:
            x = np.maximum(0,x@w+b)
        w,b = self.layers[-1]
        result["score"] = float(np.clip((x@w+b).item(),0,1))
        return result

    def rank(self,candidates,season,occasion):
        rows = [self.score(ids,season,occasion) for ids in candidates]
        return sorted(rows,key=lambda r: -r["score"] if r["score"] is not None else 2)
