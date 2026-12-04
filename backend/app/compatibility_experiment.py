"""External validation only; test, cold and editorial data are scored after selection."""
import platform
from collections import Counter, defaultdict
from itertools import combinations
from time import perf_counter

import numpy as np
import scipy
import sklearn
from scipy.stats import spearmanr
from sklearn.dummy import DummyRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from .catalog import SOURCE
from .compatibility_data import ROOT, SEED, build, write
from .compatibility_features import Extractor, role
from .compatibility_model import VERSION, digest
from .recommendations import pair_quality


def metrics(rows,y,p,products):
    groups = defaultdict(list)
    for i,r in enumerate(rows):
        roles = tuple(sorted(role(products[k]) for k in r["ids"]))
        groups[r["season"],r["occasion"],roles].append(i)
    credit = total = 0
    for group in groups.values():
        for i,j in combinations(group,2):
            if y[i]!=y[j]:
                total+=1
                credit+=(1+np.sign((y[i]-y[j])*(p[i]-p[j])))/2
    rho = spearmanr(y,p).statistic if np.ptp(p)>0 and np.ptp(y)>0 else None
    return dict(mae=mean_absolute_error(y,p),rmse=mean_squared_error(y,p)**.5,r2=r2_score(y,p),
                spearman=rho,rank_pairs=total,rank_accuracy=credit/total if total else None)


def train():
    start = perf_counter()
    rows = build()
    write("dataset.json",rows)
    write("split.json",{s:[i for i,r in enumerate(rows) if r["split"]==s] for s in sorted({r["split"] for r in rows})})
    ex = Extractor()
    features = [ex.vector(r["ids"],r["season"],r["occasion"]) for r in rows]
    names = sorted(features[0])
    write("features.json",names)
    X = np.array([[f[k] for k in names] for f in features])
    y = np.array([r["target"] for r in rows])
    split = np.array([r["split"] for r in rows])
    t,v = split=="train",split=="validation"
    scaler = StandardScaler().fit(X[t])
    X = scaler.transform(X)
    curves = {}
    best = float("inf")
    with threadpool_limits(limits=1):
        for arch in ((16,),(32,),(32,16),(64,32)):
            model = MLPRegressor(hidden_layer_sizes=arch,random_state=SEED,alpha=.001,
                                 batch_size=64,early_stopping=False)
            history = []
            curves[str(arch)] = history
            for epoch in range(1,61):
                model.partial_fit(X[t],y[t])
                val = mean_absolute_error(y[v],np.clip(model.predict(X[v]),0,1))
                history.append(dict(epoch=epoch,loss=model.loss_,val_mae=val))
                if val<best:
                    best,architecture,best_epoch = val,arch,epoch
                    validation_reference = model.predict(X[v])
                    network = dict(features=names,mean=scaler.mean_.tolist(),scale=scaler.scale_.tolist(),
                                   weights=[a.tolist() for a in model.coefs_],biases=[a.tolist() for a in model.intercepts_])
        z = X
        for w,b in zip(network["weights"][:-1],network["biases"][:-1]):
            z = np.maximum(0,z@w+b)
        mlp = (z@network["weights"][-1]+network["biases"][-1]).ravel()
        np.testing.assert_allclose(mlp[v],validation_reference,rtol=1e-10,atol=1e-12)
        pair = np.array([np.mean([pair_quality(ex.products[a],ex.products[b]) for a,b in combinations(r["ids"],2)]) for r in rows]).reshape(-1,1)
        predictions = {"MLP":mlp,"Ridge":Ridge(alpha=1).fit(X[t],y[t]).predict(X),
                       "Dummy":DummyRegressor().fit(X[t],y[t]).predict(X),
                       "pair_quality":LinearRegression(positive=True).fit(pair[t],y[t]).predict(pair)}
    write("network.json",network)
    result = {}
    errors = {}
    for s in ("validation","test","challenge","cold"):
        mask = split==s
        subset = [r for r in rows if r["split"]==s]
        result[s]={k:metrics(subset,y[mask],np.clip(p[mask],0,1),ex.products) for k,p in predictions.items()}
        errors[s]=[dict(**r,prediction=float(np.clip(p,0,1))) for r,p in zip(subset,mlp[mask])]
    write("metrics.json",result)
    write("predictions.json",errors)
    write("curves.json",curves)
    meta = dict(version=VERSION,architecture=architecture,epoch=best_epoch,validation_mae=best,
                seed=SEED,epochs_per_arch=60,batch_size=64,alpha=.001,learning_rate=.001,threads=1,
                python=platform.python_version(),sklearn=sklearn.__version__,numpy=np.__version__,scipy=scipy.__version__,
                parameters=sum(np.size(a) for a in network["weights"]+network["biases"]),
                counts=dict(Counter(split)),catalog_sha256=digest(SOURCE.read_bytes()),
                network_sha256=digest((ROOT/"network.json").read_bytes()),experiment_seconds=perf_counter()-start)
    write("metadata.json",meta)
    from .compatibility_plots import render
    render(rows,curves,result,errors,network)
    write("sha256.json",{p.name:digest(p.read_bytes()) for p in sorted(ROOT.iterdir()) if p.is_file() and p.name!="sha256.json"})
    return meta
