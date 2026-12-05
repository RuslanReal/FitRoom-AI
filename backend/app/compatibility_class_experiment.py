"""Fixed group split, external validation; no runtime Harness imports."""
import copy
import json
import platform
from collections import Counter
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import joblib
import numpy as np
import sklearn
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, classification_report,
                             confusion_matrix, f1_score)
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier
from threadpoolctl import threadpool_limits

from .compatibility_classifier import (BOUNDS, CLASSES, ROOT, SOURCE, VERSION,
                                       CompatibilityClassifier, checksum, label, schema)
from .compatibility_data import ROOT as ORIGINAL
from .compatibility_features import Extractor

SEED = 13671
ARCHITECTURES = ((16,), (32, 16), (64, 32))
EPOCHS = 80


def read(path):
    return json.loads(path.read_bytes())


def write(folder, name, value):
    (folder/name).write_bytes((json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode())


def dataset():
    rows = read(ORIGINAL/"dataset.json")
    split = read(ORIGINAL/"split.json")
    seen, owners = set(), {}
    for row in rows:
        ids = tuple(sorted(row["ids"]))
        if ids in seen or len(ids) != len(set(ids)):
            raise ValueError("duplicate composition")
        seen.add(ids)
        groups = ["+".join(pair) for pair in combinations(ids, 2)]
        for group in groups:
            if owners.setdefault(group, row["split"]) != row["split"]:
                raise ValueError("pair group crossed split")
        row.update(groups=groups, label=CLASSES[label(row["target"])])
    actual = {s:[i for i,r in enumerate(rows) if r["split"] == s] for s in split}
    if actual != split or sum(map(len, split.values())) != len(rows):
        raise ValueError("split mismatch")
    return rows, split


def features(rows):
    ex = Extractor()
    names = schema(ex)
    matrix = []
    for r in rows:
        f = ex.vector(r["ids"], r["season"], r["occasion"])
        matrix.append([f[k] for k in names])
    return names, np.asarray(matrix), np.array([CLASSES.index(r["label"]) for r in rows])


def metrics(y, pred):
    report = classification_report(y, pred, labels=[0,1,2], target_names=CLASSES,
                                   output_dict=True, zero_division=0)
    return dict(accuracy=accuracy_score(y,pred), balanced_accuracy=balanced_accuracy_score(y,pred),
                macro=report["macro avg"], weighted_f1=report["weighted avg"]["f1-score"],
                per_class={k:report[k] for k in CLASSES},
                matrix=confusion_matrix(y,pred,labels=[0,1,2]).tolist())


def evaluate():
    model = CompatibilityClassifier()
    if model.status != "ok":
        raise ValueError(model.status)
    rows, split = dataset()
    _, x, y = features(rows)
    return {s:metrics(y[idx],model.pipeline.predict(x[idx])) for s,idx in split.items() if s != "train"}


def fit(folder):
    start = perf_counter()
    rows, split = dataset()
    names, x, y = features(rows)
    t, v = split["train"], split["validation"]
    scaler = StandardScaler().fit(x[t])
    z = scaler.transform(x)
    curves, candidates = {}, []
    for arch in ARCHITECTURES:
        clock = perf_counter()
        net = MLPClassifier(hidden_layer_sizes=arch, activation="relu", solver="adam", alpha=.001,
                            batch_size=64, learning_rate_init=.001, random_state=SEED, early_stopping=False)
        history = []
        best_key = (-1,-1)
        for epoch in range(1,EPOCHS+1):
            net.partial_fit(z[t], y[t], classes=[0,1,2])
            scores = f1_score(y[v], net.predict(z[v]), labels=[0,1,2], average=None, zero_division=0)
            key = (float(scores.mean()), float(scores.min()))
            history.append(dict(epoch=epoch, loss=net.loss_, macro_f1=key[0], min_f1=key[1]))
            if key > best_key:
                best_key, checkpoint, best_epoch = key, copy.deepcopy(net), epoch
        curves[str(arch)] = history
        candidates.append((checkpoint, dict(architecture=list(arch), epoch=best_epoch,
            val_macro_f1=best_key[0], val_min_f1=best_key[1], seconds=perf_counter()-clock)))
    # Architectures ordered by size; accept a larger net only for >1 pp gain over a smaller one.
    peak = max(info["val_macro_f1"] for _,info in candidates)
    net, selected = next((n,m) for n,m in candidates if m["val_macro_f1"] >= peak-.01)
    estimators = {"MLP":net, "Dummy":DummyClassifier(strategy="prior").fit(z[t],y[t])}
    trials = {}
    for name, grid in (
        ("LogisticRegression",[LogisticRegression(C=c,class_weight=w,max_iter=2000)
                               for c in (.1,1,10) for w in (None,"balanced")]),
        ("DecisionTree",[DecisionTreeClassifier(max_depth=d,min_samples_leaf=leaf,random_state=SEED)
                         for d in (4,8,None) for leaf in (1,5)])):
        trials[name] = []
        for estimator in grid:
            estimator.fit(z[t],y[t])
            score = f1_score(y[v],estimator.predict(z[v]),average="macro",labels=[0,1,2],zero_division=0)
            trials[name].append(dict(params=estimator.get_params(),val_macro_f1=score))
        estimators[name] = grid[np.argmax([a["val_macro_f1"] for a in trials[name]])]
    # Evaluation panels are accessed only after all model choices.
    results = {s:{k:metrics(y[idx],est.predict(z[idx])) for k,est in estimators.items()}
               for s,idx in split.items() if s!="train"}
    path = folder/"model.joblib"
    joblib.dump(make_pipeline(scaler,net),path,compress=3)
    meta = dict(version=VERSION,classes=CLASSES,thresholds=BOUNDS,features=names,
                sklearn=sklearn.__version__,numpy=np.__version__,joblib=joblib.__version__,python=platform.python_version(),
                sha256=checksum(path.read_bytes()),bytes=path.stat().st_size,catalog_sha256=checksum(SOURCE.read_bytes()),
                dataset_sha256=checksum((ORIGINAL/"dataset.json").read_bytes()),seed=SEED,epochs=EPOCHS,
                parameters=sum(a.size for a in net.coefs_+net.intercepts_), selected=selected,
                settings=net.get_params(),threads=1,training_seconds=perf_counter()-start,
                architectures=[m for _,m in candidates],baseline_validation=trials,
                selection="Highest validation macro F1 epoch, then worst class F1, then earliest. Smallest architecture within 0.01 of peak.")
    distribution = {s:dict(Counter(rows[i]["label"] for i in idx)) for s,idx in split.items()}
    for name,value in (("dataset",rows),("split",split),("distribution",distribution),("model",meta),
                       ("metrics",results),("curves",curves)):
        write(folder,name+".json",value)
    from .compatibility_class_plots import render
    render(folder,distribution,curves,meta,results)
    write(folder,"sha256.json",{p.name:checksum(p.read_bytes()) for p in sorted(folder.iterdir())})
    return selected


def train():
    ROOT.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT) as temp, threadpool_limits(limits=1):
        folder = Path(temp)
        selected = fit(folder)
        for path in sorted(folder.iterdir(), key=lambda p:p.name=="sha256.json"):
            path.replace(ROOT/path.name)
    return selected
